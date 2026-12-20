from __future__ import annotations

import os
import logging
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any
import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from domain.day_log import repository as day_log_repo
from domain.operator.model import Operator
from domain.operator.identity import resolve_operator
from domain.winch.model import Winch
from database.session import get_db


logger = logging.getLogger(__name__)

# Load the repository-level .env when the API is started from either the
# repository root or the backend directory. Railway uses injected variables.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    subject: str
    squadron_id: str
    operator_sn: str | None = None
    bypass_authorization: bool = False


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Authentication provider configuration is missing: {name}",
        )
    return value


@lru_cache(maxsize=1)
def _jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(jwks_url)


def _decode_token(token: str, issuer: str, audience: str, jwks_url: str) -> dict[str, Any]:
    expected_issuer = issuer.rstrip("/")
    # Reject another issuer's token before the key lookup. Its `kid` is not in
    # Clerk's JWKS, so the lookup would force a refetch and fail as if the keys
    # were unavailable. The unverified claim is only ever used to reject.
    if jwt.decode(token, options={"verify_signature": False}).get("iss") != expected_issuer:
        raise jwt.InvalidIssuerError("Token issuer is not the configured Clerk issuer")
    signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"],
        issuer=expected_issuer,
        audience=audience,
        options={"require": ["exp", "iat", "sub"]},
    )


def _clerk_config() -> dict[str, str]:
    return {
        "issuer": _required_env("CLERK_ISSUER"),
        "audience": _required_env("CLERK_AUDIENCE"),
        "jwks_url": _required_env("CLERK_JWKS_URL"),
    }


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    config = _clerk_config()

    try:
        claims = _decode_token(token, **config)
    except jwt.ExpiredSignatureError as exc:
        logger.warning("Rejected expired bearer token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidAudienceError as exc:
        logger.warning("Rejected bearer token: audience mismatch")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token audience is invalid",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidIssuerError as exc:
        logger.warning("Rejected bearer token: issuer mismatch")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token issuer is invalid",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.PyJWKClientConnectionError as exc:
        logger.exception("Could not retrieve Clerk signing keys")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication signing keys are unavailable",
        ) from exc
    except (jwt.PyJWTError, ValueError, OSError) as exc:
        logger.warning("Rejected bearer token: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    subject = str(claims.get("sub") or "")
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated token is missing its subject",
            headers={"WWW-Authenticate": "Bearer"},
        )
    operator = await resolve_operator(db, subject)
    return Principal(
        subject=subject,
        squadron_id=operator.squadron_id,
        operator_sn=operator.service_no,
    )


async def authorize_winch(
    db: AsyncSession,
    principal: Principal,
    winch_id: int,
) -> Winch:
    winch = await db.get(Winch, winch_id)
    if winch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Winch not found")
    if principal.bypass_authorization:
        return winch
    operator = await db.scalar(select(Operator).where(Operator.service_no == principal.operator_sn))
    if operator is None or operator.squadron_id != winch.squadron_id or winch.squadron_id != principal.squadron_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Operator is not authorized for this winch")
    return winch


async def authorize_operator(
    db: AsyncSession,
    principal: Principal,
    operator_sn: str,
) -> Operator:
    operator = await db.scalar(select(Operator).where(Operator.service_no == operator_sn))
    if operator is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Operator not found")
    if principal.bypass_authorization:
        return operator
    if operator.service_no != principal.operator_sn:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Operator does not match the authenticated user")
    if operator.squadron_id != principal.squadron_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Operator is outside your authorized squadron")
    return operator


async def authorize_launch_operator(
    db: AsyncSession,
    principal: Principal,
    operator_sn: str,
    winch_id: int,
    day: date,
) -> Operator:
    """Authorize the operator a launch is recorded under.

    The latest sign-on to the winch on `day` decides: only the operator who
    made it may record launches, under their own number or that sign-on's
    trainee. Anyone it replaced, operator or trainee, is refused. Before
    anyone signs on (drum corrections are entered at the inspection), the
    signed-in operator may record under their own number only.
    """
    if principal.bypass_authorization:
        return await authorize_operator(db, principal, operator_sn)
    sign_on = await day_log_repo.get_current_sign_on_for_day(db, winch_id, day)
    if sign_on is not None and sign_on.operator_sn != principal.operator_sn:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Another operator has signed on to this winch")
    if operator_sn == principal.operator_sn:
        return await authorize_operator(db, principal, operator_sn)
    operator = await db.scalar(select(Operator).where(Operator.service_no == operator_sn))
    if operator is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Operator not found")
    if sign_on is None or operator_sn != sign_on.trainee:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Operator does not match the authenticated user")
    if operator.squadron_id != principal.squadron_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Operator is outside your authorized squadron")
    return operator


def authorize_squadron(principal: Principal, squadron_id: str) -> None:
    if principal.bypass_authorization:
        return
    if squadron_id != principal.squadron_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Squadron is not authorized")


def authorize_admin(principal: Principal) -> None:
    configured_admins = {
        service_no.strip()
        for service_no in os.getenv("ADMIN_OPERATOR_SERVICE_NOS", "").split(",")
        if service_no.strip()
    }
    if principal.operator_sn not in configured_admins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required",
        )
