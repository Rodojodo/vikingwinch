"""FR-024: launch creation, deletion and correction are authorised against the
authenticated principal and the selected winch (decision table, strategy §5).

Fit criterion (strategy §1): an unauthorised principal gets 403 (404 for a
missing target) and the repository is never called.

Oracles, for every rule:
  1. the HTTP status code;
  2. a spy on the repository function records its call count (0 on rejection);
  3. the launches table is unchanged on rejection.

Principals come from the ``as_principal`` factory, which uses a real provider
("clerk"), so the checks in auth.py run instead of the early return for the
default "test" principal (test-plan §2, finding F-03).

World: winch 1 belongs to squadron A. Operators OP-A and OP-A2 are in A, OP-B is
in B. The principal is OP-A with a squadron claim of A unless a rule changes it.

Decision table for POST /launches and POST /launches/corrections
("-" = don't care: an earlier condition already decides the outcome):

    Condition                                       R0  R1  R2  R3  R4  R5  R6  R7  R8
    C1 winch exists                                 T   F   T   T   T   T   T   T   T
    C2 principal's operator exists                  T   -   F   T   T   T   T   T   T
    C3 principal's operator is in winch's squadron  T   -   -   F   T   T   T   T   T
    C4 principal's squadron claim = winch's         T   -   -   -   F   T   T   T   T
    C5 payload operator exists                      T   -   -   -   -   F   T   T   T
    C6 payload operator = principal's operator      T   -   -   -   -   -   F   F   T
    C7 payload operator is in winch's squadron      T   -   -   -   -   -   T   F   T
    C8 payload squadron = winch's squadron          T   -   -   -   -   -   -   -   F
    Action: status (create / correction)            201 404 403 403 403 404 403 403 403
    Action: repository called                       yes no  no  no  no  no  no  no  no

C7 = F with C6 = T cannot occur: the payload operator would then be the
principal's operator, which C3 places in the winch's squadron. auth.py:238
(operator squadron = principal's claim) follows from C3, C4 and C6, so it has
no row of its own. Principal mode is excluded (finding F-04).

DELETE /launches/{id} has no payload operator or squadron, so its table is the
launch-exists condition plus C2 to C4 (rules D0 to D4 below).
"""

from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from domain.launch import repository as launch_repo
from domain.launch.model import Launch
from main import app

SQN_A = "A VGS"
SQN_B = "B VGS"
WINCH_A = 1
MISSING_WINCH = 999
LAUNCH_ID = 10
MISSING_LAUNCH = 9999


@dataclass(frozen=True)
class Rule:
    principal: tuple[str, str]  # (operator_sn, squadron claim)
    status: int
    payload: dict = field(default_factory=dict)  # overrides of the valid payload


# One rule per column of the table in the module docstring.
CREATE_OR_CORRECT_RULES = [
    pytest.param(Rule(("OP-A", SQN_A), 201), id="R0-all-conditions-hold"),
    pytest.param(Rule(("OP-A", SQN_A), 404, {"winch_id": MISSING_WINCH}), id="R1-winch-missing"),
    pytest.param(Rule(("GHOST", SQN_A), 403, {"operator_sn": "GHOST"}), id="R2-principal-operator-unknown"),
    pytest.param(Rule(("OP-B", SQN_A), 403, {"operator_sn": "OP-B"}), id="R3-principal-operator-in-other-squadron"),
    pytest.param(Rule(("OP-A", SQN_B), 403), id="R4-principal-claims-other-squadron"),
    pytest.param(Rule(("OP-A", SQN_A), 404, {"operator_sn": "GHOST"}), id="R5-payload-operator-unknown"),
    pytest.param(Rule(("OP-A", SQN_A), 403, {"operator_sn": "OP-A2"}), id="R6-payload-operator-not-principal"),
    pytest.param(Rule(("OP-A", SQN_A), 403, {"operator_sn": "OP-B"}), id="R7-payload-operator-other-squadron"),
    pytest.param(Rule(("OP-A", SQN_A), 403, {"squadron_id": SQN_B}), id="R8-payload-squadron-other"),
]

