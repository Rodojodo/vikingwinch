from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from domain.operator.identity import ClerkOperator, _get_clerk_operator, resolve_operator
from domain.operator.model import Operator
from domain.squadron.model import Squadron


@pytest.mark.asyncio
async def test_clerk_subject_requires_provisioning_data(db_session, monkeypatch):
    monkeypatch.setattr(
        "domain.operator.identity._get_clerk_operator",
        AsyncMock(
            side_effect=HTTPException(
                status_code=403,
                detail="Clerk profile is missing operator or squadron data",
            )
        ),
    )

    with pytest.raises(HTTPException) as error:
        await resolve_operator(db_session, "clerk-user")

    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_clerk_first_sign_in_provisions_from_public_metadata(db_session, monkeypatch):
    db_session.add(Squadron(id="123 VGS"))
    await db_session.commit()
    monkeypatch.setattr(
        "domain.operator.identity._get_clerk_operator",
        AsyncMock(return_value=_clerk_operator()),
    )

    operator = await resolve_operator(db_session, "clerk-user")

    assert operator.service_no == "SGT-2005"
    assert operator.squadron_id == "123 VGS"
    assert operator.auth_subject == "clerk-user"
    assert operator.qualification_level == "operator"


@pytest.mark.asyncio
async def test_clerk_provisioning_uses_first_and_last_name_not_username(monkeypatch):
    class MockResponse:
        status_code = 200

        def json(self):
            return {
                "first_name": "Jane",
                "last_name": "Smith",
                "username": "jsmith123",
                "public_metadata": {
                    "operator_sn": "OFF-1001",
                    "squadron_id": "123 VGS",
                },
            }

    class MockClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, *args, **kwargs):
            return MockResponse()

    monkeypatch.setenv("CLERK_SECRET_KEY", "test-secret")
    monkeypatch.setattr("domain.operator.identity.httpx.AsyncClient", lambda **kwargs: MockClient())

    operator = await _get_clerk_operator("user_123")

    assert operator.name == "Jane Smith"


@pytest.mark.asyncio
async def test_clerk_sign_in_updates_existing_projection(db_session, monkeypatch):
    db_session.add(Squadron(id="123 VGS"))
    db_session.add(
        Operator(
            service_no="SGT-2005",
            auth_subject="clerk-user",
            name="Old Name",
            squadron_id="123 VGS",
            qualification_level="operator",
        )
    )
    await db_session.commit()
    monkeypatch.setattr(
        "domain.operator.identity._get_clerk_operator",
        AsyncMock(
            return_value=ClerkOperator(
                service_no="SGT-2005",
                name="Updated Name",
                squadron_id="123 VGS",
            )
        ),
    )

    operator = await resolve_operator(db_session, "clerk-user")

    assert operator.name == "Updated Name"
    assert (
        await db_session.scalar(
            select(Operator).where(Operator.service_no == "SGT-2005")
        )
    ).name == "Updated Name"


@pytest.mark.asyncio
async def test_clerk_rejects_unknown_squadron(db_session, monkeypatch):
    # No Squadron row exists; the Clerk profile names 999 VGS.
    monkeypatch.setattr(
        "domain.operator.identity._get_clerk_operator",
        AsyncMock(return_value=ClerkOperator(
            service_no="SGT-2005",
            name="David Miller",
            squadron_id="999 VGS",
        )),
    )

    with pytest.raises(HTTPException) as error:
        await resolve_operator(db_session, "clerk-user")

    assert error.value.status_code == 403
    assert error.value.detail == "Operator's squadron is not configured"


@pytest.mark.asyncio
async def test_clerk_rejects_service_number_linked_to_another_identity(db_session, monkeypatch):
    db_session.add(Squadron(id="123 VGS"))
    db_session.add(
        Operator(
            service_no="SGT-2005",
            auth_subject="user_original",
            name="David Miller",
            squadron_id="123 VGS",
            qualification_level="operator",
        )
    )
    await db_session.commit()
    monkeypatch.setattr(
        "domain.operator.identity._get_clerk_operator",
        AsyncMock(return_value=_clerk_operator()),
    )

    with pytest.raises(HTTPException) as error:
        await resolve_operator(db_session, "user_other")

    assert error.value.status_code == 403
    assert error.value.detail == "Operator service number is already linked to another identity"


@pytest.mark.asyncio
async def test_clerk_rejects_operator_number_change_for_linked_identity(db_session, monkeypatch):
    db_session.add(Squadron(id="123 VGS"))
    db_session.add(
        Operator(
            service_no="SGT-2005",
            auth_subject="clerk-user",
            name="David Miller",
            squadron_id="123 VGS",
            qualification_level="operator",
        )
    )
    await db_session.commit()
    monkeypatch.setattr(
        "domain.operator.identity._get_clerk_operator",
        AsyncMock(return_value=ClerkOperator(
            service_no="SGT-9999",
            name="David Miller",
            squadron_id="123 VGS",
        )),
    )

    with pytest.raises(HTTPException) as error:
        await resolve_operator(db_session, "clerk-user")

    assert error.value.status_code == 403
    assert error.value.detail == "Provider operator number does not match the linked identity"


def _clerk_operator() -> ClerkOperator:
    return ClerkOperator(
        service_no="SGT-2005",
        name="David Miller",
        squadron_id="123 VGS",
    )
