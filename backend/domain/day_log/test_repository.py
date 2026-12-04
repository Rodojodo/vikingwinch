from datetime import date, datetime, timezone
import pytest
import pytest_asyncio

from domain.day_log.model import Day_Log
from domain.day_log.repository import (
    get_day_log_from_date,
    has_di_for_day,
    has_cable_check_for_day,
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


@pytest_asyncio.fixture(autouse=True)
async def parent_rows(seed, db_session):
    """Squadron, winches and operators the day logs below refer to.

    The test DB enforces foreign keys (conftest), as MySQL does, so a day log
    can only be inserted once these exist.
    """
    await seed.squadron("123 VGS")
    await seed.winch(1, "123 VGS")
    await seed.winch(2, "123 VGS")
    await seed.operator("12345678", "123 VGS")
    await seed.operator("OFF-1002", "123 VGS")
    await seed.operator("OP-1", "123 VGS")
    await seed.operator("OP-2", "123 VGS")
    await db_session.commit()


@pytest.mark.asyncio
async def test_get_day_log_from_date_success(db_session):
    # Arrange: Seed test database
    mock_log_1 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 15, 0))
    mock_log_2 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 16, 0))
    mock_log_3 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 17, 0))
    db_session.add_all([mock_log_1, mock_log_2, mock_log_3])
    await db_session.commit()

    # Act
    result = await get_day_log_from_date(db_session, 1, date(2026, 6, 6))

    # Assert
    assert len(result) == 3
    assert result[0].squadron_id == "123 VGS"


@pytest.mark.asyncio
async def test_get_day_log_from_date_filters_out_other_dates(db_session):
    today_log_1 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 15, 0))
    today_log_2 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 12, 30, 0))
    other_day_log = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 5, 18, 45, 0))
    db_session.add_all([today_log_1, other_day_log, today_log_2])
    await db_session.commit()

    result = await get_day_log_from_date(db_session, 1, date(2026, 6, 6))

    assert len(result) == 2
    assert all(log.timestamp.date() == date(2026, 6, 6) for log in result)
    assert {log.timestamp.hour for log in result} == {9, 12}


@pytest.mark.asyncio
async def test_get_day_log_from_date_returns_empty_list_when_no_matches(db_session):
    db_session.add_all(
        [
            make_day_log(winch_id=1, timestamp=datetime(2026, 6, 5, 9, 15, 0)),
            make_day_log(winch_id=1, timestamp=datetime(2026, 6, 7, 9, 15, 0)),
        ]
    )
    await db_session.commit()

    result = await get_day_log_from_date(db_session, 1, date(2026, 6, 6))

    assert result == []


@pytest.mark.asyncio
async def test_get_day_log_from_date_filters_out_other_winches(db_session):
    winch_1_log_1 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 9, 15, 0))
    winch_1_log_2 = make_day_log(winch_id=1, timestamp=datetime(2026, 6, 6, 10, 30, 0))
    winch_2_log = make_day_log(winch_id=2, timestamp=datetime(2026, 6, 6, 9, 45, 0))
    db_session.add_all([winch_1_log_1, winch_2_log, winch_1_log_2])
    await db_session.commit()

    result = await get_day_log_from_date(db_session, 1, date(2026, 6, 6))

    assert len(result) == 2
    assert all(log.winch_id == 1 for log in result)
    assert {log.timestamp.hour for log in result} == {9, 10}


@pytest.mark.asyncio
async def test_get_winch_hours_success(db_session):
    from domain.day_log.repository import get_winch_hours
    db_session.add_all([
        make_day_log(winch_id=1, hours=100.0, timestamp=datetime(2026, 6, 6, 9, 15, 0)),
        make_day_log(winch_id=1, hours=105.5, timestamp=datetime(2026, 6, 6, 10, 15, 0)),
    ])
    await db_session.commit()
    result = await get_winch_hours(db_session, 1)
    assert result == 105.5


@pytest.mark.asyncio
async def test_get_winch_hours_returns_none_when_no_records(db_session):
    from domain.day_log.repository import get_winch_hours
    db_session.add_all([
        make_day_log(winch_id=2, hours=111.1, timestamp=datetime(2026, 6, 6, 9, 15, 0)),
    ])
    await db_session.commit()
    result = await get_winch_hours(db_session, 1)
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
async def test_has_cable_check_for_day(db_session):
    target_date = date(2026, 6, 6)
    db_session.add_all([
        make_day_log(winch_id=1, type="cable_check", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        make_day_log(winch_id=2, type="sign_on", timestamp=datetime(2026, 6, 6, 8, 0, 0)),
    ])
    await db_session.commit()

    assert await has_cable_check_for_day(db_session, 1, target_date) is True
    assert await has_cable_check_for_day(db_session, 2, target_date) is False
    assert await has_cable_check_for_day(db_session, 1, date(2026, 6, 7)) is False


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
