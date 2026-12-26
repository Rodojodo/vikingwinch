"""Who may use a winch, act as an operator, record launches and reset. No database needed."""
from datetime import date

import pytest

from core.errors import Forbidden, NotFound
from core.principal import Principal
from domain.auth.service import AuthorizationService
from domain.day_log.entities import DayLog
from domain.operator.entities import Operator
from domain.winch.entities import Winch

SQN_A, SQN_B = "A VGS", "B VGS"
DAY = date(2026, 6, 6)
WINCH = Winch(id=1, registration="W1", squadron_id=SQN_A)

WINCH_REFUSED = "Operator is not authorized for this winch"
NOT_THE_CALLER = "Operator does not match the authenticated user"
OUTSIDE_SQUADRON = "Operator is outside your authorized squadron"

authz = AuthorizationService()


def caller(operator_sn: str | None = "OP-A", squadron_id: str = SQN_A, **extra) -> Principal:
    return Principal(subject="user", squadron_id=squadron_id, operator_sn=operator_sn, **extra)


def operator(service_no: str = "OP-A", squadron_id: str = SQN_A) -> Operator:
    return Operator(service_no=service_no, name=service_no, squadron_id=squadron_id, qualification_level="operator")


def sign_on(operator_sn: str = "OP-A", trainee: str | None = None) -> DayLog:
    return DayLog(id=1, squadron_id=SQN_A, winch_id=1, type="sign_on", timestamp=None,
                  operator_sn=operator_sn, trainee=trainee, hours=None)


def saved_operators(repos, *operators: Operator) -> None:
    repos.operators.get.side_effect = lambda sn: {o.service_no: o for o in operators}.get(sn)


