import pytest
from httpx import ASGITransport, AsyncClient

from auth import Principal, authorize_admin, authorize_operator, authorize_squadron
from domain.operator.model import Operator
from domain.squadron.model import Squadron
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
        subject="operator-account",
        squadron_id="123 VGS",
        operator_sn="12345",
    )
    with pytest.raises(Exception) as error:
        authorize_squadron(principal, "999 VGS")
    assert getattr(error.value, "status_code", None) == 403


def test_individual_operator_without_squadron_cannot_authorize_resources():
    principal = Principal(
        subject="operator-account",
        squadron_id="",
        operator_sn="12345",
    )
    with pytest.raises(Exception) as error:
        authorize_squadron(principal, "123 VGS")
    assert getattr(error.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_operator_cannot_act_as_another_operator_in_same_squadron(db_session):
    db_session.add(Squadron(id="123 VGS"))
    db_session.add_all([
        Operator(service_no="SGT-2005", auth_subject="user_a", name="David Miller",
                 squadron_id="123 VGS", qualification_level="operator"),
        Operator(service_no="OFF-1001", auth_subject="user_b", name="Joe Bloggs",
                 squadron_id="123 VGS", qualification_level="operator"),
    ])
    await db_session.commit()
    principal = Principal(subject="user_a", squadron_id="123 VGS", operator_sn="SGT-2005")

    with pytest.raises(Exception) as error:
        await authorize_operator(db_session, principal, "OFF-1001")

    assert getattr(error.value, "status_code", None) == 403
    assert getattr(error.value, "detail", None) == "Operator does not match the authenticated user"


def test_bypass_principal_skips_squadron_check():
    principal = Principal(subject="t", squadron_id="123 VGS", bypass_authorization=True)

    assert authorize_squadron(principal, "999 VGS") is None


def test_only_configured_admin_operator_can_use_development_reset(monkeypatch):
    monkeypatch.setenv("ADMIN_OPERATOR_SERVICE_NOS", "ADMIN-1,ADMIN-2")
    authorize_admin(
        Principal(
            subject="admin-account",
            squadron_id="123vgs",
            operator_sn="ADMIN-1",
        )
    )

    with pytest.raises(Exception) as error:
        authorize_admin(
            Principal(
                subject="operator-account",
                squadron_id="123vgs",
                operator_sn="OP-1",
            )
        )
    assert getattr(error.value, "status_code", None) == 403
