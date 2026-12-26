from dataclasses import asdict, replace
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from domain.day_log.entities import DayLog, NewDayLog
from domain.day_log.model import Day_Log
from domain.day_log.repository import DayLogRepository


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
async def test_add_saves_the_log_and_returns_it_as_given(db_session):
    new_log = NewDayLog(
        squadron_id="123 VGS", winch_id=1, type="cable_check", timestamp=datetime(2026, 6, 6, 9, 0, 0, tzinfo=timezone.utc),
        operator_sn="OFF-1002", trainee="TRN-1", hours=100.5,
    )

    log = await DayLogRepository(db_session).add(new_log)

    # Not read back: the database drops the time zone, which the response needs.
    assert log == DayLog(id=log.id, **asdict(new_log))
    db_session.expire_all()
    saved = (await db_session.scalars(select(Day_Log))).one()
    assert saved.to_entity(DayLog) == replace(log, timestamp=datetime(2026, 6, 6, 9, 0, 0))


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
async def test_has_finish_day(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(winch_id=1, type="finish_day", timestamp=datetime(2026, 6, 6, 17, 0, 0)),
        make_day_log(winch_id=2, type="finish_day", timestamp=datetime(2026, 6, 5, 17, 0, 0)),
        make_day_log(winch_id=3, type="di", timestamp=datetime(2026, 6, 6, 17, 0, 0)),
    ])
    await db_session.commit()
    day_logs = DayLogRepository(db_session)

    assert await day_logs.has_finish_day(1, target_date) is True
    assert await day_logs.has_finish_day(2, target_date) is False
    assert await day_logs.has_finish_day(3, target_date) is False
    assert await day_logs.has_finish_day(1, date(2026, 6, 7)) is False


@pytest.mark.asyncio
async def test_latest_inspection_is_the_newest_one_for_that_winch_and_day(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(id=1, winch_id=1, type="di", operator_sn="OP-2", timestamp=datetime(2026, 6, 6, 9, 0, 0)),
        make_day_log(id=2, winch_id=1, type="di", operator_sn="OP-1", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        make_day_log(id=3, winch_id=1, type="sign_on", operator_sn="OP-3", timestamp=datetime(2026, 6, 6, 10, 0, 0)),
        make_day_log(id=4, winch_id=2, type="di", operator_sn="OP-4", timestamp=datetime(2026, 6, 6, 10, 0, 0)),
        make_day_log(id=5, winch_id=3, type="sign_on", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        make_day_log(id=6, winch_id=3, type="finish_day", timestamp=datetime(2026, 6, 6, 17, 0, 0)),
    ])
    await db_session.commit()
    day_logs = DayLogRepository(db_session)

    assert (await day_logs.latest_inspection(1, target_date)).operator_sn == "OP-2"
    assert (await day_logs.latest_inspection(2, target_date)).operator_sn == "OP-4"
    assert await day_logs.latest_inspection(3, target_date) is None
    assert await day_logs.latest_inspection(1, date(2026, 6, 7)) is None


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


@pytest.mark.asyncio
async def test_delete_for_winches_leaves_other_squadrons_and_winches_alone(db_session):
    db_session.add_all([
        make_day_log(id=1, winch_id=1),
        make_day_log(id=2, winch_id=2),
        make_day_log(id=3, winch_id=3),
        make_day_log(id=4, winch_id=1, squadron_id="456 VGS"),
    ])
    await db_session.commit()

    await DayLogRepository(db_session).delete_for_winches("123 VGS", (1, 2))
    await db_session.commit()

    assert sorted(await db_session.scalars(select(Day_Log.id))) == [3, 4]
