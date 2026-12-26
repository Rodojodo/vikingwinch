from dataclasses import asdict, replace
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import event, select
from sqlalchemy.dialects import mysql

from domain.launch import entities
from domain.launch.model import Launch
from domain.launch.repository import LaunchRepository
from domain.operator.model import Operator
from domain.squadron.model import Squadron
from domain.winch.model import Winch


# Helper function to create test Launch objects with sensible defaults
def make_launch(**overrides) -> Launch:
    defaults = dict(
        squadron_id="123 VGS",
        winch_id=1,
        drum="left",
        timestamp=datetime(2026, 6, 6, 9, 15, 0),
        operator_sn="12345678",
        remarks=None,
    )
    return Launch(**{**defaults, **overrides})


PLAIN = entities.Launch(
    launch_id=1, launch_number=8, squadron_id="123 VGS", winch_id=1, drum="left",
    timestamp=datetime(2026, 6, 6, 9, 15, 0), operator_sn="12345678", remarks="PLF",
)


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"drum": "left", "launch_number": 8, "remarks": None},
    {"drum": "right", "launch_number": None, "remarks": "corrected brought forward"},
])
async def test_add_saves_the_launch_and_returns_it_as_given(changes, db_session):
    new = replace(entities.NewLaunch(
        launch_number=8, squadron_id="123 VGS", winch_id=1, drum="left",
        timestamp=datetime(2026, 6, 6, 9, 15, 0, tzinfo=timezone.utc), operator_sn="12345678", remarks=None,
    ), **changes)

    launch = await LaunchRepository(db_session).add(new)

    # Not read back: the database drops the time zone, which the response needs.
    assert launch == entities.Launch(launch_id=launch.launch_id, **asdict(new))
    db_session.expire_all()
    saved = (await db_session.scalars(select(Launch))).one()
    assert saved.to_entity(entities.Launch) == replace(launch, timestamp=datetime(2026, 6, 6, 9, 15, 0))


@pytest.mark.asyncio
async def test_get_returns_the_launch_or_nothing(db_session):
    db_session.add_all([make_launch(launch_id=1, launch_number=8, remarks="PLF"), make_launch(launch_id=2)])
    await db_session.commit()

    assert await LaunchRepository(db_session).get(1) == PLAIN
    assert await LaunchRepository(db_session).get(99) is None


@pytest.mark.asyncio
async def test_set_remarks_and_delete_change_only_that_launch(db_session):
    db_session.add_all([make_launch(launch_id=launch_id, remarks="PLF") for launch_id in (1, 2, 3)])
    await db_session.commit()
    launches = LaunchRepository(db_session)

    await launches.set_remarks(1, "PLF, late release")
    await launches.delete(2)
    await db_session.commit()

    db_session.expire_all()
    saved = {launch.launch_id: launch.remarks for launch in await db_session.scalars(select(Launch))}
    assert saved == {1: "PLF, late release", 3: "PLF"}


@pytest.mark.asyncio
async def test_last_number_is_from_the_newest_launch_with_a_number(db_session):
    db_session.add_all([
        make_launch(launch_id=1, launch_number=100),
        # A correction: entered later than launch 100, but dated the night before.
        make_launch(launch_id=2, launch_number=20, timestamp=datetime(2026, 6, 5, 23, 59, 59)),
        make_launch(launch_id=3, launch_number=None),  # burn
        make_launch(launch_id=4, launch_number=7, drum="right"),
        make_launch(launch_id=5, launch_number=300, winch_id=2),
        make_launch(launch_id=6, launch_number=None, winch_id=3),
    ])
    await db_session.commit()
    launches = LaunchRepository(db_session)

    assert await launches.last_number(1, "left") == 20
    assert await launches.last_number(1, "right") == 7
    assert await launches.last_number(3, "left") is None


@pytest.mark.asyncio
async def test_last_number_waits_for_an_undo_in_progress(db_session):
    # SQLite ignores row locks, so look at the query as MySQL would get it.
    queries = []
    event.listen(db_session.sync_session, "do_orm_execute",
                 lambda state: queries.append(str(state.statement.compile(dialect=mysql.dialect()))))

    await LaunchRepository(db_session).last_number(1, "left")

    assert [query.endswith("FOR UPDATE") for query in queries] == [True]


@pytest.mark.asyncio
async def test_list_for_day_success(db_session):
    """Test retrieving launches from a specific date and winch."""
    db_session.add_all(
        [
            make_launch(timestamp=datetime(2026, 6, 6, 8, 0, 0)),
            make_launch(timestamp=datetime(2026, 6, 6, 12, 30, 0), drum="right"),
            make_launch(timestamp=datetime(2026, 6, 5, 23, 59, 59)),  # Previous day
            make_launch(winch_id=2, timestamp=datetime(2026, 6, 6, 10, 0, 0)),  # Different winch
        ]
    )
    await db_session.commit()

    result = await LaunchRepository(db_session).list_for_day(1, date(2026, 6, 6))

    # Verify we only get launches for the specified date and winch
    assert len(result) == 2
    assert all(launch.winch_id == 1 for launch in result)
    assert all(launch.timestamp.date() == date(2026, 6, 6) for launch in result)
    assert {launch.timestamp.hour for launch in result} == {8, 12}


@pytest.mark.asyncio
async def test_list_for_day_returns_empty_list_when_no_matches(db_session):
    """Test that an empty list is returned when no launches match the criteria."""
    db_session.add_all(
        [
            make_launch(timestamp=datetime(2026, 6, 5, 8, 0, 0)),
            make_launch(winch_id=2, timestamp=datetime(2026, 6, 6, 8, 0, 0)),
        ]
    )
    await db_session.commit()

    result = await LaunchRepository(db_session).list_for_day(1, date(2026, 6, 6))

    assert result == []


