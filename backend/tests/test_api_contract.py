"""What the API answers today, pinned before the service split (#150).

These tests go through the API and look only at responses and saved rows, so
they must keep passing, unedited, while the code behind the endpoints moves.
Launch permissions are in domain/launch/test_authorization_rules.py.

World: winches 1 and 2 belong to squadrons A and B. OP-A and OP-A2 are in A,
OP-B is in B. EMPTY VGS has no operators and no winches. The caller is OP-A.
"""
from datetime import datetime, time, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

import auth
from auth import Principal, get_current_principal
from database.session import get_db
from domain.day_log.model import Day_Log
from domain.launch.model import Launch
from domain.operator.model import Operator
from domain.squadron.model import Squadron
from domain.winch.model import Winch
from main import app

SQN_A, SQN_B, SQN_EMPTY, SQN_MISSING = "A VGS", "B VGS", "EMPTY VGS", "GHOST VGS"
DAY = "2026-06-06"
MORNING = datetime(2026, 6, 6, 9, 0, 0)

WINCH_NOT_FOUND = "Winch not found"
WINCH_REFUSED = "Operator is not authorized for this winch"
SQUADRON_REFUSED = "Squadron is not authorized"
OPERATOR_REFUSED = "Operator does not match the authenticated user"
DAY_LOG_MISMATCH = "Day-log squadron and operator must match the authorized winch"
OUTAGE = "Database temporarily unavailable; retry shortly."

OP_A = {"service_no": "OP-A", "name": "Operator OP-A", "squadron_id": SQN_A, "qualification_level": "operator"}
OP_A2 = {**OP_A, "service_no": "OP-A2", "name": "Operator OP-A2"}
WINCH_1 = {"id": 1, "registration": "W1", "squadron_id": SQN_A}


@pytest_asyncio.fixture
async def world(db_session):
    db_session.add_all([Squadron(id=sqn) for sqn in (SQN_A, SQN_B, SQN_EMPTY)])
    db_session.add_all([
        Winch(id=1, registration="W1", squadron_id=SQN_A),
        Winch(id=2, registration="W2", squadron_id=SQN_B),
    ])
    db_session.add_all([
        Operator(service_no=sn, auth_subject=f"user_{sn}", name=f"Operator {sn}", squadron_id=sqn,
                 qualification_level="operator")
        for sn, sqn in [("OP-A", SQN_A), ("OP-A2", SQN_A), ("OP-B", SQN_B)]
    ])
    await db_session.commit()
    sign_in()
    return db_session


def sign_in(operator_sn: str | None = "OP-A", squadron_id: str = SQN_A, **extra) -> None:
    principal = Principal(subject="user", squadron_id=squadron_id, operator_sn=operator_sn, **extra)
    app.dependency_overrides[get_current_principal] = lambda: principal


async def call(method: str, path: str, **kwargs) -> httpx.Response:
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as ac:
        return await ac.request(method, path, **kwargs)


def assert_refused(response: httpx.Response, status: int, detail: str) -> None:
    assert (response.status_code, response.json()) == (status, {"detail": detail})


async def seed_launch(db_session, launch_id: int, **overrides) -> dict:
    """Save a launch and return it as the API should show it."""
    values = {
        "launch_id": launch_id, "launch_number": launch_id, "squadron_id": SQN_A, "winch_id": 1, "drum": "left",
        "timestamp": MORNING, "operator_sn": "OP-A", "remarks": None, **overrides,
    }
    db_session.add(Launch(**values))
    await db_session.commit()
    return {**values, "timestamp": values["timestamp"].isoformat()}


async def seed_log(db_session, log_id: int, **overrides) -> dict:
    """Save a day log and return it as the API should show it."""
    values = {
        "id": log_id, "squadron_id": SQN_A, "winch_id": 1, "type": "sign_on", "timestamp": MORNING,
        "operator_sn": "OP-A", "trainee": None, "hours": None, **overrides,
    }
    db_session.add(Day_Log(**values))
    await db_session.commit()
    return {**values, "timestamp": values["timestamp"].isoformat()}


async def open_today(db_session) -> None:
    """Sign today's inspection and cable check, so launches and corrections are allowed."""
    now = datetime.now(timezone.utc)
    await seed_log(db_session, 901, type="di", timestamp=now)
    await seed_log(db_session, 902, type="cable_check", timestamp=now)


