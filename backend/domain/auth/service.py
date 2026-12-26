import os
from datetime import date

from core.errors import Forbidden, NotFound
from core.principal import Principal
from domain.operator.entities import Operator
from domain.repositories import Repos
from domain.winch.entities import Winch


class AuthorizationService:
    """Checks what a signed-in user may do. Other services call it inside their transactions."""

    async def winch(self, repos: Repos, principal: Principal, winch_id: int) -> Winch:
        return await self._check_winch(repos, principal, await repos.winches.get(winch_id))

    async def lock_winch(self, repos: Repos, principal: Principal, winch_id: int) -> Winch:
        """Like winch, but first waits for any other transaction holding this winch to finish."""
        return await self._check_winch(repos, principal, await repos.winches.lock(winch_id))

    async def _check_winch(self, repos: Repos, principal: Principal, winch: Winch | None) -> Winch:
        if winch is None:
            raise NotFound("Winch not found")
        if principal.bypass_authorization:
            return winch
        operator = await repos.operators.get(principal.operator_sn) if principal.operator_sn else None
        if operator is None or not (operator.squadron_id == winch.squadron_id == principal.squadron_id):
            raise Forbidden("Operator is not authorized for this winch")
        return winch

    async def operator(self, repos: Repos, principal: Principal, operator_sn: str) -> Operator:
        operator = await repos.operators.get(operator_sn)
        if operator is None:
            raise NotFound("Operator not found")
        if principal.bypass_authorization:
            return operator
        if operator.service_no != principal.operator_sn:
            raise Forbidden("Operator does not match the authenticated user")
        return self._check_squadron(principal, operator)

    async def launch_operator(
        self, repos: Repos, principal: Principal, operator_sn: str, winch_id: int, day: date
    ) -> Operator:
        """Check the operator a launch is recorded under.

        The latest sign-on to the winch on `day` decides: only the operator who
        made it may record launches, under their own number or that sign-on's
        trainee. Anyone it replaced, operator or trainee, is refused. Before
        anyone signs on (drum corrections are entered at the inspection), the
        signed-in operator may record under their own number only.
        """
        if principal.bypass_authorization:
            return await self.operator(repos, principal, operator_sn)
        sign_on = await repos.day_logs.current_sign_on(winch_id, day)
        if sign_on is not None and sign_on.operator_sn != principal.operator_sn:
            raise Forbidden("Another operator has signed on to this winch")
        if operator_sn == principal.operator_sn:
            return await self.operator(repos, principal, operator_sn)
        operator = await repos.operators.get(operator_sn)
        if operator is None:
            raise NotFound("Operator not found")
        if sign_on is None or operator_sn != sign_on.trainee:
            raise Forbidden("Operator does not match the authenticated user")
        return self._check_squadron(principal, operator)

    def _check_squadron(self, principal: Principal, operator: Operator) -> Operator:
        if operator.squadron_id != principal.squadron_id:
            raise Forbidden("Operator is outside your authorized squadron")
        return operator

    def require_squadron(self, principal: Principal, squadron_id: str) -> None:
        if not principal.bypass_authorization and squadron_id != principal.squadron_id:
            raise Forbidden("Squadron is not authorized")

    def require_admin(self, principal: Principal) -> None:
        listed = os.getenv("ADMIN_OPERATOR_SERVICE_NOS", "").split(",")
        admins = {service_no.strip() for service_no in listed if service_no.strip()}
        if principal.operator_sn not in admins:
            raise Forbidden("Administrator access is required")
