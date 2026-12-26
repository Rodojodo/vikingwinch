"""Who may record launches, how they are numbered and what a remark becomes. No database needed."""
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from itertools import count
from unittest.mock import Mock, call

import pytest

from core.errors import Forbidden, NotFound, RuleViolation
from core.principal import Principal
from domain.day_log.entities import DayLog
from domain.launch.entities import Launch, NewLaunch
from domain.launch.schema import LaunchCorrectionCreate, LaunchCreate, RemarkCreate, RepairCreate
from domain.launch.service import LaunchService
from domain.operator.entities import Operator
from domain.winch.entities import Winch

SQN_A, SQN_B = "A VGS", "B VGS"
# Already the next day in the UK, but not in UTC.
NOW = datetime(2026, 6, 6, 23, 30, 0, tzinfo=timezone.utc)
DAY = date(2026, 6, 6)
CALLER = Principal(subject="user", squadron_id=SQN_A, operator_sn="OP-A")
BYPASS = replace(CALLER, bypass_authorization=True)

LAUNCH = LaunchCreate(squadron_id=SQN_A, winch_id=1, operator_sn="OP-A", drum="left")
SAVED = Launch(launch_id=1, launch_number=8, squadron_id=SQN_A, winch_id=1, drum="left",
               timestamp=datetime(2026, 6, 6, 9, 0, 0), operator_sn="OP-A", remarks=None)
SAVED_B = replace(SAVED, launch_id=2, squadron_id=SQN_B, winch_id=2, operator_sn="OP-B")

WINCH_REFUSED = "Operator is not authorized for this winch"
FINISHED = "The day has already been finished; no further launches can be recorded."


def day_log(log_type: str, **changes) -> DayLog:
    log = DayLog(id=1, squadron_id=SQN_A, winch_id=1, type=log_type, timestamp=datetime(2026, 6, 6, 8, 0, 0),
                 operator_sn="OP-A", trainee=None, hours=None)
    return replace(log, **changes)


def operator(service_no: str, squadron_id: str) -> Operator:
    return Operator(service_no=service_no, name=service_no, squadron_id=squadron_id, qualification_level="operator")


@pytest.fixture
def launches(repos, tx):
    """A day on which launches and corrections are both allowed."""
    saved_winches = {
        1: Winch(id=1, registration="W1", squadron_id=SQN_A), 2: Winch(id=2, registration="W2", squadron_id=SQN_B),
    }
    repos.winches.get.side_effect = repos.winches.lock.side_effect = saved_winches.get
    repos.operators.get.side_effect = {
        "OP-A": operator("OP-A", SQN_A), "OP-A2": operator("OP-A2", SQN_A), "OP-B": operator("OP-B", SQN_B),
    }.get
    repos.day_logs.has_finish_day.return_value = False
    repos.day_logs.has_cable_check.return_value = True
    repos.day_logs.latest_inspection.return_value = day_log("di")
    repos.launches.get.side_effect = {1: SAVED, 2: SAVED_B}.get
    ids = count(1)
    repos.launches.add.side_effect = lambda launch: Launch(launch_id=next(ids), **asdict(launch))
    return LaunchService(tx, now=lambda: NOW)


async def assert_refused(call, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as refused:
        await call
    assert str(refused.value) == message


# --- Recording a launch ---


@pytest.mark.asyncio
@pytest.mark.parametrize(("last", "number"), [(None, 1), (0, 1), (7, 8)])
async def test_a_launch_takes_the_next_number_for_its_drum(last, number, repos, launches):
    repos.launches.last_number.side_effect = lambda winch_id, drum: {(1, "left"): last, (1, "right"): 500}[winch_id, drum]

    launch = await launches.create_launch(CALLER, LAUNCH)

    new = NewLaunch(launch_number=number, squadron_id=SQN_A, winch_id=1, drum="left", timestamp=NOW,
                    operator_sn="OP-A", remarks=None)
    assert launch == Launch(launch_id=1, **asdict(new))
    repos.launches.add.assert_awaited_once_with(new)


@pytest.mark.asyncio
async def test_a_burn_has_no_number_and_does_not_look_one_up(repos, launches):
    launch = await launches.create_launch(CALLER, LAUNCH.model_copy(update={"is_burn": True}))

    assert (launch.launch_number, launch.timestamp) == (None, NOW)
    repos.launches.last_number.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("principal", "changes", "error", "message"), [
    pytest.param(CALLER, {"winch_id": 99, "operator_sn": "GHOST"}, NotFound, "Winch not found", id="winch-missing"),
    pytest.param(CALLER, {"winch_id": 2, "operator_sn": "GHOST"}, Forbidden, WINCH_REFUSED, id="winch-refused"),
    pytest.param(CALLER, {"operator_sn": "GHOST", "squadron_id": SQN_B}, NotFound, "Operator not found", id="operator"),
    pytest.param(CALLER, {"squadron_id": SQN_B}, Forbidden,
                 "Launch squadron and operator must match the authorized winch", id="payload-squadron"),
    # Only a caller that bypasses the operator check can get this far.
    pytest.param(BYPASS, {"operator_sn": "OP-B"}, Forbidden,
                 "Launch squadron and operator must match the authorized winch", id="operator-squadron"),
    pytest.param(CALLER, {}, RuleViolation, FINISHED, id="day-finished"),
])
async def test_launch_refusals_run_in_order(principal, changes, error, message, repos, launches):
    repos.day_logs.has_finish_day.return_value = True
    repos.day_logs.has_cable_check.return_value = False

    await assert_refused(launches.create_launch(principal, LAUNCH.model_copy(update=changes)), error, message)

    repos.launches.add.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_launch_needs_a_cable_check(repos, launches):
    repos.day_logs.has_cable_check.return_value = False

    await assert_refused(launches.create_launch(CALLER, LAUNCH), RuleViolation,
                         "A cable check must be signed before launches can be recorded.")
    repos.launches.add.assert_not_awaited()