async def record_launch(**overrides) -> httpx.Response:
    return await call("POST", "/launches", json={
        "squadron_id": SQN_A, "winch_id": 1, "operator_sn": "OP-A", "drum": "left", **overrides,
    })


async def count(db_session, model) -> int:
    return await db_session.scalar(select(func.count()).select_from(model))


# --- Every endpoint that names a winch or a squadron ---

WINCH_READS = [
    "/winches/{winch}",
    "/winch/{winch}/bf_info?day=" + DAY,
    "/winch/{winch}/day_data?day=" + DAY,
    "/winch/{winch}/export_data?squadron_id=A%20VGS&day=" + DAY,
    "/winch/{winch}/day_log?day=" + DAY,
    "/winch/{winch}/hours",
    "/launches?winch_id={winch}&day=" + DAY,
]

SQUADRON_READS = [
    "/squadrons/{squadron}/exists",
    "/squadrons/{squadron}/operators",
    "/squadrons/{squadron}/winches",
    "/squadrons/{squadron}/winch_status?day=" + DAY,
]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", WINCH_READS)
async def test_winch_read_refuses_missing_winch(path, world):
    assert_refused(await call("GET", path.format(winch=999)), 404, WINCH_NOT_FOUND)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", WINCH_READS)
async def test_winch_read_refuses_another_squadrons_winch(path, world):
    assert_refused(await call("GET", path.format(winch=2)), 403, WINCH_REFUSED)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", SQUADRON_READS)
async def test_squadron_read_refuses_another_squadron(path, world):
    assert_refused(await call("GET", path.format(squadron=SQN_B)), 403, SQUADRON_REFUSED)


@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "nothing_there"), [
    ("/squadrons/{squadron}/operators", "Operators not found"),
    ("/squadrons/{squadron}/winches", "Winches not found"),
    ("/squadrons/{squadron}/winch_status?day=" + DAY, "Winches not found"),
])
async def test_squadron_list_says_what_is_missing(path, nothing_there, world):
    sign_in(squadron_id=SQN_MISSING)
    assert_refused(await call("GET", path.format(squadron=SQN_MISSING)), 404, "Squadron not found")

    sign_in(squadron_id=SQN_EMPTY)
    assert_refused(await call("GET", path.format(squadron=SQN_EMPTY)), 404, nothing_there)


# --- Launches ---


@pytest.mark.asyncio
async def test_launches_are_listed_for_one_winch_and_day(world):
    second = await seed_launch(world, 2, timestamp=MORNING, remarks="PLF")
    first = await seed_launch(world, 1, timestamp=MORNING + timedelta(hours=1), drum="right")
    await seed_launch(world, 3, timestamp=MORNING - timedelta(days=1))
    await seed_launch(world, 4, squadron_id=SQN_B, winch_id=2)

    response = await call("GET", f"/launches?winch_id=1&day={DAY}")

    assert response.status_code == 200
    assert response.json() == [first, second], "ordered by launch ID, not by time"


@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "body"), [
    ("/launches/remarks", {"remark": "PLF"}),
    ("/launches/repairs", {"repair": "rope", "supervisor_id": "OP-A2"}),
])
async def test_remark_and_repair_refusals(path, body, world):
    await seed_launch(world, 1, squadron_id=SQN_B, winch_id=2, operator_sn="OP-B", remarks="kept")

    assert_refused(await call("POST", path, json={"launch_id": 999, **body}), 404, "No previous launch")
    assert_refused(await call("POST", path, json={"launch_id": 1, **body}), 403, WINCH_REFUSED)
    assert await world.scalar(text("SELECT remarks FROM launches WHERE launch_id = 1")) == "kept"


@pytest.mark.asyncio
async def test_remarks_and_repairs_are_joined_in_order(world):
    launch = await seed_launch(world, 1)

    first = await call("POST", "/launches/remarks", json={"launch_id": 1, "remark": "PLF"})
    await call("POST", "/launches/remarks", json={"launch_id": 1, "remark": "late release"})
    last = await call("POST", "/launches/repairs", json={"launch_id": 1, "repair": "rope", "supervisor_id": "OP-A2"})

    assert (first.status_code, first.json()) == (200, {**launch, "remarks": "PLF"})
    assert last.status_code == 200
    assert last.json() == {**launch, "remarks": "PLF, late release, Repair: rope S_id: OP-A2"}


