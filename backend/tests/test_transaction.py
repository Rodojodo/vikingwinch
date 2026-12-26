"""The transaction runner: one new session per run, saved only if the function returns."""
import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from conftest import TestingSessionLocal
from core.errors import Forbidden
from database.transaction import TransactionRunner
from domain.squadron.model import Squadron

pytestmark = pytest.mark.asyncio


@pytest.fixture
def tx(db_session):
    return TransactionRunner(TestingSessionLocal, lambda session: SimpleNamespace(session=session))


async def write(repos, squadron_id="A VGS"):
    repos.session.add(Squadron(id=squadron_id))
    await repos.session.flush()


async def saved() -> list[str]:
    async with TestingSessionLocal() as session:
        return list(await session.scalars(select(Squadron.id)))


async def test_returns_the_result_and_saves(tx):
    async def work(repos):
        await write(repos)
        return "result"

    assert await tx.run(work) == "result"
    assert await saved() == ["A VGS"]


@pytest.mark.parametrize("error", [
    Forbidden("no"),
    ValueError("bug"),
    OperationalError("SELECT 1", {}, Exception("connection lost")),
], ids=["domain", "unexpected", "database"])
async def test_an_error_saves_nothing_and_comes_out_unchanged(tx, error):
    async def work(repos):
        await write(repos)
        raise error

    with pytest.raises(type(error)) as caught:
        await tx.run(work)

    assert caught.value is error
    assert await saved() == []


async def test_a_failed_commit_is_an_error_and_saves_nothing(tx):
    await tx.run(write)

    async def work(repos):
        await write(repos, "B VGS")
        # Not flushed, so the duplicate is only found by the commit.
        repos.session.add(Squadron(id="A VGS"))

    with pytest.raises(IntegrityError):
        await tx.run(work)

    assert await saved() == ["A VGS"]


async def test_cancelling_saves_nothing(tx):
    written = asyncio.Event()

    async def work(repos):
        await write(repos)
        written.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(tx.run(work))
    await written.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert await saved() == []


async def test_every_run_gets_a_new_session(tx):
    async def session_used(repos):
        return repos.session

    assert await tx.run(session_used) is not await tx.run(session_used)