@pytest.mark.asyncio
async def test_every_launch_check_uses_the_utc_day(repos, launches):
    await launches.create_launch(CALLER, LAUNCH)

    for read in (repos.day_logs.current_sign_on, repos.day_logs.has_finish_day, repos.day_logs.has_cable_check):
        read.assert_awaited_once_with(1, DAY)


@pytest.mark.asyncio
@pytest.mark.parametrize("record", [
    lambda launches: launches.create_launch(CALLER, LAUNCH),
    lambda launches: launches.create_corrections(CALLER, LaunchCorrectionCreate(winch_id=1, left=5)),
], ids=["launch", "correction"])
async def test_the_winch_is_locked_before_anything_else(record, repos, tx, launches):
    """Otherwise a launch that waited for the lock would miss what it was waiting for, or have an old time."""
    calls = Mock()
    for name, repository in vars(repos).items():
        calls.attach_mock(repository, name)
    calls.clock.return_value = NOW

    await record(LaunchService(tx, now=calls.clock))

    assert calls.mock_calls[0] == call.winches.lock(1)
    assert calls.clock.call_count == 1


@pytest.mark.asyncio
async def test_the_time_is_the_real_utc_time_unless_told_otherwise(tx, launches):
    before = datetime.now(timezone.utc)
    launch = await LaunchService(tx).create_launch(CALLER, LAUNCH)

    assert before <= launch.timestamp <= datetime.now(timezone.utc)
    assert launch.timestamp.utcoffset() == timedelta(0)


# --- Correcting the brought-forward numbers ---


def correction(drum: str, number: int, **changes) -> NewLaunch:
    new = NewLaunch(launch_number=number, squadron_id=SQN_A, winch_id=1, drum=drum,
                    timestamp=datetime(2026, 6, 5, 23, 59, 59), operator_sn="OP-A", remarks="corrected brought forward")
    return replace(new, **changes)


@pytest.mark.asyncio
@pytest.mark.parametrize("times", [1, 2])
@pytest.mark.parametrize(("numbers", "saved"), [
    ({"left": 50, "right": 80}, [correction("left", 50), correction("right", 80)]),
    ({"left": 0}, [correction("left", 0)]),
    ({"right": 0}, [correction("right", 0)]),
])
async def test_each_corrected_drum_is_saved_as_the_last_launch_of_yesterday(numbers, saved, times, repos, tx, launches):
    tx.times = times  # a database that retries runs it all again

    created = await launches.create_corrections(CALLER, LaunchCorrectionCreate(winch_id=1, **numbers))

    first_id = created[0].launch_id
    assert created == [Launch(launch_id=first_id + i, **asdict(new)) for i, new in enumerate(saved)]
    assert repos.launches.add.await_args_list == [call(new) for new in saved] * times


@pytest.mark.asyncio
@pytest.mark.parametrize(("given", "used"), [
    ({}, {"operator_sn": "OP-A2"}),
    ({"squadron_id": "", "operator_sn": ""}, {"operator_sn": "OP-A2"}),
    ({"squadron_id": "  ", "operator_sn": "  "}, {"operator_sn": "OP-A2"}),
    ({"squadron_id": " A VGS ", "operator_sn": " OP-A "}, {"operator_sn": "OP-A"}),
])
async def test_a_correction_falls_back_to_who_signed_the_inspection(given, used, repos, launches):
    repos.day_logs.latest_inspection.return_value = day_log("di", operator_sn="OP-A2")

    [created] = await launches.create_corrections(BYPASS, LaunchCorrectionCreate(winch_id=1, left=5, **given))

    assert created == Launch(launch_id=1, **asdict(correction("left", 5, **used)))
    repos.day_logs.latest_inspection.assert_awaited_once_with(1, DAY)


@pytest.mark.asyncio
async def test_a_corrections_own_squadron_is_used_over_the_inspections(repos, launches):
    repos.day_logs.latest_inspection.return_value = day_log("di", squadron_id=SQN_B)

    [created] = await launches.create_corrections(
        CALLER, LaunchCorrectionCreate(winch_id=1, left=5, squadron_id=SQN_A),
    )

    assert created.squadron_id == SQN_A


MISSING = "Missing squadron_id or operator_sn for launch correction"


