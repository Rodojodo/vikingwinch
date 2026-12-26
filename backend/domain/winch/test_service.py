"""What each winch endpoint returns and refuses. No database needed."""
from dataclasses import replace
from datetime import date, datetime

import pytest

from core.errors import Forbidden, NotFound
from core.principal import Principal
from domain.day_log.entities import DayLog
from domain.launch.entities import Launch
from domain.operator.entities import Operator
from domain.winch.entities import Winch
from domain.winch.schema import (
    BroughtForwardData,
    BroughtForwardInfoResponse,
    ExportDataResponse,
    WinchDayDataResponse,
    WinchStatusRead,
)
from domain.winch.service import WinchService

SQN_A, SQN_B = "A VGS", "B VGS"
DAY = date(2026, 6, 6)
CALLER = Principal(subject="user", squadron_id=SQN_A, operator_sn="OP-A")
BYPASS = replace(CALLER, bypass_authorization=True)

WINCH_1 = Winch(id=1, registration="W1", squadron_id=SQN_A)
WINCH_2 = Winch(id=2, registration="W2", squadron_id=SQN_A)
WINCH_B = Winch(id=3, registration="W3", squadron_id=SQN_B)
OP_A = Operator(service_no="OP-A", name="Jane Smith", squadron_id=SQN_A, qualification_level="operator")
LAUNCH = Launch(launch_id=1, launch_number=8, squadron_id=SQN_A, winch_id=1, drum="left",
                timestamp=datetime(2026, 6, 6, 9, 0, 0), operator_sn="OP-A", remarks=None)


def day_log(log_type: str = "sign_on", winch_id: int = 1) -> DayLog:
    return DayLog(id=1, squadron_id=SQN_A, winch_id=winch_id, type=log_type,
                  timestamp=datetime(2026, 6, 6, 9, 0, 0), operator_sn="OP-A", trainee=None, hours=None)


@pytest.fixture
def winches(repos, tx):
    repos.winches.get.side_effect = {winch.id: winch for winch in (WINCH_1, WINCH_2, WINCH_B)}.get
    repos.operators.get.side_effect = {"OP-A": OP_A}.get
    repos.squadrons.exists.side_effect = lambda squadron_id: squadron_id != "GHOST VGS"
    return WinchService(tx)


async def assert_refused(call, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as refused:
        await call
    assert str(refused.value) == message


# --- One winch ---


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [
    lambda winches, winch_id: winches.get(CALLER, winch_id),
    lambda winches, winch_id: winches.brought_forward(CALLER, winch_id, DAY),
    lambda winches, winch_id: winches.day_data(CALLER, winch_id, DAY),
    lambda winches, winch_id: winches.export_data(CALLER, winch_id, SQN_A, DAY),
], ids=["get", "brought_forward", "day_data", "export_data"])
async def test_a_winch_the_caller_may_not_use_is_refused(read, winches):
    await assert_refused(read(winches, 99), NotFound, "Winch not found")
    await assert_refused(read(winches, WINCH_B.id), Forbidden, "Operator is not authorized for this winch")


@pytest.mark.asyncio
async def test_get_returns_the_winch(winches):
    assert await winches.get(CALLER, 1) == WINCH_1


@pytest.mark.asyncio
async def test_brought_forward_reads_each_drum_and_the_latest_hours(repos, winches):
    repos.launches.last_number_before.side_effect = lambda winch_id, drum, day: {
        (1, "left", DAY): 7, (1, "right", DAY): None,
    }[winch_id, drum, day]
    repos.day_logs.latest_hours.side_effect = {1: 100.5}.get

    assert await winches.brought_forward(CALLER, 1, DAY) == BroughtForwardInfoResponse(left=7, right=None, hours=100.5)


@pytest.mark.asyncio
@pytest.mark.parametrize("checked", [True, False])
async def test_day_data_combines_logs_launches_and_the_cable_check(checked, repos, winches):
    repos.day_logs.list_for_day.return_value = [day_log()]
    repos.launches.list_for_day.return_value = [LAUNCH]
    repos.day_logs.has_cable_check.return_value = checked

    assert await winches.day_data(CALLER, 1, DAY) == WinchDayDataResponse(
        logs=[day_log()], launches=[LAUNCH], cable_check_verified=checked,
    )
    for read in (repos.day_logs.list_for_day, repos.launches.list_for_day, repos.day_logs.has_cable_check):
        read.assert_awaited_once_with(1, DAY)


