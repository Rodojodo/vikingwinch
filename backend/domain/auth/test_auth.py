import time
from types import SimpleNamespace

import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient

import auth
from auth import Principal, authorize_admin, authorize_squadron
from domain.operator.identity import GraphOperator
from main import app
from auth import get_current_principal


@pytest.mark.asyncio
async def test_database_backed_route_requires_bearer_token():
    app.dependency_overrides.pop(get_current_principal, None)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get("/squadrons/example/exists")
    assert response.status_code == 401


def test_individual_operator_cannot_authorize_another_squadron():
    principal = Principal(
        provider="clerk",
        mode="individual_operator",
        subject="operator-account",
        squadron_id="123 VGS",
        operator_sn="12345",
    )
    with pytest.raises(Exception) as error:
        authorize_squadron(principal, "999 VGS")
    assert getattr(error.value, "status_code", None) == 403


def test_individual_operator_without_squadron_cannot_authorize_resources():
    principal = Principal(
        provider="msal",
        mode="individual_operator",
        subject="operator-account",
        squadron_id="",
        operator_sn="12345",
    )
    with pytest.raises(Exception) as error:
        authorize_squadron(principal, "123 VGS")
    assert getattr(error.value, "status_code", None) == 403


def test_only_configured_admin_operator_can_use_development_reset(monkeypatch):
    monkeypatch.setenv("ADMIN_OPERATOR_SERVICE_NOS", "ADMIN-1,ADMIN-2")
    authorize_admin(
        Principal(
            provider="clerk",
            mode="individual_operator",
            subject="admin-account",
            squadron_id="123vgs",
            operator_sn="ADMIN-1",
        )
    )

    with pytest.raises(Exception) as error:
        authorize_admin(
            Principal(
                provider="clerk",
                mode="individual_operator",
                subject="operator-account",
                squadron_id="123vgs",
                operator_sn="OP-1",
            )
        )
    assert getattr(error.value, "status_code", None) == 403


# Signed-token path (test-plan §4): the FR-024/FR-027 tests inject principals
# through a dependency override, so here one test builds the principal from a
# real signed JWT through get_current_principal instead.

TEST_ISSUER = "https://clerk.vikingwinch.test"
TEST_AUDIENCE = "vikingwinch-api-test"


def _rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _signed_token(private_key, subject: str) -> str:
    now = int(time.time())
    claims = {"iss": TEST_ISSUER, "aud": TEST_AUDIENCE, "sub": subject, "iat": now, "exp": now + 300}
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-key"})


@pytest.fixture
def clerk_with_test_key(monkeypatch):
    """Configure Clerk as the only provider, with a signing key the test holds.

    Only the network edges are stubbed: the JWKS fetch returns the test public
    key, and the Clerk profile lookup returns the operator's profile. Token
    decoding, issuer/audience checks and operator resolution run for real.
    """
    signing_key = _rsa_key()
    monkeypatch.setenv("CLERK_ISSUER", TEST_ISSUER)
    monkeypatch.setenv("CLERK_AUDIENCE", TEST_AUDIENCE)
    monkeypatch.setenv("CLERK_JWKS_URL", f"{TEST_ISSUER}/.well-known/jwks.json")
    for name in ("MSAL_ISSUER", "MSAL_AUDIENCE", "MSAL_JWKS_URL"):
        monkeypatch.delenv(name, raising=False)
    jwks = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=signing_key.public_key()))
    monkeypatch.setattr(auth, "_jwks_client", lambda url: jwks)

    async def clerk_profile(subject):
        return GraphOperator(service_no="OP-A", name="Operator A", squadron_id="A VGS")

    monkeypatch.setattr("domain.operator.identity._get_clerk_operator", clerk_profile)
    app.dependency_overrides.pop(get_current_principal, None)
    return signing_key


@pytest_asyncio.fixture
async def operator_a(seed, db_session):
    await seed.squadron("A VGS")
    await seed.squadron("B VGS")
    await seed.operator("OP-A", "A VGS", name="Operator A", auth_subject="user_op_a")
    await db_session.commit()


@pytest.mark.asyncio
async def test_signed_token_builds_principal_through_get_current_principal(clerk_with_test_key, operator_a):
    headers = {"Authorization": f"Bearer {_signed_token(clerk_with_test_key, 'user_op_a')}"}
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as client:
        me = await client.get("/operators/me", headers=headers)
        own_squadron = await client.get("/squadrons/A VGS/exists", headers=headers)
        other_squadron = await client.get("/squadrons/B VGS/exists", headers=headers)

    assert me.status_code == 200, me.text
    assert me.json()["service_no"] == "OP-A"
    assert me.json()["squadron_id"] == "A VGS"
    assert own_squadron.status_code == 200
    assert other_squadron.status_code == 403


@pytest.mark.asyncio
async def test_token_signed_by_another_key_is_rejected(clerk_with_test_key, operator_a):
    forged = _signed_token(_rsa_key(), "user_op_a")
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as client:
        response = await client.get("/operators/me", headers={"Authorization": f"Bearer {forged}"})

    assert response.status_code == 401
