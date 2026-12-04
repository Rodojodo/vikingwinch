"""FR-027: a repair requires a launch, non-empty repair text, distinct worker
and supervisor, worker and supervisor from the authorised squadron, and a
principal authorised for the winch (pairwise, strategy §5).

Fit criterion (strategy §1): every pairwise row passes, and identical worker
and supervisor means the repository is never called.

Six two-level factors (1 = valid value, 0 = invalid value):

    F1 launch exists                        0: launch id that does not exist
    F2 repair text non-empty                0: whitespace only (the UI trims too)
    F3 worker != supervisor                 0: supervisor_id == worker_sn
    F4 worker in authorised squadron        0: worker from squadron B
    F5 supervisor in authorised squadron    0: supervisor from squadron B
    F6 principal authorised for the winch   0: principal from squadron B

Constraint: when F3 = 0 the supervisor is the worker, so F4 = F5.

The 8 rows (instead of 64 full combinations) are the all-valid row, one row per
factor with only that factor invalid, and the all-invalid row. Together they
hold every pair of values for every pair of factors, which
``test_fr027_rows_cover_every_pair_of_factor_values`` checks. Single-fault rows
assert the exact status code; the all-invalid row asserts only a 4xx, because
the first failing check masks the others.

Expected API contract (not implemented yet, finding F-01): the payload gains
``worker_sn``; blank text or worker == supervisor -> 422; launch missing -> 404;
principal not authorised, or worker/supervisor outside the authorised squadron
-> 403. Rows that fail on today's code are ``xfail(strict=True)``: once the API
is fixed they pass, strict mode turns that into a failure, and the marker must
be removed.

Oracles: status code; a spy on ``add_repair_to_launch`` (never called on
rejection); the launch's stored remarks (unchanged on rejection).
"""

from dataclasses import dataclass
from itertools import combinations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from domain.launch import repository as launch_repo
from domain.launch.model import Launch
from main import app

SQN_A = "A VGS"  # the winch's squadron, i.e. the authorised squadron
SQN_B = "B VGS"
WINCH_A = 1
LAUNCH_ID = 20
MISSING_LAUNCH = 9999
REPAIR_TEXT = "Replaced weak link"
ORIGINAL_REMARKS = "PLF"

FACTORS = (
    "F1 launch exists",
    "F2 repair text non-empty",
    "F3 worker != supervisor",
    "F4 worker in authorised squadron",
    "F5 supervisor in authorised squadron",
    "F6 principal authorised for the winch",
)

F01 = pytest.mark.xfail(
    strict=True,
    reason=(
        "F-01: POST /launches/repairs has no worker_sn field and no FR-027 checks "
        "(launch/schema.py:40-43, launch/router.py:192-213)"
    ),
)


@dataclass(frozen=True)
class Row:
    levels: tuple[int, int, int, int, int, int]  # F1..F6, 1 = valid, 0 = invalid
    status: int | None  # exact expected status; None = any 4xx


PAIRWISE_ROWS = [
    pytest.param(Row((1, 1, 1, 1, 1, 1), 200), id="V-all-valid", marks=F01),
    pytest.param(Row((0, 1, 1, 1, 1, 1), 404), id="E1-launch-missing"),
    pytest.param(Row((1, 0, 1, 1, 1, 1), 422), id="E2-blank-text", marks=F01),
    pytest.param(Row((1, 1, 0, 1, 1, 1), 422), id="E3-worker-is-supervisor", marks=F01),
    pytest.param(Row((1, 1, 1, 0, 1, 1), 403), id="E4-worker-other-squadron", marks=F01),
    pytest.param(Row((1, 1, 1, 1, 0, 1), 403), id="E5-supervisor-other-squadron", marks=F01),
    pytest.param(Row((1, 1, 1, 1, 1, 0), 403), id="E6-principal-not-authorised"),
    pytest.param(Row((0, 0, 0, 0, 0, 0), None), id="X-all-invalid"),
]


def build_request(levels) -> tuple[tuple[str, str], dict]:
    launch_ok, text_ok, distinct, worker_ok, supervisor_ok, principal_ok = levels
    worker = "W-A" if worker_ok else "W-B"
    supervisor = ("S-A" if supervisor_ok else "S-B") if distinct else worker
    principal = ("P-A", SQN_A) if principal_ok else ("P-B", SQN_B)
    payload = {
        "launch_id": LAUNCH_ID if launch_ok else MISSING_LAUNCH,
        "repair": REPAIR_TEXT if text_ok else "   ",
        "worker_sn": worker,
        "supervisor_id": supervisor,
    }
    return principal, payload


@pytest_asyncio.fixture
async def world(seed, db_session):
    await seed.squadron(SQN_A)
    await seed.squadron(SQN_B)
    await seed.winch(WINCH_A, SQN_A)
    for service_no in ("P-A", "W-A", "S-A"):
        await seed.operator(service_no, SQN_A)
    for service_no in ("P-B", "W-B", "S-B"):
        await seed.operator(service_no, SQN_B)
    await seed.launch(LAUNCH_ID, WINCH_A, SQN_A, "P-A", remarks=ORIGINAL_REMARKS)
    await db_session.commit()


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def stored_remarks(db_session) -> str | None:
    return await db_session.scalar(select(Launch.remarks).where(Launch.launch_id == LAUNCH_ID))


@pytest.mark.asyncio
@pytest.mark.parametrize("row", PAIRWISE_ROWS)
async def test_fr027_repair(row, world, as_principal, db_session, mocker):
    principal, payload = build_request(row.levels)
    as_principal(*principal)
    spy = mocker.spy(launch_repo, "add_repair_to_launch")

    async with client() as ac:
        response = await ac.post("/launches/repairs", json=payload)

    remarks = await stored_remarks(db_session)
    if row.status == 200:
        assert response.status_code == 200, response.text
        assert spy.call_count == 1
        # The record must name both people, or the two-person sign-off is lost.
        for part in (REPAIR_TEXT, payload["worker_sn"], payload["supervisor_id"]):
            assert part in remarks
        return

    if row.status is None:
        assert 400 <= response.status_code < 500, response.text
    else:
        assert response.status_code == row.status, response.text
    assert spy.call_count == 0
    assert remarks == ORIGINAL_REMARKS


def test_fr027_rows_cover_every_pair_of_factor_values():
    rows = [param.values[0].levels for param in PAIRWISE_ROWS]
    for i, j in combinations(range(len(FACTORS)), 2):
        seen = {(row[i], row[j]) for row in rows}
        assert seen == {(0, 0), (0, 1), (1, 0), (1, 1)}, (FACTORS[i], FACTORS[j], seen)
    for row in rows:
        # A worker who is also the supervisor can only be in one squadron.
        assert row[2] == 1 or row[3] == row[4], row