@pytest.mark.asyncio
async def test_empty_remark_still_counts_as_a_remark(world):
    await seed_launch(world, 1, remarks="")

    response = await call("POST", "/launches/remarks", json={"launch_id": 1, "remark": "PLF"})

    assert response.json()["remarks"] == ", PLF"


@pytest.mark.asyncio
async def test_launch_numbers_run_in_order_for_each_drum(world):
    await open_today(world)

    left = [(await record_launch()).json()["launch_number"] for _ in range(5)]
    right = (await record_launch(drum="right")).json()["launch_number"]

    assert left == [1, 2, 3, 4, 5]
    assert right == 1


@pytest.mark.asyncio
async def test_burn_has_no_number_and_uses_none_up(world):
    await open_today(world)

    numbers = [(await record_launch(is_burn=burn)).json()["launch_number"] for burn in (False, True, True, False)]

    assert numbers == [1, None, None, 2]


@pytest.mark.asyncio
@pytest.mark.parametrize("corrected", [20, 150])
async def test_next_launch_follows_a_correction_up_or_down(corrected, world):
    await open_today(world)
    await seed_launch(world, 1, launch_number=100)

    correction = await call("POST", "/launches/corrections", json={"winch_id": 1, "left": corrected})

    assert correction.status_code == 201
    assert (await record_launch()).json()["launch_number"] == corrected + 1


@pytest.mark.asyncio
async def test_correction_without_an_inspection_is_refused(world):
    response = await call("POST", "/launches/corrections", json={"winch_id": 1, "left": 5})

    assert_refused(
        response, 400,
        "A signed Daily Inspection (DI) for this winch on today's date is required before recording corrections",
    )


@pytest.mark.asyncio
async def test_correction_needs_an_operator_from_the_request_or_the_inspection(world):
    await seed_log(world, 1, type="di", timestamp=datetime.now(timezone.utc), operator_sn="")

    response = await call("POST", "/launches/corrections", json={"winch_id": 1, "operator_sn": "  ", "left": 5})

    assert_refused(response, 400, "Missing squadron_id or operator_sn for launch correction")
    assert await count(world, Launch) == 0


@pytest.mark.asyncio
async def test_launch_under_a_trainee_from_another_squadron_is_refused(world):
    await open_today(world)
    await seed_log(world, 1, trainee="OP-B", timestamp=datetime.now(timezone.utc))

    assert_refused(await record_launch(operator_sn="OP-B"), 403, "Operator is outside your authorized squadron")
    assert await count(world, Launch) == 0


# --- Day logs ---


@pytest.mark.asyncio
async def test_day_logs_are_listed_for_one_winch_and_day(world):
    inspection = await seed_log(world, 1, type="di", hours=100.5)
    sign_on = await seed_log(world, 2, trainee="OP-A2")
    await seed_log(world, 3, timestamp=MORNING - timedelta(days=1))
    await seed_log(world, 4, squadron_id=SQN_B, winch_id=2)

    response = await call("GET", f"/winch/1/day_log?day={DAY}")

    assert response.status_code == 200
    assert sorted(response.json(), key=lambda log: log["id"]) == [inspection, sign_on]


@pytest.mark.asyncio
async def test_hours_are_the_latest_recorded(world):
    assert_refused(await call("GET", "/winch/1/hours"), 404, "No day-log entries for this winch")

    await seed_log(world, 1, hours=105.5)
    await seed_log(world, 2, hours=100.0, timestamp=MORNING - timedelta(days=1))
    await seed_log(world, 3, timestamp=MORNING + timedelta(hours=1))
    response = await call("GET", "/winch/1/hours")

    assert (response.status_code, response.json()) == (200, {"hours": 105.5})


@pytest.mark.asyncio
@pytest.mark.parametrize(("winch", "changes", "status", "detail"), [
    pytest.param(999, {}, 404, WINCH_NOT_FOUND, id="winch-missing"),
    pytest.param(2, {}, 403, WINCH_REFUSED, id="winch-in-other-squadron"),
    pytest.param(1, {"operator_sn": "NOBODY"}, 404, "Operator not found", id="operator-missing"),
    pytest.param(1, {"operator_sn": "OP-A2"}, 403, OPERATOR_REFUSED, id="operator-is-not-the-caller"),
    pytest.param(1, {"squadron_id": SQN_B}, 403, DAY_LOG_MISMATCH, id="payload-names-other-squadron"),
])
async def test_day_log_is_refused(winch, changes, status, detail, world):
    body = {"squadron_id": SQN_A, "type": "di", "operator_sn": "OP-A", **changes}

    assert_refused(await call("POST", f"/winch/{winch}/day_log", json=body), status, detail)
    assert await count(world, Day_Log) == 0


