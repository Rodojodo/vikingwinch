from datetime import date, datetime, timezone
import pytest

from domain.day_log.entities import DayLog
from domain.day_log.model import Day_Log
from domain.day_log.repository import (
    DayLogRepository,
    has_di_for_day,
    has_finish_day_for_day,
    get_di_for_day,
)


def make_day_log(**overrides) -> Day_Log:
    defaults = dict(
        squadron_id="123 VGS",
        winch_id=1,
        type="sign_on",
        timestamp=datetime.now(timezone.utc),
        operator_sn="12345678",
        trainee=None,
        hours=100.5
    )
    return Day_Log(**{**defaults, **overrides})


@pytest.mark.asyncio
async def test_list_for_day_success(db_session):
    # Arrange: Seed test database
    mock_log_1 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 15, 0))
    mock_log_2 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 16, 0))
    mock_log_3 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 17, 0))
    db_session.add_all([mock_log_1, mock_log_2, mock_log_3])
    await db_session.commit()

    # Act
    result = await DayLogRepository(db_session).list_for_day(1, date(2026, 6, 6))

    # Assert
    assert len(result) == 3
    assert result[0].squadron_id == "123 VGS"


@pytest.mark.asyncio
async def test_list_for_day_filters_out_other_dates(db_session):
    today_log_1 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 15, 0))
    today_log_2 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 12, 30, 0))
    other_day_log = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 5, 18, 45, 0))
    db_session.add_all([today_log_1, other_day_log, today_log_2])
    await db_session.commit()

    result = await DayLogRepository(db_session).list_for_day(1, date(2026, 6, 6))

    assert len(result) == 2
    assert all(log.timestamp.date() == date(2026, 6, 6) for log in result)
    assert {log.timestamp.hour for log in result} == {9, 12}


@pytest.mark.asyncio
async def test_list_for_day_returns_empty_list_when_no_matches(db_session):
    db_session.add_all(
        [
            make_day_log(winch_id=1, timestamp=datetime(2026, 6, 5, 9, 15, 0)),
            make_day_log(winch_id=1, timestamp=datetime(2026, 6, 7, 9, 15, 0)),
        ]
    )
    await db_session.commit()

    result = await DayLogRepository(db_session).list_for_day(1, date(2026, 6, 6))

    assert result == []


@pytest.mark.asyncio
async def test_list_for_day_filters_out_other_winches(db_session):
    winch_1_log_1 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 15, 0))
    winch_1_log_2 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 10, 30, 0))
    winch_2_log = make_day_log(winch_id=2, timestamp=datetime(2026, 6, 6, 9, 45, 0))
    db_session.add_all([winch_1_log_1, winch_2_log, winch_1_log_2])
    await db_session.commit()

    result = await DayLogRepository(db_session).list_for_day(1, date(2026, 6, 6))

    assert len(result) == 2
    assert all(log.winch_id == 1 for log in result)
    assert {log.timestamp.hour for log in result} == {9, 10}


@pytest.mark.asyncio
async def test_latest_hours_success(db_session):
    db_session.add_all([
        make_day_log(winch_id=1, hours=100.0, timestamp=datetime(2026, 6, 6, 9, 15, 0)),
        make_day_log(winch_id=1, hours=105.5, timestamp=datetime(2026, 6, 6, 10, 15, 0)),
        make_day_log(winch_id=1, hours=None, timestamp=datetime(2026, 6, 6, 11, 15, 0)),
    ])
    await db_session.commit()
    result = await DayLogRepository(db_session).latest_hours(1)
    assert result == 105.5


@pytest.mark.asyncio
async def test_latest_hours_returns_none_when_no_records(db_session):
    db_session.add_all([
        make_day_log(winch_id=2, hours=111.1, timestamp=datetime(2026, 6, 6, 9, 15, 0)),
    ])
    await db_session.commit()
    result = await DayLogRepository(db_session).latest_hours(1)
    assert result is None


@pytest.mark.asyncio
async def test_add_day_log_success(db_session):
    from domain.day_log.repository import add_day_log
    from domain.day_log.schema import DayLogCreate

    payload = DayLogCreate(
        squadron_id="123 VGS",
        type="cable_check",
        operator_sn="OFF-1002",
    )

    log = await add_day_log(db_session, 1, payload)
    assert log.id is not None
    assert log.winch_id == 1
    assert log.type == "cable_check"
    assert log.operator_sn == "OFF-1002"


@pytest.mark.asyncio
async def test_has_di_for_day_success(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(winch_id=1, type="sign_on", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        make_day_log(winch_id=1, type="di", timestamp=datetime(2026, 6, 6, 8, 30, 0)),
        make_day_log(winch_id=2, type="di", timestamp=datetime(2026, 6, 6, 8, 30, 0)),
    ])
    await db_session.commit()

    assert await has_di_for_day(db_session, 1, target_date) is True
    assert await has_di_for_day(db_session, 2, target_date) is True
    assert await has_di_for_day(db_session, 3, target_date) is False
    assert await has_di_for_day(db_session, 1, date(2026, 6, 7)) is False


