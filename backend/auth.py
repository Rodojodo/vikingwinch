from __future__ import annotations

import os
import logging
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any
import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.principal import Principal
from dependencies import get_operator_service
from domain.auth.service import AuthorizationService
from domain.operator.entities import Operator
from domain.operator.service import OperatorService
from domain.repositories import Repos
from domain.winch.entities import Winch


logger = logging.getLogger(__name__)

# Load the repository-level .env when the API is started from either the
# repository root or the backend directory. Railway uses injected variables.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

bearer_scheme = HTTPBearer(auto_error=False)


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
    operators: OperatorService = Depends(get_operator_service),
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
    operator = await operators.resolve(subject)
    return Principal(
        subject=subject,
        squadron_id=operator.squadron_id,
        operator_sn=operator.service_no,
    )


# For routers that do not call a service yet (#150).
_authz = AuthorizationService()


async def authorize_winch(db, principal: Principal, winch_id: int) -> Winch:
    return await _authz.winch(Repos(db), principal, winch_id)


async def authorize_operator(db, principal: Principal, operator_sn: str) -> Operator:
    return await _authz.operator(Repos(db), principal, operator_sn)


async def authorize_launch_operator(db, principal: Principal, operator_sn: str, winch_id: int, day: date) -> Operator:
    return await _authz.launch_operator(Repos(db), principal, operator_sn, winch_id, day)


def authorize_squadron(principal: Principal, squadron_id: str) -> None:
    _authz.require_squadron(principal, squadron_id)


def authorize_admin(principal: Principal) -> None:
    _authz.require_admin(principal)