@pytest.mark.asyncio
async def test_day_log_operator_must_be_in_the_winchs_squadron(world):
    # Only a caller that bypasses the operator check can get this far.
    sign_in(bypass_authorization=True)
    body = {"squadron_id": SQN_A, "type": "di", "operator_sn": "OP-B"}

    assert_refused(await call("POST", "/winch/1/day_log", json=body), 403, DAY_LOG_MISMATCH)


# --- Operators and squadrons ---


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/operators/me", "/operators/OP-A"])
async def test_operator_can_read_themselves(path, world):
    response = await call("GET", path)

    assert (response.status_code, response.json()) == (200, OP_A)


@pytest.mark.asyncio
async def test_operator_refusals(world):
    assert_refused(await call("GET", "/operators/OP-A2"), 403, OPERATOR_REFUSED)
    assert_refused(await call("GET", "/operators/NOBODY"), 404, "Operator not found")

    sign_in(operator_sn=None)
    assert_refused(await call("GET", "/operators/me"), 403, "Authenticated user is not mapped to an operator")

    sign_in(squadron_id=SQN_B)
    assert_refused(await call("GET", "/operators/me"), 403, "Operator is outside your authorized squadron")


@pytest.mark.asyncio
async def test_operators_are_listed_for_a_squadron(world):
    response = await call("GET", f"/squadrons/{SQN_A}/operators")

    assert response.status_code == 200
    assert sorted(response.json(), key=lambda operator: operator["service_no"]) == [OP_A, OP_A2]


@pytest.mark.asyncio
@pytest.mark.parametrize(("squadron", "exists"), [(SQN_A, True), (SQN_MISSING, False)])
async def test_squadron_exists(squadron, exists, world):
    sign_in(squadron_id=squadron)

    response = await call("GET", f"/squadrons/{squadron}/exists")

    assert (response.status_code, response.json()) == (200, {"id": squadron, "exists": exists})


# --- Winches ---


@pytest.mark.asyncio
async def test_winch_reads(world):
    one = await call("GET", "/winches/1")
    listed = await call("GET", f"/squadrons/{SQN_A}/winches")
    statuses = await call("GET", f"/squadrons/{SQN_A}/winch_status?day={DAY}")

    assert (one.status_code, one.json()) == (200, WINCH_1)
    assert (listed.status_code, listed.json()) == (200, [WINCH_1])
    assert (statuses.status_code, statuses.json()) == (200, [{**WINCH_1, "status": "default"}])


@pytest.mark.asyncio
async def test_combined_winch_reads(world):
    log = await seed_log(world, 1, type="cable_check", hours=100.5)
    launch = await seed_launch(world, 1)
    await seed_launch(world, 2, drum="right", launch_number=7, timestamp=MORNING - timedelta(days=1))

    brought_forward = await call("GET", f"/winch/1/bf_info?day={DAY}")
    day_data = await call("GET", f"/winch/1/day_data?day={DAY}")
    export = await call("GET", f"/winch/1/export_data?squadron_id={SQN_A}&day={DAY}")

    assert (brought_forward.status_code, brought_forward.json()) == (200, {"left": None, "right": 7, "hours": 100.5})
    assert (day_data.status_code, day_data.json()) == (
        200, {"logs": [log], "launches": [launch], "cable_check_verified": True},
    )
    assert export.status_code == 200
    body = export.json()
    body["operators"].sort(key=lambda operator: operator["service_no"])
    assert body == {
        "winch": WINCH_1, "logs": [log], "launches": [launch], "operators": [OP_A, OP_A2],
        "brought_forward": {"left": None, "right": 7},
    }


