import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

import auth
from auth import Principal, get_current_principal

ISSUER = "https://clerk.vikingwinch.test"
AUDIENCE = "vikingwinch_api"
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OPERATORS = SimpleNamespace(resolve=None)
CLERK_KID = "clerk-key"
CLERK_JWKS = {"keys": [{
    **json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(SIGNING_KEY.public_key())),
    "kid": CLERK_KID, "use": "sig", "alg": "RS256",
}]}
BEARER_CHALLENGE = {"WWW-Authenticate": "Bearer"}


class _StubJWKS:
    def get_signing_key_from_jwt(self, token):
        jwt.get_unverified_header(token)  # raises DecodeError on malformed input, as PyJWKClient does
        return SimpleNamespace(key=SIGNING_KEY.public_key())


@pytest.fixture
def resolver(monkeypatch):
    monkeypatch.setenv("CLERK_ISSUER", ISSUER)
    monkeypatch.setenv("CLERK_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("CLERK_JWKS_URL", f"{ISSUER}/.well-known/jwks.json")
    monkeypatch.setattr(auth, "_jwks_client", lambda url: _StubJWKS())
    mock = AsyncMock(return_value=SimpleNamespace(service_no="SGT-2005", squadron_id="123 VGS"))
    monkeypatch.setattr(OPERATORS, "resolve", mock)
    return mock


@pytest.fixture
def jwks_fetches(resolver, monkeypatch):
    """Route key lookup through a real PyJWKClient serving Clerk's JWKS; returns the fetch spy."""
    client = jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json")
    fetch = Mock(return_value=CLERK_JWKS)
    monkeypatch.setattr(client, "fetch_data", fetch)
    monkeypatch.setattr(auth, "_jwks_client", lambda url: client)
    return fetch


def _token(key=SIGNING_KEY, algorithm="RS256", kid=None, **overrides) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "user_123", "iat": now, "exp": now + 300} | overrides
    return jwt.encode(
        {k: v for k, v in claims.items() if v is not None},
        key,
        algorithm=algorithm,
        headers={"kid": kid} if kid else None,
    )


async def _authenticate(token):
    return await get_current_principal(
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), operators=OPERATORS)


async def _rejection(token) -> HTTPException:
    with pytest.raises(HTTPException) as error:
        await _authenticate(token)
    return error.value


@pytest.mark.asyncio
async def test_valid_clerk_token_resolves_operator(resolver):
    principal = await _authenticate(_token())

    assert principal.subject == "user_123"
    assert principal.squadron_id == "123 VGS"
    assert principal.operator_sn == "SGT-2005"
    assert principal == Principal(subject="user_123", squadron_id="123 VGS", operator_sn="SGT-2005")
    assert principal.bypass_authorization is False
    resolver.assert_awaited_once_with("user_123")


@pytest.mark.asyncio
async def test_missing_credentials_rejected(resolver):
    with pytest.raises(HTTPException) as error:
        await get_current_principal(credentials=None, operators=OPERATORS)

    assert error.value.status_code == 401
    assert error.value.detail == "Bearer token required"
    assert error.value.headers == BEARER_CHALLENGE
    resolver.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("token_kwargs", "detail"),
    [
        pytest.param(
            {"iss": "https://login.microsoftonline.com/0000/v2.0"},
            "Bearer token issuer is invalid",
            id="test_foreign_issuer_rejected",
        ),
        pytest.param({"aud": "api://other"}, "Bearer token audience is invalid", id="test_wrong_audience_rejected"),
        pytest.param(
            {"iat": int(time.time()) - 600, "exp": int(time.time()) - 60},
            "Bearer token expired",
            id="test_expired_token_rejected",
        ),
        pytest.param({"sub": None}, "Invalid or expired bearer token", id="test_missing_sub_rejected"),
        pytest.param({"sub": ""}, "Authenticated token is missing its subject", id="test_empty_sub_rejected"),
        pytest.param({"key": OTHER_KEY}, "Invalid or expired bearer token", id="test_token_signed_by_other_key_rejected"),
        pytest.param(
            {"key": "shared-secret", "algorithm": "HS256"},
            "Invalid or expired bearer token",
            id="test_symmetric_algorithm_rejected",
        ),
    ],
)
async def test_invalid_token_rejected(resolver, token_kwargs, detail):
    error = await _rejection(_token(**token_kwargs))

    assert error.status_code == 401
    assert error.detail == detail
    assert error.headers == BEARER_CHALLENGE
    resolver.assert_not_awaited()


@pytest.mark.asyncio
async def test_malformed_token_rejected(resolver):
    error = await _rejection("not-a-jwt")

    assert error.status_code == 401
    assert error.detail == "Invalid or expired bearer token"
    assert error.headers == BEARER_CHALLENGE
    resolver.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_clerk_configuration_returns_503(resolver, monkeypatch):
    monkeypatch.delenv("CLERK_ISSUER")

    error = await _rejection(_token())

    assert error.status_code == 503
    assert error.detail == "Authentication provider configuration is missing: CLERK_ISSUER"
    resolver.assert_not_awaited()


@pytest.mark.asyncio
async def test_unavailable_signing_keys_returns_503(resolver, monkeypatch):
    unavailable = SimpleNamespace(get_signing_key_from_jwt=Mock(side_effect=jwt.PyJWKClientConnectionError("down")))
    monkeypatch.setattr(auth, "_jwks_client", lambda url: unavailable)

    error = await _rejection(_token())

    assert error.status_code == 503
    assert error.detail == "Authentication signing keys are unavailable"
    resolver.assert_not_awaited()


@pytest.mark.asyncio
async def test_valid_token_verified_through_real_jwks_client(resolver, jwks_fetches):
    principal = await _authenticate(_token(kid=CLERK_KID))

    assert principal.operator_sn == "SGT-2005"
    jwks_fetches.assert_called_once()


@pytest.mark.asyncio
async def test_stale_microsoft_token_rejected_before_key_lookup(resolver, jwks_fetches):
    token = _token(key=OTHER_KEY, kid="microsoft-key", iss="https://login.microsoftonline.com/0000/v2.0")

    error = await _rejection(token)

    assert error.status_code == 401
    assert error.detail == "Bearer token issuer is invalid"
    assert error.headers == BEARER_CHALLENGE
    jwks_fetches.assert_not_called()
    resolver.assert_not_awaited()


@pytest.mark.asyncio
async def test_unknown_signing_key_rejected_as_unauthorized(resolver, jwks_fetches):
    error = await _rejection(_token(key=OTHER_KEY, kid="rotated-away"))

    assert error.status_code == 401
    assert error.detail == "Invalid or expired bearer token"
    assert error.headers == BEARER_CHALLENGE
    resolver.assert_not_awaited()