@pytest.mark.asyncio
@pytest.mark.parametrize(("principal", "winch_id", "finished", "inspection", "error", "message"), [
    pytest.param(CALLER, 99, True, None, NotFound, "Winch not found", id="winch-missing"),
    pytest.param(CALLER, 2, True, None, Forbidden, WINCH_REFUSED, id="winch-refused"),
    pytest.param(CALLER, 1, True, None, RuleViolation, FINISHED, id="day-finished"),
    pytest.param(CALLER, 1, False, None, RuleViolation,
                 "A signed Daily Inspection (DI) for this winch on today's date is required before recording corrections",
                 id="no-inspection"),
    pytest.param(CALLER, 1, False, {"squadron_id": SQN_B, "operator_sn": ""}, RuleViolation, MISSING, id="no-operator"),
    pytest.param(CALLER, 1, False, {"squadron_id": "", "operator_sn": "OP-A2"}, RuleViolation, MISSING, id="no-squadron"),
    pytest.param(CALLER, 1, False, {"squadron_id": SQN_B, "operator_sn": "OP-A2"}, Forbidden,
                 "Operator does not match the authenticated user", id="operator-refused"),
    pytest.param(CALLER, 1, False, {"squadron_id": SQN_B}, Forbidden,
                 "Correction squadron and operator must match the authorized winch", id="squadron"),
    # Only a caller that bypasses the operator check can get this far.
    pytest.param(BYPASS, 1, False, {"operator_sn": "OP-B"}, Forbidden,
                 "Correction squadron and operator must match the authorized winch", id="operator-squadron"),
])
async def test_correction_refusals_run_in_order(principal, winch_id, finished, inspection, error, message, repos, launches):
    repos.day_logs.has_finish_day.return_value = finished
    repos.day_logs.latest_inspection.return_value = inspection and day_log("di", **inspection)

    await assert_refused(
        launches.create_corrections(principal, LaunchCorrectionCreate(winch_id=winch_id, left=5)), error, message,
    )
    repos.launches.add.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("record", [
    lambda launches: launches.create_launch(CALLER, LAUNCH),
    lambda launches: launches.create_corrections(CALLER, LaunchCorrectionCreate(winch_id=1, left=5)),
], ids=["launch", "correction"])
async def test_nothing_is_recorded_once_someone_else_signs_on(record, repos, launches):
    repos.day_logs.current_sign_on.return_value = day_log("sign_on", operator_sn="OP-A2")

    await assert_refused(record(launches), Forbidden, "Another operator has signed on to this winch")
    repos.day_logs.current_sign_on.assert_awaited_once_with(1, DAY)


# --- Remarks, repairs and undo ---


def remark(launches, launch_id: int = 1):
    return launches.add_remark(CALLER, RemarkCreate(launch_id=launch_id, remark="late release"))


def repair(launches, launch_id: int = 1):
    return launches.add_repair(CALLER, RepairCreate(launch_id=launch_id, repair="rope", supervisor_id="OP-A2"))


def undo(launches, launch_id: int = 1):
    return launches.delete(CALLER, launch_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(("write", "text"), [(remark, "late release"), (repair, "Repair: rope S_id: OP-A2")])
@pytest.mark.parametrize(("before", "joined"), [(None, ""), ("PLF", "PLF, "), ("", ", ")])
async def test_text_is_added_after_what_is_already_there(write, text, before, joined, repos, launches):
    launch = replace(SAVED, remarks=before)
    repos.launches.get.side_effect = {1: launch}.get

    assert await write(launches) == replace(launch, remarks=joined + text)
    repos.launches.set_remarks.assert_awaited_once_with(1, joined + text)


@pytest.mark.asyncio
async def test_undo_deletes_the_launch(repos, launches):
    await undo(launches)

    repos.launches.delete.assert_awaited_once_with(1)


@pytest.mark.asyncio
@pytest.mark.parametrize(("write", "missing"), [
    (remark, "No previous launch"), (repair, "No previous launch"), (undo, "Launch not found"),
])
async def test_a_launch_the_caller_may_not_change_is_refused(write, missing, repos, launches):
    await assert_refused(write(launches, 99), NotFound, missing)
    await assert_refused(write(launches, SAVED_B.launch_id), Forbidden, WINCH_REFUSED)

    repos.launches.set_remarks.assert_not_awaited()
    repos.launches.delete.assert_not_awaited()


# --- Reading ---


@pytest.mark.asyncio
async def test_list_for_day_returns_that_winchs_launches(repos, launches):
    repos.launches.list_for_day.return_value = [SAVED]

    assert await launches.list_for_day(CALLER, 1, DAY) == [SAVED]
    repos.launches.list_for_day.assert_awaited_once_with(1, DAY)


@pytest.mark.asyncio
async def test_listing_a_winch_the_caller_may_not_use_is_refused(launches):
    await assert_refused(launches.list_for_day(CALLER, 99, DAY), NotFound, "Winch not found")
    await assert_refused(launches.list_for_day(CALLER, 2, DAY), Forbidden, WINCH_REFUSED)
