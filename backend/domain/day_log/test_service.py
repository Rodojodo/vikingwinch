"""Who may write and read a winch's day log. No database needed."""
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone

import pytest

from core.errors import Forbidden, NotFound
from core.principal import Principal
from domain.day_log.entities import DayLog, NewDayLog
from domain.day_log.schema import DayLogCreate
from domain.day_log.service import DayLogService
from domain.operator.entities import Operator
from domain.winch.entities import Winch

SQN_A, SQN_B = "A VGS", "B VGS"
DAY = date(2026, 6, 6)
CALLER = Principal(subject="user", squadron_id=SQN_A, operator_sn="OP-A")
BYPASS = replace(CALLER, bypass_authorization=True)
SIGN_ON = DayLogCreate(squadron_id=SQN_A, type="sign_on", operator_sn="OP-A", trainee="TRN", hours=100.5)

WINCH_REFUSED = "Operator is not authorized for this winch"
MISMATCH = "Day-log squadron and operator must match the authorized winch"


def operator(service_no: str, squadron_id: str) -> Operator:
    return Operator(service_no=service_no, name=service_no, squadron_id=squadron_id, qualification_level="operator")


@pytest.fixture
def day_logs(repos, tx):
    repos.winches.get.side_effect = {
        1: Winch(id=1, registration="W1", squadron_id=SQN_A), 2: Winch(id=2, registration="W2", squadron_id=SQN_B),
    }.get
    repos.operators.get.side_effect = {
        "OP-A": operator("OP-A", SQN_A), "OP-A2": operator("OP-A2", SQN_A), "OP-B": operator("OP-B", SQN_B),
    }.get
    repos.day_logs.add.side_effect = lambda log: DayLog(id=9, **asdict(log))
    return DayLogService(tx)


async def assert_refused(call, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as refused:
        await call
    assert str(refused.value) == message


@pytest.mark.asyncio
async def test_create_saves_the_log_with_the_current_utc_time(repos, day_logs):
    before = datetime.now(timezone.utc)
    created = await day_logs.create(CALLER, 1, SIGN_ON)
    after = datetime.now(timezone.utc)

    assert before <= created.timestamp <= after
    assert created.timestamp.utcoffset() == timedelta(0)
    assert created == DayLog(id=9, squadron_id=SQN_A, winch_id=1, type="sign_on", timestamp=created.timestamp,
                             operator_sn="OP-A", trainee="TRN", hours=100.5)
    repos.day_logs.add.assert_awaited_once_with(NewDayLog(
        squadron_id=SQN_A, winch_id=1, type="sign_on", timestamp=created.timestamp,
        operator_sn="OP-A", trainee="TRN", hours=100.5,
    ))


@pytest.mark.asyncio
@pytest.mark.parametrize(("principal", "winch_id", "changes", "error", "message"), [
    pytest.param(CALLER, 99, {"operator_sn": "GHOST"}, NotFound, "Winch not found", id="winch-missing"),
    pytest.param(CALLER, 2, {"operator_sn": "GHOST"}, Forbidden, WINCH_REFUSED, id="winch-refused"),
    pytest.param(CALLER, 1, {"operator_sn": "GHOST"}, NotFound, "Operator not found", id="operator-missing"),
    pytest.param(CALLER, 1, {"operator_sn": "OP-A2", "squadron_id": SQN_B}, Forbidden,
                 "Operator does not match the authenticated user", id="operator-refused"),
    pytest.param(CALLER, 1, {"squadron_id": SQN_B}, Forbidden, MISMATCH, id="payload-squadron"),
    # Only a caller that bypasses the operator check can get this far.
    pytest.param(BYPASS, 1, {"operator_sn": "OP-B"}, Forbidden, MISMATCH, id="operator-squadron"),
])
async def test_create_refusals_run_in_order(principal, winch_id, changes, error, message, repos, day_logs):
    await assert_refused(day_logs.create(principal, winch_id, SIGN_ON.model_copy(update=changes)), error, message)

    repos.day_logs.add.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [
    lambda day_logs, winch_id: day_logs.list_for_day(CALLER, winch_id, DAY),
    lambda day_logs, winch_id: day_logs.latest_hours(CALLER, winch_id),
], ids=["list_for_day", "latest_hours"])
async def test_reading_a_winch_the_caller_may_not_use_is_refused(read, day_logs):
    await assert_refused(read(day_logs, 99), NotFound, "Winch not found")
    await assert_refused(read(day_logs, 2), Forbidden, WINCH_REFUSED)


@pytest.mark.asyncio
async def test_list_for_day_returns_that_winchs_logs(repos, day_logs):
    log = DayLog(id=1, squadron_id=SQN_A, winch_id=1, type="di", timestamp=None,
                 operator_sn="OP-A", trainee=None, hours=None)
    repos.day_logs.list_for_day.return_value = [log]

    assert await day_logs.list_for_day(CALLER, 1, DAY) == [log]
    repos.day_logs.list_for_day.assert_awaited_once_with(1, DAY)


@pytest.mark.asyncio
@pytest.mark.parametrize("hours", [100.5, 0.0])
async def test_latest_hours_returns_the_reading(hours, repos, day_logs):
    repos.day_logs.latest_hours.side_effect = {1: hours}.get

    assert await day_logs.latest_hours(CALLER, 1) == hours


@pytest.mark.asyncio
async def test_latest_hours_says_when_there_are_none(day_logs):
    await assert_refused(day_logs.latest_hours(CALLER, 1), NotFound, "No day-log entries for this winch")
