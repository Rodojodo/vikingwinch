"""Who may create, correct and delete launches (FR-024).

Each rule breaks one condition and checks the status, the message and that
nothing was saved. The rules come from the #142 test campaign. They go through
the API and look only at responses and rows, so they hold however the code
behind the endpoints is arranged.

World: winch 1 belongs to squadron A. OP-A and OP-A2 are in A, OP-B is in B.
The caller is OP-A, signed in to squadron A, unless a rule says otherwise.
"""
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from auth import Principal, get_current_principal
from domain.day_log.model import Day_Log
from domain.launch.model import Launch
from domain.operator.model import Operator
from domain.squadron.model import Squadron
from domain.winch.model import Winch
from main import app

SQN_A = "A VGS"
SQN_B = "B VGS"
WINCH = 1
LAUNCH_ID = 10

WINCH_NOT_FOUND = "Winch not found"
WINCH_REFUSED = "Operator is not authorized for this winch"
OPERATOR_NOT_FOUND = "Operator not found"
OPERATOR_REFUSED = "Operator does not match the authenticated user"
LAUNCH_MISMATCH = "Launch squadron and operator must match the authorized winch"
CORRECTION_MISMATCH = "Correction squadron and operator must match the authorized winch"

ALLOWED = ("OP-A", SQN_A)

# (caller's operator number, caller's squadron), changes to a valid payload, status, message
SHARED_REFUSALS = [
    pytest.param(ALLOWED, {"winch_id": 999}, 404, WINCH_NOT_FOUND, id="winch-missing"),
    pytest.param(("GHOST", SQN_A), {"operator_sn": "GHOST"}, 403, WINCH_REFUSED, id="caller-has-no-operator"),
    pytest.param(("OP-B", SQN_A), {"operator_sn": "OP-B"}, 403, WINCH_REFUSED, id="caller-operator-in-other-squadron"),
    pytest.param(("OP-A", SQN_B), {}, 403, WINCH_REFUSED, id="caller-signed-in-to-other-squadron"),
    pytest.param(ALLOWED, {"operator_sn": "GHOST"}, 404, OPERATOR_NOT_FOUND, id="operator-missing"),
    pytest.param(ALLOWED, {"operator_sn": "OP-A2"}, 403, OPERATOR_REFUSED, id="operator-is-not-the-caller"),
    pytest.param(ALLOWED, {"operator_sn": "OP-B"}, 403, OPERATOR_REFUSED, id="operator-in-other-squadron"),
]

LAUNCH = {"squadron_id": SQN_A, "winch_id": WINCH, "operator_sn": "OP-A", "drum": "left"}
CORRECTION = {"squadron_id": SQN_A, "winch_id": WINCH, "operator_sn": "OP-A", "left": 50}


@pytest_asyncio.fixture
async def world(db_session):
    now = datetime.now(timezone.utc)
    db_session.add_all([Squadron(id=SQN_A), Squadron(id=SQN_B), Winch(id=WINCH, registration="W1", squadron_id=SQN_A)])
    db_session.add_all([
        Operator(service_no=sn, auth_subject=f"user_{sn}", name=sn, squadron_id=sqn, qualification_level="operator")
        for sn, sqn in [("OP-A", SQN_A), ("OP-A2", SQN_A), ("OP-B", SQN_B)]
    ])
    # Today's inspection and cable check, so requests get as far as the permission checks.
    db_session.add_all([
        Day_Log(squadron_id=SQN_A, winch_id=WINCH, type=kind, timestamp=now, operator_sn="OP-A")
        for kind in ("di", "cable_check")
    ])
    db_session.add(Launch(
        launch_id=LAUNCH_ID, squadron_id=SQN_A, winch_id=WINCH, drum="left", launch_number=1,
        timestamp=now, operator_sn="OP-A",
    ))
    await db_session.commit()
    return db_session


def _sign_in(operator_sn: str, squadron_id: str) -> None:
    principal = Principal(subject=f"user_{operator_sn}", squadron_id=squadron_id, operator_sn=operator_sn)
    app.dependency_overrides[get_current_principal] = lambda: principal


async def _request(method: str, path: str, **kwargs):
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as ac:
        return await ac.request(method, path, **kwargs)


async def _launch_count(db_session) -> int:
    return await db_session.scalar(select(func.count()).select_from(Launch))


@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "payload"), [("/launches", LAUNCH), ("/launches/corrections", CORRECTION)])
async def test_permitted_caller_is_recorded(path, payload, world):
    _sign_in(*ALLOWED)

    response = await _request("POST", path, json=payload)

    assert response.status_code == 201, response.text
    assert await _launch_count(world) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("caller", "changes", "status", "detail"), [
    *SHARED_REFUSALS,
    pytest.param(ALLOWED, {"squadron_id": SQN_B}, 403, LAUNCH_MISMATCH, id="payload-names-other-squadron"),
])
async def test_launch_is_refused(caller, changes, status, detail, world):
    _sign_in(*caller)

    response = await _request("POST", "/launches", json={**LAUNCH, **changes})

    assert (response.status_code, response.json()) == (status, {"detail": detail})
    assert await _launch_count(world) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("caller", "changes", "status", "detail"), [
    *SHARED_REFUSALS,
    pytest.param(ALLOWED, {"squadron_id": SQN_B}, 403, CORRECTION_MISMATCH, id="payload-names-other-squadron"),
])
async def test_correction_is_refused(caller, changes, status, detail, world):
    _sign_in(*caller)

    response = await _request("POST", "/launches/corrections", json={**CORRECTION, **changes})

    assert (response.status_code, response.json()) == (status, {"detail": detail})
    assert await _launch_count(world) == 1


@pytest.mark.asyncio
async def test_permitted_caller_can_delete(world):
    _sign_in(*ALLOWED)

    response = await _request("DELETE", f"/launches/{LAUNCH_ID}")

    assert response.status_code == 204
    assert await _launch_count(world) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("caller", "launch_id", "status", "detail"), [
    pytest.param(ALLOWED, 9999, 404, "Launch not found", id="launch-missing"),
    pytest.param(("GHOST", SQN_A), LAUNCH_ID, 403, WINCH_REFUSED, id="caller-has-no-operator"),
    pytest.param(("OP-B", SQN_A), LAUNCH_ID, 403, WINCH_REFUSED, id="caller-operator-in-other-squadron"),
    pytest.param(("OP-A", SQN_B), LAUNCH_ID, 403, WINCH_REFUSED, id="caller-signed-in-to-other-squadron"),
])
async def test_delete_is_refused(caller, launch_id, status, detail, world):
    _sign_in(*caller)

    response = await _request("DELETE", f"/launches/{launch_id}")

    assert (response.status_code, response.json()) == (status, {"detail": detail})
    assert await _launch_count(world) == 1