@pytest.mark.asyncio
async def test_export_checks_run_in_order(world):
    async def export(winch, squadron):
        return await call("GET", f"/winch/{winch}/export_data?squadron_id={squadron}&day={DAY}")

    assert_refused(await export(999, SQN_B), 404, WINCH_NOT_FOUND)
    assert_refused(await export(2, SQN_EMPTY), 403, WINCH_REFUSED)
    assert_refused(await export(1, SQN_MISSING), 403, SQUADRON_REFUSED)

    # Only a caller that bypasses the squadron check can get this far.
    sign_in(bypass_authorization=True)
    assert_refused(await export(1, SQN_MISSING), 404, "Squadron not found")
    assert_refused(await export(1, SQN_EMPTY), 404, "Operators not found")


# --- Development reset ---


@pytest.mark.asyncio
@pytest.mark.parametrize(("admins", "environment", "status", "detail"), [
    pytest.param("SOMEONE", "local", 403, "Administrator access is required", id="not-an-admin"),
    pytest.param("SOMEONE", "production", 403, "Administrator access is required", id="not-an-admin-in-production"),
    pytest.param("OP-A", "production", 404, "Development reset is unavailable", id="admin-in-production"),
])
async def test_reset_is_refused(admins, environment, status, detail, world, monkeypatch):
    monkeypatch.setenv("ADMIN_OPERATOR_SERVICE_NOS", admins)
    monkeypatch.setenv("ENVIRONMENT", environment)
    await seed_launch(world, 1, squadron_id="testvgs", winch_id=101)

    assert_refused(await call("POST", "/dev/reset-testvgs"), status, detail)
    assert await count(world, Launch) == 1


@pytest.mark.asyncio
async def test_admin_can_reset_locally(world, monkeypatch):
    monkeypatch.setenv("ADMIN_OPERATOR_SERVICE_NOS", "SOMEONE, OP-A")
    monkeypatch.setenv("ENVIRONMENT", "local")

    response = await call("POST", "/dev/reset-testvgs")

    assert (response.status_code, response.json()) == (200, {
        "squadron_id": "testvgs",
        "winches_reset": 2,
        "finish_day": (datetime.now() - timedelta(days=1)).date().isoformat(),
        "launches_created": 4,
    })


# --- Signing in ---

CLERK_PROFILE = {
    "first_name": "Jane", "last_name": "Smith",
    "public_metadata": {"operator_sn": "NEW-1", "squadron_id": SQN_A},
}


@pytest.fixture
def clerk(monkeypatch):
    """Sign in with a real bearer token header. Only token decoding and Clerk's reply are faked."""
    app.dependency_overrides.pop(get_current_principal, None)
    for name in ("CLERK_ISSUER", "CLERK_AUDIENCE", "CLERK_JWKS_URL", "CLERK_SECRET_KEY"):
        monkeypatch.setenv(name, "test")
    monkeypatch.setattr(auth, "_decode_token", lambda token, **config: {"sub": token})
    real_client = httpx.AsyncClient

    def reply_with(reply):
        def handler(request):
            if isinstance(reply, Exception):
                raise reply
            return reply

        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(httpx, "AsyncClient", lambda **options: real_client(transport=transport, **options))

    reply_with(httpx.Response(200, json=CLERK_PROFILE))
    return reply_with


async def get_me(subject: str = "new_user") -> httpx.Response:
    return await call("GET", "/operators/me", headers={"Authorization": f"Bearer {subject}"})


@pytest.mark.asyncio
async def test_first_sign_in_creates_the_operator(world, clerk):
    response = await get_me()

    assert (response.status_code, response.json()) == (200, {
        "service_no": "NEW-1", "name": "Jane Smith", "squadron_id": SQN_A, "qualification_level": "operator",
    })
    assert await world.scalar(text("SELECT auth_subject FROM operators WHERE service_no = 'NEW-1'")) == "new_user"


@pytest.mark.asyncio
async def test_later_sign_in_updates_name_and_squadron(world, clerk):
    clerk(httpx.Response(200, json={
        **CLERK_PROFILE, "public_metadata": {"service_no": "OP-A", "squadron_id": SQN_B},
    }))

    response = await get_me("user_OP-A")

    assert (response.status_code, response.json()) == (200, {**OP_A, "name": "Jane Smith", "squadron_id": SQN_B})


