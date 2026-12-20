"""Launches recorded under a trainee's service number (issue #146).

These tests sign in with a real Principal (bypass_authorization=False) so the
authorisation path in auth.py is exercised, unlike the conftest default.
"""
from datetime import datetime, timedelta, timezone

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

SQN = "146 VGS"
WINCH = 1460
OTHER_WINCH = 1461
INSTRUCTOR = "INS-1"
OTHER_INSTRUCTOR = "INS-2"
TRAINEE = "TRN-1"
OTHER_TRAINEE = "TRN-2"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture
def signed_in_as_instructor():
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        subject="user_instructor",
        squadron_id=SQN,
        operator_sn=INSTRUCTOR,
    )


@pytest_asyncio.fixture
async def seeded(db_session):
    db_session.add(Squadron(id=SQN))
    db_session.add_all([
        Winch(id=WINCH, registration="Winch 1460", squadron_id=SQN),
        Winch(id=OTHER_WINCH, registration="Winch 1461", squadron_id=SQN),
    ])
    db_session.add_all([
        Operator(service_no=sn, auth_subject=f"user_{sn}", name=sn, squadron_id=SQN, qualification_level=level)
        for sn, level in [
            (INSTRUCTOR, "instructor"),
            (OTHER_INSTRUCTOR, "instructor"),
            (TRAINEE, "trainee"),
            (OTHER_TRAINEE, "trainee"),
        ]
    ])
    now = _now()
    db_session.add_all([
        Day_Log(squadron_id=SQN, winch_id=WINCH, type="di", timestamp=now, operator_sn=INSTRUCTOR),
        Day_Log(squadron_id=SQN, winch_id=WINCH, type="cable_check", timestamp=now, operator_sn=INSTRUCTOR),
        Day_Log(squadron_id=SQN, winch_id=OTHER_WINCH, type="cable_check", timestamp=now, operator_sn=INSTRUCTOR),
    ])
    await db_session.commit()
    return db_session


async def _sign_on(db_session, *, operator_sn=INSTRUCTOR, trainee=TRAINEE, winch_id=WINCH, timestamp=None):
    db_session.add(Day_Log(
        squadron_id=SQN,
        winch_id=winch_id,
        type="sign_on",
        timestamp=timestamp or _now(),
        operator_sn=operator_sn,
        trainee=trainee,
    ))
    await db_session.commit()


async def _post(path: str, payload: dict):
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as ac:
        return await ac.post(path, json=payload)


def _launch(operator_sn: str, winch_id: int = WINCH) -> dict:
    return {"squadron_id": SQN, "winch_id": winch_id, "operator_sn": operator_sn, "drum": "left", "is_burn": False}


async def _launch_count(db_session) -> int:
    return await db_session.scalar(select(func.count()).select_from(Launch))


@pytest.mark.asyncio
async def test_launch_under_own_service_number_is_recorded(seeded, signed_in_as_instructor):
    response = await _post("/launches", _launch(INSTRUCTOR))

    assert response.status_code == 201
    assert response.json()["operator_sn"] == INSTRUCTOR


@pytest.mark.asyncio
async def test_launch_under_todays_trainee_is_recorded(seeded, signed_in_as_instructor):
    await _sign_on(seeded)

    response = await _post("/launches", _launch(TRAINEE))

    assert response.status_code == 201
    assert response.json()["operator_sn"] == TRAINEE
    assert await _launch_count(seeded) == 1


async def _replace_trainee(db_session, new_trainee):
    """Sign on with TRAINEE, then sign on again with `new_trainee` a moment later."""
    later = _now()
    await _sign_on(db_session, trainee=TRAINEE, timestamp=later - timedelta(microseconds=1))
    await _sign_on(db_session, trainee=new_trainee, timestamp=later)