# --- Export ---


@pytest.mark.asyncio
async def test_export_combines_everything_for_the_day(repos, winches):
    repos.day_logs.list_for_day.return_value = [day_log()]
    repos.launches.list_for_day.return_value = [LAUNCH]
    repos.operators.list_for_squadron.return_value = [OP_A]
    repos.launches.last_number_before.side_effect = lambda winch_id, drum, day: {"left": 7, "right": 3}[drum]

    assert await winches.export_data(CALLER, 1, SQN_A, DAY) == ExportDataResponse(
        winch=WINCH_1, logs=[day_log()], launches=[LAUNCH], operators=[OP_A],
        brought_forward=BroughtForwardData(left=7, right=3),
    )
    for read in (repos.day_logs.list_for_day, repos.launches.list_for_day):
        read.assert_awaited_once_with(1, DAY)
    repos.operators.list_for_squadron.assert_awaited_once_with(SQN_A)


@pytest.mark.asyncio
@pytest.mark.parametrize(("principal", "winch_id", "squadron_id", "error", "message"), [
    pytest.param(CALLER, 99, SQN_B, NotFound, "Winch not found", id="winch-missing"),
    pytest.param(CALLER, WINCH_B.id, SQN_B, Forbidden, "Operator is not authorized for this winch", id="winch-refused"),
    pytest.param(CALLER, 1, "GHOST VGS", Forbidden, "Squadron is not authorized", id="squadron-refused"),
    pytest.param(BYPASS, 1, "GHOST VGS", NotFound, "Squadron not found", id="squadron-missing"),
    pytest.param(BYPASS, 1, SQN_B, NotFound, "Operators not found", id="no-operators"),
])
async def test_export_checks_run_in_order(principal, winch_id, squadron_id, error, message, winches):
    await assert_refused(winches.export_data(principal, winch_id, squadron_id, DAY), error, message)


# --- A squadron's winches ---


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [
    lambda winches, principal, squadron_id: winches.list_for_squadron(principal, squadron_id),
    lambda winches, principal, squadron_id: winches.statuses_for_squadron(principal, squadron_id, DAY),
], ids=["list", "statuses"])
async def test_a_squadrons_winches_are_refused_or_missing(read, winches):
    await assert_refused(read(winches, CALLER, "GHOST VGS"), Forbidden, "Squadron is not authorized")
    await assert_refused(read(winches, BYPASS, "GHOST VGS"), NotFound, "Squadron not found")
    await assert_refused(read(winches, CALLER, SQN_A), NotFound, "Winches not found")


@pytest.mark.asyncio
async def test_list_returns_the_squadrons_winches(repos, winches):
    repos.winches.list_for_squadron.return_value = [WINCH_1, WINCH_2]

    assert await winches.list_for_squadron(CALLER, SQN_A) == [WINCH_1, WINCH_2]
    repos.winches.list_for_squadron.assert_awaited_once_with(SQN_A)


@pytest.mark.asyncio
@pytest.mark.parametrize(("log_types", "status"), [
    ([], "default"),
    (["cable_check"], "default"),
    (["di"], "di_complete"),
    (["di", "cable_check", "sign_on"], "in_use"),
    (["finish_day", "sign_on", "di"], "day_finished"),
])
async def test_status_is_the_furthest_step_reached_that_day(log_types, status, repos, winches):
    repos.winches.list_for_squadron.return_value = [WINCH_1, WINCH_2]
    repos.day_logs.list_for_squadron_day.return_value = [day_log(log_type) for log_type in log_types]

    assert await winches.statuses_for_squadron(CALLER, SQN_A, DAY) == [
        WinchStatusRead(id=1, registration="W1", squadron_id=SQN_A, status=status),
        # Winch 1's logs say nothing about winch 2.
        WinchStatusRead(id=2, registration="W2", squadron_id=SQN_A, status="default"),
    ]
    repos.day_logs.list_for_squadron_day.assert_awaited_once_with(SQN_A, DAY)