@pytest.mark.asyncio
@pytest.mark.parametrize(("reply", "status", "detail"), [
    pytest.param(httpx.ConnectError("down"), 503, "Clerk is unavailable", id="unreachable"),
    pytest.param(httpx.Response(404), 403, "Authenticated user was not found in Clerk", id="unknown-user"),
    pytest.param(httpx.Response(401), 503, "Clerk provisioning credentials were rejected", id="key-rejected"),
    pytest.param(httpx.Response(403), 503, "Clerk provisioning credentials were rejected", id="key-forbidden"),
    pytest.param(httpx.Response(500), 503, "Clerk rejected the provisioning request", id="clerk-error"),
    pytest.param(httpx.Response(200, text="<html>"), 503, "Clerk returned an invalid response", id="not-json"),
    pytest.param(
        httpx.Response(200, json={"first_name": "Jane"}), 403,
        "Clerk profile is missing first name, last name, operator, or squadron data", id="incomplete-profile",
    ),
])
async def test_sign_in_fails_when_clerk_does(reply, status, detail, world, clerk):
    clerk(reply)

    response = await get_me()

    assert_refused(response, status, detail)
    assert "Retry-After" not in response.headers
    assert await count(world, Operator) == 3


@pytest.mark.asyncio
async def test_sign_in_fails_without_a_clerk_key(world, clerk, monkeypatch):
    monkeypatch.delenv("CLERK_SECRET_KEY")

    assert_refused(await get_me(), 503, "Clerk provisioning is not configured")


@pytest.mark.asyncio
@pytest.mark.parametrize(("subject", "metadata", "detail"), [
    pytest.param("new_user", {"operator_sn": "NEW-1", "squadron_id": SQN_MISSING},
                 "Operator's squadron is not configured", id="squadron-missing"),
    pytest.param("new_user", {"operator_sn": "OP-A", "squadron_id": SQN_A},
                 "Operator service number is already linked to another identity", id="number-taken"),
    pytest.param("user_OP-A", {"operator_sn": "OP-A2", "squadron_id": SQN_A},
                 "Operator service number is already linked to another identity", id="changed-to-a-taken-number"),
    pytest.param("user_OP-A", {"operator_sn": "NEW-1", "squadron_id": SQN_A},
                 "Provider operator number does not match the linked identity", id="changed-to-a-free-number"),
])
async def test_sign_in_refuses_a_conflicting_profile(subject, metadata, detail, world, clerk):
    clerk(httpx.Response(200, json={**CLERK_PROFILE, "public_metadata": metadata}))

    assert_refused(await get_me(subject), 403, detail)
    assert await count(world, Operator) == 3


# --- Outages ---


def assert_outage(response: httpx.Response) -> None:
    assert_refused(response, 503, OUTAGE)
    assert response.headers["Retry-After"] == "5"


@pytest.mark.asyncio
async def test_lost_database_gives_a_retryable_error(world):
    # A missing table raises the same OperationalError as a lost connection.
    await open_today(world)
    await world.execute(text("DROP TABLE launches"))
    await world.commit()

    assert_outage(await call("GET", f"/launches?winch_id=1&day={DAY}"))
    assert_outage(await record_launch())


@pytest.mark.asyncio
async def test_health_reports_the_database(world):
    healthy = await call("GET", "/health")
    assert (healthy.status_code, healthy.json()) == (200, {"status": "ok"})

    class LostSession:
        async def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("gone"))

    app.dependency_overrides[get_db] = lambda: LostSession()
    assert_outage(await call("GET", "/health"))


# --- Time formats ---


@pytest.mark.asyncio
async def test_new_records_carry_a_time_zone_and_reread_ones_do_not(world):
    await open_today(world)
    today = datetime.now(timezone.utc).date()

    launch = (await record_launch()).json()
    log = (await call("POST", "/winch/1/day_log", json={
        "squadron_id": SQN_A, "type": "sign_on", "operator_sn": "OP-A",
    })).json()
    [correction] = (await call("POST", "/launches/corrections", json={"winch_id": 1, "right": 5})).json()
    world.expunge_all()  # forget the saved rows, so the list is read from the database
    [reread] = (await call("GET", f"/launches?winch_id=1&day={today}")).json()

    assert launch["timestamp"].endswith("Z")
    assert log["timestamp"].endswith("Z")
    assert reread["timestamp"] + "Z" == launch["timestamp"]
    midnight = datetime.combine(today, time.min)
    assert correction["timestamp"] == (midnight - timedelta(seconds=1)).isoformat()
