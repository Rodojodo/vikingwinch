import pytest

from core.errors import Forbidden
from core.principal import Principal
from domain.squadron.service import SquadronService

CALLER = Principal(subject="user", squadron_id="A VGS", operator_sn="OP-A")


@pytest.mark.asyncio
@pytest.mark.parametrize("exists", [True, False])
async def test_exists_answers_for_the_callers_squadron(exists, repos, tx):
    repos.squadrons.exists.return_value = exists

    assert await SquadronService(tx).exists(CALLER, "A VGS") is exists
    repos.squadrons.exists.assert_awaited_once_with("A VGS")


@pytest.mark.asyncio
async def test_exists_refuses_another_squadron(repos, tx):
    with pytest.raises(Forbidden, match="^Squadron is not authorized$"):
        await SquadronService(tx).exists(CALLER, "B VGS")

    repos.squadrons.exists.assert_not_awaited()