@pytest.mark.asyncio
async def test_has_di_for_day_no_di_entry(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(winch_id=1, type="sign_on", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        make_day_log(winch_id=1, type="finish_day", timestamp=datetime(2026, 6, 6, 17, 0, 0)),
    ])
    await db_session.commit()

    assert await has_di_for_day(db_session, 1, target_date) is False


@pytest.mark.asyncio
async def test_has_cable_check(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(winch_id=1, type="cable_check", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        make_day_log(winch_id=2, type="sign_on", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
    ])
    await db_session.commit()

    assert await DayLogRepository(db_session).has_cable_check(1, target_date) is True
    assert await DayLogRepository(db_session).has_cable_check(2, target_date) is False
    assert await DayLogRepository(db_session).has_cable_check(1, date(2026, 6, 7)) is False


@pytest.mark.asyncio
async def test_has_finish_day_for_day(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(winch_id=1, type="finish_day", timestamp=datetime(2026, 6, 6, 17, 0, 0)),
        make_day_log(winch_id=2, type="finish_day", timestamp=datetime(2026, 6, 5, 17, 0, 0)),
    ])
    await db_session.commit()

    assert await has_finish_day_for_day(db_session, 1, target_date) is True
    assert await has_finish_day_for_day(db_session, 2, target_date) is False
    assert await has_finish_day_for_day(db_session, 1, date(2026, 6, 7)) is False


@pytest.mark.asyncio
async def test_get_di_for_day(db_session):
    target_date = date(2026, 6, 6)
    di1 = make_day_log(winch_id=1, type="di", operator_sn="OP-1", timestamp=datetime(2026, 6, 6, 8, 0, 0))
    di2 = make_day_log(winch_id=1, type="di", operator_sn="OP-2", timestamp=datetime(2026, 6, 6, 9, 0, 0))
    db_session.add_all([di1, di2])
    await db_session.commit()

    latest_di = await get_di_for_day(db_session, 1, target_date)
    assert latest_di is not None
    assert latest_di.operator_sn == "OP-2"

    none_di = await get_di_for_day(db_session, 1, date(2026, 6, 7))
    assert none_di is None


@pytest.mark.asyncio
async def test_current_sign_on_is_the_latest_one_for_that_winch_and_day(db_session):
    morning, noon = datetime(2026, 6, 6, 9, 0, 0), datetime(2026, 6, 6, 12, 0, 0)
    db_session.add_all([
        # Two at the same moment: the later entry wins.
        make_day_log(id=1, operator_sn="OP-1", timestamp=noon),
        make_day_log(id=2, operator_sn="OP-2", timestamp=noon, trainee="TRN-1", hours=None),
        make_day_log(id=3, operator_sn="OP-3", timestamp=morning),
        make_day_log(id=4, operator_sn="OP-4", timestamp=datetime(2026, 6, 6, 15, 0, 0), type="cable_check"),
        make_day_log(id=5, operator_sn="OP-5", timestamp=datetime(2026, 6, 6, 15, 0, 0), winch_id=2),
        make_day_log(id=6, operator_sn="OP-6", timestamp=datetime(2026, 6, 7, 0, 0, 0)),
        make_day_log(id=7, operator_sn="OP-7", timestamp=datetime(2026, 6, 5, 23, 59, 59)),
    ])
    await db_session.commit()
    day_logs = DayLogRepository(db_session)

    assert await day_logs.current_sign_on(1, date(2026, 6, 6)) == DayLog(
        id=2, squadron_id="123 VGS", winch_id=1, type="sign_on", timestamp=noon,
        operator_sn="OP-2", trainee="TRN-1", hours=None,
    )
    assert await day_logs.current_sign_on(3, date(2026, 6, 6)) is None


@pytest.mark.asyncio
async def test_list_for_squadron_day_covers_every_winch_but_only_that_day(db_session):
    db_session.add_all([
        make_day_log(id=1, timestamp=datetime(2026, 6, 6, 0, 0, 0), hours=None),
        make_day_log(id=2, winch_id=2, timestamp=datetime(2026, 6, 6, 23, 59, 59)),
        make_day_log(id=3, timestamp=datetime(2026, 6, 5, 23, 59, 59)),
        make_day_log(id=4, timestamp=datetime(2026, 6, 7, 0, 0, 0)),
        make_day_log(id=5, squadron_id="456 VGS", timestamp=datetime(2026, 6, 6, 9, 0, 0)),
    ])
    await db_session.commit()

    logs = await DayLogRepository(db_session).list_for_squadron_day("123 VGS", date(2026, 6, 6))

    assert sorted(log.id for log in logs) == [1, 2]
    assert logs[0] == DayLog(id=1, squadron_id="123 VGS", winch_id=1, type="sign_on",
                             timestamp=datetime(2026, 6, 6, 0, 0, 0), operator_sn="12345678", trainee=None, hours=None)
