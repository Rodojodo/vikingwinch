from datetime import datetime, timedelta
from unittest.mock import call

import pytest
from sqlalchemy import func, select

from conftest import TestingSessionLocal
from core.errors import Forbidden, NotFound
from core.principal import Principal
from database.transaction import TransactionRunner
from domain.day_log.model import Day_Log
from domain.launch.model import Launch
from domain.operator.model import Operator
from domain.repositories import Repos
from domain.reset.service import ResetService
from domain.squadron.model import Squadron
from domain.winch.model import Winch

ADMIN = Principal(subject="admin", squadron_id="testvgs", operator_sn="ADMIN-1")


@pytest.fixture(autouse=True)
def one_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_OPERATOR_SERVICE_NOS", "ADMIN-1")


def assert_nothing_changed(repos) -> None:
    for repository in (repos.day_logs, repos.launches):
        repository.delete_for_winches.assert_not_awaited()
        repository.add.assert_not_awaited()


@pytest.mark.asyncio
async def test_reset_is_idempotent_with_hardcoded_test_state(db_session, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "preview")
    db_session.add_all(
        [
            Squadron(id="testvgs"),
            Operator(
                service_no="ADMIN-1",
                auth_subject="admin",
                name="Admin",
                squadron_id="testvgs",
                qualification_level="examiner",
            ),
            Winch(id=101, registration="First", squadron_id="testvgs"),
            Winch(id=102, registration="Second", squadron_id="testvgs"),
        ]
    )
    await db_session.commit()
    reset = ResetService(TransactionRunner(TestingSessionLocal, Repos))

    first_result = await reset.reset(ADMIN)
    second_result = await reset.reset(ADMIN)

    assert first_result == second_result
    logs = (await db_session.scalars(select(Day_Log).order_by(Day_Log.winch_id))).all()
    launches = (await db_session.scalars(select(Launch).order_by(Launch.winch_id, Launch.drum))).all()
    assert {log.winch_id: log.hours for log in logs} == {101: 315.6, 102: 285.1}
    assert all(log.type == "finish_day" for log in logs)
    assert all(log.timestamp.date() < datetime.now().date() for log in logs)
    assert len(launches) == 4
    assert {
        (launch.winch_id, launch.drum): launch.launch_number
        for launch in launches
    } == {
        (101, "left"): 3156,
        (101, "right"): 3142,
        (102, "left"): 3156,
        (102, "right"): 3142,
    }
    assert {(row.squadron_id, row.operator_sn) for row in (*logs, *launches)} == {("testvgs", "ADMIN-1")}
    assert {launch.remarks for launch in launches} == {"development reset brought forward"}
    assert await db_session.scalar(select(func.count()).select_from(Day_Log)) == 2
    assert await db_session.scalar(select(func.count()).select_from(Launch)) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("environment", ["local", "PREVIEW"])
async def test_a_reset_that_runs_twice_repeats_itself_exactly(environment, repos, tx, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", environment)
    tx.times = 2  # a database that retries runs it all again

    before = datetime.now() - timedelta(days=1)
    result = await ResetService(tx).reset(ADMIN)
    after = datetime.now() - timedelta(days=1)

    for repository, rows in ((repos.day_logs, 2), (repos.launches, 4)):
        assert repository.delete_for_winches.await_args_list == [call("testvgs", (101, 102))] * 2
        saved = [added.args[0] for added in repository.add.await_args_list]
        assert len(saved) == rows * 2
        assert saved[:rows] == saved[rows:]
        assert all(before <= row.timestamp <= after for row in saved)
        # Old rows go first, or the reset would delete its own.
        assert [name for name, *_ in repository.mock_calls] == (["delete_for_winches"] + ["add"] * rows) * 2
    assert result["finish_day"] in {before.date().isoformat(), after.date().isoformat()}


@pytest.mark.asyncio
@pytest.mark.parametrize("environment", ["production", "", None])
async def test_reset_is_unavailable_outside_development(environment, repos, tx, monkeypatch):
    if environment is None:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
    else:
        monkeypatch.setenv("ENVIRONMENT", environment)

    with pytest.raises(NotFound, match="^Development reset is unavailable$"):
        await ResetService(tx).reset(ADMIN)
    assert_nothing_changed(repos)


@pytest.mark.asyncio
@pytest.mark.parametrize("environment", ["local", "production"])
@pytest.mark.parametrize("operator_sn", ["OP-A", None])
async def test_only_an_admin_learns_whether_the_reset_is_available(environment, operator_sn, repos, tx, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", environment)
    caller = Principal(subject="user", squadron_id="testvgs", operator_sn=operator_sn, bypass_authorization=True)

    with pytest.raises(Forbidden, match="^Administrator access is required$"):
        await ResetService(tx).reset(caller)
    assert_nothing_changed(repos)