@pytest.mark.asyncio
async def test_launch_under_replaced_trainee_is_forbidden(seeded, signed_in_as_instructor):
    await _replace_trainee(seeded, OTHER_TRAINEE)

    response = await _post("/launches", _launch(TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_launch_under_replacement_trainee_is_recorded(seeded, signed_in_as_instructor):
    await _replace_trainee(seeded, OTHER_TRAINEE)

    response = await _post("/launches", _launch(OTHER_TRAINEE))

    assert response.status_code == 201


@pytest.mark.asyncio
async def test_launch_under_trainee_after_trainee_removed_is_forbidden(seeded, signed_in_as_instructor):
    await _replace_trainee(seeded, None)

    response = await _post("/launches", _launch(TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_trainee_replacement_takes_effect_within_the_same_timestamp(seeded, signed_in_as_instructor):
    # Two sign-ons in the same instant: the one recorded last wins.
    now = _now()
    await _sign_on(seeded, trainee=TRAINEE, timestamp=now)
    await _sign_on(seeded, trainee=OTHER_TRAINEE, timestamp=now)

    assert (await _post("/launches", _launch(TRAINEE))).status_code == 403
    assert (await _post("/launches", _launch(OTHER_TRAINEE))).status_code == 201


HANDED_OVER = "Another operator has signed on to this winch"


async def _hand_over_to_other_instructor(db_session):
    """I sign on with TRAINEE, then OTHER_INSTRUCTOR signs on to the same winch a moment later."""
    later = _now()
    await _sign_on(db_session, trainee=TRAINEE, timestamp=later - timedelta(microseconds=1))
    await _sign_on(db_session, operator_sn=OTHER_INSTRUCTOR, trainee=OTHER_TRAINEE, timestamp=later)


@pytest.mark.asyncio
async def test_launch_under_own_number_while_signed_on_is_recorded(seeded, signed_in_as_instructor):
    await _sign_on(seeded)

    response = await _post("/launches", _launch(INSTRUCTOR))

    assert response.status_code == 201


@pytest.mark.asyncio
async def test_old_trainee_is_forbidden_after_another_operator_signs_on(seeded, signed_in_as_instructor):
    await _hand_over_to_other_instructor(seeded)

    response = await _post("/launches", _launch(TRAINEE))

    assert response.status_code == 403
    assert response.json()["detail"] == HANDED_OVER
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_old_instructor_is_forbidden_after_another_operator_signs_on(seeded, signed_in_as_instructor):
    await _hand_over_to_other_instructor(seeded)

    response = await _post("/launches", _launch(INSTRUCTOR))

    assert response.status_code == 403
    assert response.json()["detail"] == HANDED_OVER
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_signing_on_again_takes_the_winch_back(seeded, signed_in_as_instructor):
    await _hand_over_to_other_instructor(seeded)
    await _sign_on(seeded, trainee=TRAINEE, timestamp=_now() + timedelta(microseconds=1))

    assert (await _post("/launches", _launch(INSTRUCTOR))).status_code == 201
    assert (await _post("/launches", _launch(TRAINEE))).status_code == 201


@pytest.mark.asyncio
async def test_another_operator_signing_on_to_a_different_winch_does_not_block_me(seeded, signed_in_as_instructor):
    await _sign_on(seeded)
    await _sign_on(seeded, operator_sn=OTHER_INSTRUCTOR, trainee=OTHER_TRAINEE, winch_id=OTHER_WINCH)

    assert (await _post("/launches", _launch(INSTRUCTOR))).status_code == 201
    assert (await _post("/launches", _launch(TRAINEE))).status_code == 201


@pytest.mark.asyncio
async def test_launch_under_unrelated_operator_is_forbidden(seeded, signed_in_as_instructor):
    await _sign_on(seeded, trainee=TRAINEE)

    response = await _post("/launches", _launch(OTHER_TRAINEE))

    assert response.status_code == 403
    assert response.json()["detail"] == "Operator does not match the authenticated user"
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_launch_under_trainee_from_yesterday_is_forbidden(seeded, signed_in_as_instructor):
    await _sign_on(seeded, timestamp=_now() - timedelta(days=1))

    response = await _post("/launches", _launch(TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_launch_under_trainee_from_another_winch_is_forbidden(seeded, signed_in_as_instructor):
    await _sign_on(seeded, winch_id=OTHER_WINCH)

    response = await _post("/launches", _launch(TRAINEE, winch_id=WINCH))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_launch_under_another_operators_trainee_is_forbidden(seeded, signed_in_as_instructor):
    await _sign_on(seeded, operator_sn=OTHER_INSTRUCTOR)

    response = await _post("/launches", _launch(TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_launch_under_unknown_service_number_is_not_found(seeded, signed_in_as_instructor):
    response = await _post("/launches", _launch("NOBODY"))

    assert response.status_code == 404


def _correction(operator_sn: str) -> dict:
    return {"squadron_id": SQN, "winch_id": WINCH, "operator_sn": operator_sn, "left": 10, "right": 20}


@pytest.mark.asyncio
async def test_correction_under_todays_trainee_is_recorded(seeded, signed_in_as_instructor):
    await _sign_on(seeded)

    response = await _post("/launches/corrections", _correction(TRAINEE))

    assert response.status_code == 201
    assert {launch["operator_sn"] for launch in response.json()} == {TRAINEE}


@pytest.mark.asyncio
async def test_correction_under_unrelated_operator_is_forbidden(seeded, signed_in_as_instructor):
    await _sign_on(seeded)

    response = await _post("/launches/corrections", _correction(OTHER_TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_correction_under_replaced_trainee_is_forbidden(seeded, signed_in_as_instructor):
    await _replace_trainee(seeded, OTHER_TRAINEE)

    response = await _post("/launches/corrections", _correction(TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_correction_under_own_number_before_anyone_signs_on_is_recorded(seeded, signed_in_as_instructor):
    # Corrections are entered on the inspection screen, before the sign-on.
    response = await _post("/launches/corrections", _correction(INSTRUCTOR))

    assert response.status_code == 201


@pytest.mark.asyncio
async def test_correction_by_old_instructor_after_another_operator_signs_on_is_forbidden(
    seeded, signed_in_as_instructor
):
    await _hand_over_to_other_instructor(seeded)

    response = await _post("/launches/corrections", _correction(INSTRUCTOR))

    assert response.status_code == 403
    assert response.json()["detail"] == HANDED_OVER
    assert await _launch_count(seeded) == 0


@pytest.mark.asyncio
async def test_correction_under_trainee_from_yesterday_is_forbidden(seeded, signed_in_as_instructor):
    await _sign_on(seeded, timestamp=_now() - timedelta(days=1))

    response = await _post("/launches/corrections", _correction(TRAINEE))

    assert response.status_code == 403
    assert await _launch_count(seeded) == 0
