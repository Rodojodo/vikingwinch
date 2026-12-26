"""Signing in: matching a Clerk user to an operator. No database needed."""
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from core.errors import Forbidden, ServiceUnavailable
from domain.operator.entities import NewOperator, Operator
from domain.operator.identity import ClerkOperator
from domain.operator.service import OperatorService

PROFILE = ClerkOperator(service_no="OP-1", name="Jane Smith", squadron_id="A VGS")
JANE = Operator(service_no="OP-1", name="Jane Smith", squadron_id="A VGS", qualification_level="operator")
NEW_JANE = NewOperator(
    service_no="OP-1", auth_subject="user_1", name="Jane Smith", squadron_id="A VGS", qualification_level="operator",
)


@pytest.fixture
def sign_in(repos, tx):
    """Sign in as user_1, with this reply from Clerk."""
    repos.squadrons.exists.return_value = True

    async def resolve(profile: ClerkOperator = PROFILE) -> Operator:
        return await OperatorService(tx, AsyncMock(return_value=profile)).resolve("user_1")

    return resolve


def link(repos, linked: Operator | None, *others: Operator) -> None:
    """Link user_1 to an operator, and save others that belong to someone else."""
    saved = {o.service_no: o for o in (linked, *others) if o}
    repos.operators.get_by_auth_subject.side_effect = {"user_1": linked}.get
    # A new object each time, as the real repository returns.
    repos.operators.get.side_effect = lambda sn: replace(saved[sn]) if sn in saved else None


def assert_nothing_written(repos) -> None:
    repos.operators.add.assert_not_awaited()
    repos.operators.update_identity.assert_not_awaited()


@pytest.mark.asyncio
async def test_first_sign_in_adds_the_operator(repos, sign_in):
    repos.operators.add.return_value = JANE

    assert await sign_in() == JANE
    repos.operators.add.assert_awaited_once_with(NEW_JANE)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"name": "Jane Jones"}, {"squadron_id": "B VGS"}], ids=["name", "squadron"])
async def test_a_changed_profile_updates_the_operator(change, repos, sign_in):
    link(repos, JANE)
    changed = replace(JANE, **change)

    assert await sign_in(replace(PROFILE, **change)) == changed
    repos.operators.update_identity.assert_awaited_once_with(
        "OP-1", name=changed.name, squadron_id=changed.squadron_id,
    )
    repos.operators.add.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_unchanged_profile_writes_nothing(repos, sign_in):
    link(repos, JANE)

    assert await sign_in() == JANE
    assert_nothing_written(repos)


@pytest.mark.asyncio
async def test_a_squadron_that_does_not_exist_is_refused(repos, sign_in):
    repos.squadrons.exists.side_effect = lambda squadron_id: squadron_id != "GHOST VGS"

    with pytest.raises(Forbidden, match="^Operator's squadron is not configured$"):
        await sign_in(replace(PROFILE, squadron_id="GHOST VGS"))
    assert_nothing_written(repos)


@pytest.mark.asyncio
@pytest.mark.parametrize(("linked", "number", "message"), [
    pytest.param(None, "OP-2", "Operator service number is already linked to another identity",
                 id="new-user-with-a-taken-number"),
    pytest.param(JANE, "OP-2", "Operator service number is already linked to another identity",
                 id="changed-to-a-taken-number"),
    pytest.param(JANE, "OP-3", "Provider operator number does not match the linked identity",
                 id="changed-to-a-free-number"),
])
async def test_a_conflicting_number_is_refused(linked, number, message, repos, sign_in):
    link(repos, linked, replace(JANE, service_no="OP-2"))

    with pytest.raises(Forbidden, match=f"^{message}$"):
        await sign_in(replace(PROFILE, service_no=number))
    assert_nothing_written(repos)


@pytest.mark.asyncio
async def test_no_transaction_starts_when_clerk_fails():
    tx = AsyncMock()
    clerk = AsyncMock(side_effect=ServiceUnavailable("Clerk is unavailable"))

    with pytest.raises(ServiceUnavailable, match="^Clerk is unavailable$"):
        await OperatorService(tx, clerk).resolve("user_1")

    clerk.assert_awaited_once_with("user_1")
    tx.run.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_repeated_transaction_adds_the_same_operator(repos, tx, sign_in):
    repos.operators.add.return_value = JANE
    tx.times = 2

    assert await sign_in() == JANE
    assert [call.args for call in repos.operators.add.await_args_list] == [(NEW_JANE,), (NEW_JANE,)]