@pytest.mark.asyncio
async def test_list_for_day_orders_by_launch_id_asc(db_session):
    """Test that list_for_day orders records by launch_id ASC."""
    squadron = Squadron(id="123 VGS")
    winch = Winch(id=1, registration="EF 34 GH", squadron_id="123 VGS")
    operator = Operator(service_no="12345678", auth_subject="oid1", name="Op", squadron_id="123 VGS", qualification_level="operator")
    db_session.add_all([squadron, winch, operator])
    await db_session.commit()

    l1 = make_launch(launch_number=100, timestamp=datetime(2026, 6, 6, 9, 0, 0))
    l2 = make_launch(launch_number=20, timestamp=datetime(2026, 6, 6, 9, 30, 0), remarks="corrected brought forward")
    l3 = make_launch(launch_number=21, timestamp=datetime(2026, 6, 6, 10, 0, 0))
    db_session.add_all([l1, l2, l3])
    await db_session.commit()

    results = await LaunchRepository(db_session).list_for_day(1, date(2026, 6, 6))
    assert len(results) == 3
    assert [r.launch_id for r in results] == sorted([r.launch_id for r in results])
    assert results[1].remarks == "corrected brought forward"
    assert results[1].launch_number == 20


@pytest.mark.asyncio
async def test_list_for_day_returns_plain_launches(db_session):
    db_session.add(make_launch(launch_id=1, launch_number=8, remarks="PLF"))
    await db_session.commit()

    assert await LaunchRepository(db_session).list_for_day(1, date(2026, 6, 6)) == [PLAIN]


@pytest.mark.asyncio
async def test_last_number_before(db_session):
    """Test retrieving brought forward values for a winch."""
    squadron = Squadron(id="123 VGS")
    winch = Winch(id=1, registration="EF 34 GH", squadron_id="123 VGS")
    db_session.add_all([squadron, winch])
    
    # Add historical launches for previous days
    db_session.add_all(
        [
            make_launch(launch_number=10, timestamp=datetime(2026, 6, 4, 8, 0, 0), drum="left"),
            make_launch(launch_number=11, timestamp=datetime(2026, 6, 5, 8, 0, 0), drum="left"),
            make_launch(launch_number=None, timestamp=datetime(2026, 6, 5, 9, 0, 0), drum="left"), # burn
            make_launch(launch_number=5, timestamp=datetime(2026, 6, 4, 12, 30, 0), drum="right"),
            make_launch(winch_id=2, launch_number=100, timestamp=datetime(2026, 6, 5, 10, 0, 0), drum="left"),  # Different winch
        ]
    )
    await db_session.commit()

    # Get brought forward for current day (2026, 6, 6)
    launches = LaunchRepository(db_session)

    # Expect last valid left is 11, right is 5
    assert await launches.last_number_before(1, "left", date(2026, 6, 6)) == 11
    assert await launches.last_number_before(1, "right", date(2026, 6, 6)) == 5


@pytest.mark.asyncio
async def test_next_day_brought_forward_with_correction(db_session):
    """Test last_number_before reflects the latest correction before current_day."""
    squadron = Squadron(id="123 VGS")
    winch = Winch(id=1, registration="EF 34 GH", squadron_id="123 VGS")
    operator = Operator(service_no="12345678", auth_subject="oid1", name="Op", squadron_id="123 VGS", qualification_level="operator")
    db_session.add_all([squadron, winch, operator])

    # Day 1: normal launch 10, then downward correction to 5
    l1 = make_launch(launch_number=10, timestamp=datetime(2026, 6, 5, 9, 0, 0), drum="left")
    c1 = make_launch(
        launch_number=5,
        timestamp=datetime(2026, 6, 5, 10, 0, 0),
        drum="left",
        remarks="corrected brought forward",
    )
    db_session.add_all([l1, c1])
    await db_session.commit()

    launches = LaunchRepository(db_session)
    assert await launches.last_number_before(1, "left", date(2026, 6, 6)) == 5
    assert await launches.last_number_before(1, "right", date(2026, 6, 6)) is None


@pytest.mark.asyncio
async def test_last_number_before_uses_the_latest_time_then_the_highest_id(db_session):
    midnight, evening = datetime(2026, 6, 6, 0, 0, 0), datetime(2026, 6, 5, 18, 0, 0)
    db_session.add_all([
        make_launch(launch_id=1, launch_number=30, timestamp=evening),
        make_launch(launch_id=2, launch_number=12, timestamp=evening),
        # Entered later, but for an earlier time.
        make_launch(launch_id=3, launch_number=50, timestamp=datetime(2026, 6, 5, 9, 0, 0)),
        make_launch(launch_id=4, launch_number=99, timestamp=midnight),
    ])
    await db_session.commit()

    assert await LaunchRepository(db_session).last_number_before(1, "left", date(2026, 6, 6)) == 12


@pytest.mark.asyncio
async def test_delete_for_winches_leaves_other_squadrons_and_winches_alone(db_session):
    db_session.add_all([
        make_launch(launch_id=1, winch_id=1),
        make_launch(launch_id=2, winch_id=2),
        make_launch(launch_id=3, winch_id=3),
        make_launch(launch_id=4, winch_id=1, squadron_id="456 VGS"),
    ])
    await db_session.commit()

    await LaunchRepository(db_session).delete_for_winches("123 VGS", (1, 2))
    await db_session.commit()

    assert sorted(await db_session.scalars(select(Launch.launch_id))) == [3, 4]