async def assert_refused(call, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as refused:
        await call
    assert str(refused.value) == message


# --- Winches ---


@pytest.fixture(params=["winch", "lock_winch"])
def use_winch(request, repos):
    """Both methods make the same checks. Only the way they read the winch differs."""
    read, other = repos.winches.get, repos.winches.lock
    if request.param == "lock_winch":
        read, other = other, read
    read.side_effect = lambda winch_id: {WINCH.id: WINCH}.get(winch_id)
    yield lambda principal, winch_id=1: getattr(authz, request.param)(repos, principal, winch_id)
    other.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_operator_may_use_a_winch_in_their_squadron(repos, use_winch):
    saved_operators(repos, operator())

    assert await use_winch(caller()) == WINCH


@pytest.mark.asyncio
@pytest.mark.parametrize(("principal", "saved"), [
    pytest.param(caller("GHOST"), operator(), id="caller-has-no-operator"),
    pytest.param(caller(None), operator(), id="caller-has-no-number"),
    pytest.param(caller(), operator(squadron_id=SQN_B), id="operator-in-other-squadron"),
    pytest.param(caller(squadron_id=SQN_B), operator(), id="signed-in-to-other-squadron"),
])
async def test_a_winch_is_refused(principal, saved, repos, use_winch):
    saved_operators(repos, saved)

    await assert_refused(use_winch(principal), Forbidden, WINCH_REFUSED)


@pytest.mark.asyncio
@pytest.mark.parametrize("principal", [caller("GHOST"), caller(bypass_authorization=True)], ids=["refused", "bypass"])
async def test_a_missing_winch_is_reported_before_any_other_check(principal, repos, use_winch):
    await assert_refused(use_winch(principal, 99), NotFound, "Winch not found")

    repos.operators.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_bypass_skips_the_winch_checks(repos, use_winch):
    assert await use_winch(caller("GHOST", SQN_B, bypass_authorization=True)) == WINCH


# --- Operators ---


@pytest.mark.asyncio
async def test_a_caller_may_act_as_themselves(repos):
    saved_operators(repos, operator())

    assert await authz.operator(repos, caller(), "OP-A") == operator()


@pytest.mark.asyncio
@pytest.mark.parametrize(("operator_sn", "error", "message"), [
    pytest.param("GHOST", NotFound, "Operator not found", id="missing-before-not-the-caller"),
    pytest.param("OP-A2", Forbidden, NOT_THE_CALLER, id="same-squadron"),
    pytest.param("OP-B", Forbidden, NOT_THE_CALLER, id="not-the-caller-before-outside-squadron"),
])
async def test_a_caller_may_not_act_as_someone_else(operator_sn, error, message, repos):
    saved_operators(repos, operator(), operator("OP-A2"), operator("OP-B", SQN_B))

    await assert_refused(authz.operator(repos, caller(), operator_sn), error, message)


@pytest.mark.asyncio
async def test_a_caller_whose_operator_changed_squadron_is_refused(repos):
    saved_operators(repos, operator(squadron_id=SQN_B))

    await assert_refused(authz.operator(repos, caller(), "OP-A"), Forbidden, OUTSIDE_SQUADRON)


@pytest.mark.asyncio
async def test_bypass_may_act_as_any_operator_that_exists(repos):
    saved_operators(repos, operator("OP-B", SQN_B))
    bypass = caller(bypass_authorization=True)

    assert await authz.operator(repos, bypass, "OP-B") == operator("OP-B", SQN_B)
    await assert_refused(authz.operator(repos, bypass, "GHOST"), NotFound, "Operator not found")


# --- Launch operators ---


@pytest.mark.asyncio
@pytest.mark.parametrize(("latest", "operator_sn"), [
    pytest.param(None, "OP-A", id="nobody-signed-on"),
    pytest.param(sign_on("OP-A"), "OP-A", id="caller-signed-on"),
    pytest.param(sign_on("OP-A", trainee="TRN"), "OP-A", id="own-number-with-a-trainee"),
    pytest.param(sign_on("OP-A", trainee="TRN"), "TRN", id="their-trainee"),
])
async def test_launches_may_be_recorded_under(latest, operator_sn, repos):
    saved_operators(repos, operator(), operator("TRN"))
    repos.day_logs.current_sign_on.return_value = latest

    assert await authz.launch_operator(repos, caller(), operator_sn, 1, DAY) == operator(operator_sn)
    repos.day_logs.current_sign_on.assert_awaited_once_with(1, DAY)


@pytest.mark.asyncio
@pytest.mark.parametrize(("latest", "operator_sn", "error", "message"), [
    pytest.param(sign_on("OP-A2", trainee="OP-A"), "OP-A", Forbidden,
                 "Another operator has signed on to this winch", id="replaced"),
    pytest.param(sign_on("OP-A2"), "GHOST", Forbidden,
                 "Another operator has signed on to this winch", id="replaced-before-operator-missing"),
    pytest.param(None, "GHOST", NotFound, "Operator not found", id="missing-before-not-the-caller"),
    pytest.param(None, "TRN", Forbidden, NOT_THE_CALLER, id="trainee-before-sign-on"),
    pytest.param(sign_on("OP-A"), "TRN", Forbidden, NOT_THE_CALLER, id="signed-on-without-a-trainee"),
    pytest.param(sign_on("OP-A", trainee="TRN"), "TRN-B", Forbidden, NOT_THE_CALLER, id="not-their-trainee"),
    pytest.param(sign_on("OP-A", trainee="TRN-B"), "TRN-B", Forbidden, OUTSIDE_SQUADRON, id="trainee-elsewhere"),
])
async def test_launches_may_not_be_recorded_under(latest, operator_sn, error, message, repos):
    saved_operators(repos, operator(), operator("TRN"), operator("TRN-B", SQN_B))
    repos.day_logs.current_sign_on.return_value = latest

    await assert_refused(authz.launch_operator(repos, caller(), operator_sn, 1, DAY), error, message)


@pytest.mark.asyncio
async def test_recording_under_your_own_number_still_checks_your_squadron(repos):
    saved_operators(repos, operator(squadron_id=SQN_B))

    await assert_refused(authz.launch_operator(repos, caller(), "OP-A", 1, DAY), Forbidden, OUTSIDE_SQUADRON)


@pytest.mark.asyncio
async def test_bypass_ignores_who_signed_on(repos):
    saved_operators(repos, operator("OP-B", SQN_B))
    repos.day_logs.current_sign_on.return_value = sign_on("OP-A2")

    assert await authz.launch_operator(repos, caller(bypass_authorization=True), "OP-B", 1, DAY)


# --- Squadrons and administrators ---


def test_a_caller_may_use_only_their_own_squadron():
    authz.require_squadron(caller(), SQN_A)
    authz.require_squadron(caller(bypass_authorization=True), SQN_B)

    for principal in (caller(squadron_id=SQN_B), caller(squadron_id="")):
        with pytest.raises(Forbidden, match="^Squadron is not authorized$"):
            authz.require_squadron(principal, SQN_A)


def test_only_listed_operators_are_administrators(monkeypatch):
    monkeypatch.setenv("ADMIN_OPERATOR_SERVICE_NOS", "ADMIN-1, OP-A,")
    authz.require_admin(caller("ADMIN-1"))
    authz.require_admin(caller("OP-A"))

    # Bypassing the other checks does not make anyone an administrator.
    for principal in (caller("OP-1", bypass_authorization=True), caller(""), caller(None)):
        with pytest.raises(Forbidden, match="^Administrator access is required$"):
            authz.require_admin(principal)

    monkeypatch.delenv("ADMIN_OPERATOR_SERVICE_NOS")
    with pytest.raises(Forbidden, match="^Administrator access is required$"):
        authz.require_admin(caller("OP-A"))