DELETE_RULES = [
    pytest.param(("OP-A", SQN_A), LAUNCH_ID, 204, id="D0-all-conditions-hold"),
    pytest.param(("OP-A", SQN_A), MISSING_LAUNCH, 404, id="D1-launch-missing"),
    pytest.param(("GHOST", SQN_A), LAUNCH_ID, 403, id="D2-principal-operator-unknown"),
    pytest.param(("OP-B", SQN_A), LAUNCH_ID, 403, id="D3-principal-operator-in-other-squadron"),
    pytest.param(("OP-A", SQN_B), LAUNCH_ID, 403, id="D4-principal-claims-other-squadron"),
]

VALID_CREATE = {"squadron_id": SQN_A, "winch_id": WINCH_A, "operator_sn": "OP-A", "drum": "left"}
VALID_CORRECTION = {"squadron_id": SQN_A, "winch_id": WINCH_A, "operator_sn": "OP-A", "left": 50}


@pytest_asyncio.fixture
async def world(seed, db_session):
    await seed.squadron(SQN_A)
    await seed.squadron(SQN_B)
    await seed.winch(WINCH_A, SQN_A)
    await seed.operator("OP-A", SQN_A)
    await seed.operator("OP-A2", SQN_A)
    await seed.operator("OP-B", SQN_B)
    # Today's cable check and DI, so create and correction reach their auth checks.
    await seed.day_log("cable_check", WINCH_A, SQN_A, "OP-A")
    await seed.day_log("di", WINCH_A, SQN_A, "OP-A", hours=100.0)
    await seed.launch(LAUNCH_ID, WINCH_A, SQN_A, "OP-A")
    await db_session.commit()


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def launch_count(db_session) -> int:
    return await db_session.scalar(select(func.count()).select_from(Launch))


@pytest.mark.asyncio
@pytest.mark.parametrize("rule", CREATE_OR_CORRECT_RULES)
async def test_fr024_create_launch(rule, world, as_principal, db_session, mocker):
    as_principal(*rule.principal)
    spy = mocker.spy(launch_repo, "add_launch")
    before = await launch_count(db_session)

    async with client() as ac:
        response = await ac.post("/launches", json={**VALID_CREATE, **rule.payload})

    expected = rule.status
    assert response.status_code == expected, response.text
    if expected == 201:
        assert spy.call_count == 1
        assert await launch_count(db_session) == before + 1
    else:
        assert spy.call_count == 0
        assert await launch_count(db_session) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("rule", CREATE_OR_CORRECT_RULES)
async def test_fr024_create_correction(rule, world, as_principal, db_session, mocker):
    as_principal(*rule.principal)
    spy = mocker.spy(launch_repo, "add_launch_correction")
    before = await launch_count(db_session)

    async with client() as ac:
        response = await ac.post("/launches/corrections", json={**VALID_CORRECTION, **rule.payload})

    expected = rule.status
    assert response.status_code == expected, response.text
    if expected == 201:
        assert spy.call_count == 1
        assert await launch_count(db_session) == before + 1
    else:
        assert spy.call_count == 0
        assert await launch_count(db_session) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(("principal", "launch_id", "expected"), DELETE_RULES)
async def test_fr024_delete_launch(principal, launch_id, expected, world, as_principal, db_session, mocker):
    as_principal(*principal)
    spy = mocker.spy(launch_repo, "delete_launch")
    before = await launch_count(db_session)

    async with client() as ac:
        response = await ac.delete(f"/launches/{launch_id}")

    assert response.status_code == expected, response.text
    if expected == 204:
        assert spy.call_count == 1
        assert await launch_count(db_session) == before - 1
    else:
        assert spy.call_count == 0
        assert await launch_count(db_session) == before
        assert await db_session.get(Launch, LAUNCH_ID) is not None
