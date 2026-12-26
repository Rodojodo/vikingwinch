import pytest
from sqlalchemy import event
from sqlalchemy.dialects import mysql

from domain.winch import entities
from domain.winch.repository import WinchRepository
from domain.winch.model import Winch


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [WinchRepository.get, WinchRepository.lock])
async def test_get_and_lock_return_the_winch_or_nothing(read, db_session):
    db_session.add_all([
        Winch(id=17, registration="AB 12 CD", squadron_id="123 VGS"),
        Winch(id=22, registration="EF 34 GH", squadron_id="123 VGS"),
    ])
    await db_session.commit()
    winches = WinchRepository(db_session)

    assert await read(winches, 17) == entities.Winch(id=17, registration="AB 12 CD", squadron_id="123 VGS")
    assert await read(winches, 99) is None


@pytest.mark.asyncio
async def test_only_lock_locks_the_row(db_session):
    # SQLite ignores row locks, so look at the query as MySQL would get it.
    queries = []
    event.listen(db_session.sync_session, "do_orm_execute",
                 lambda state: queries.append(str(state.statement.compile(dialect=mysql.dialect()))))

    await WinchRepository(db_session).get(17)
    await WinchRepository(db_session).lock(17)

    assert [query.endswith("FOR UPDATE") for query in queries] == [False, True]


@pytest.mark.asyncio
async def test_list_for_squadron_returns_only_that_squadrons_winches(db_session):
    db_session.add_all([
        Winch(id=17, registration="AB 12 CD", squadron_id="123 VGS"),
        Winch(id=22, registration="EF 34 GH", squadron_id="123 VGS"),
        Winch(id=30, registration="IJ 56 KL", squadron_id="456 VGS"),
    ])
    await db_session.commit()
    winches = WinchRepository(db_session)

    assert await winches.list_for_squadron("123 VGS") == [
        entities.Winch(id=17, registration="AB 12 CD", squadron_id="123 VGS"),
        entities.Winch(id=22, registration="EF 34 GH", squadron_id="123 VGS"),
    ]
    assert await winches.list_for_squadron("EMPTY VGS") == []
