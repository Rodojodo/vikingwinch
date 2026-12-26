from collections.abc import Awaitable, Callable
from dataclasses import replace

from core.errors import Forbidden, NotFound
from core.principal import Principal
from database.transaction import TransactionRunner
from domain.auth.service import AuthorizationService
from domain.operator.entities import NewOperator, Operator
from domain.operator.identity import ClerkOperator
from domain.repositories import Repos


class OperatorService:
    def __init__(
        self,
        tx: TransactionRunner[Repos],
        fetch_clerk_operator: Callable[[str], Awaitable[ClerkOperator]],
    ):
        self._tx = tx
        self._fetch_clerk_operator = fetch_clerk_operator
        self._authz = AuthorizationService()

    async def resolve(self, subject: str) -> Operator:
        """The operator for a Clerk user, added on first sign-in and kept up to date after that."""
        profile = await self._fetch_clerk_operator(subject)
        return await self._tx.run(lambda repos: self._link(repos, subject, profile))

    async def _link(self, repos: Repos, subject: str, profile: ClerkOperator) -> Operator:
        if not await repos.squadrons.exists(profile.squadron_id):
            raise Forbidden("Operator's squadron is not configured")

        linked = await repos.operators.get_by_auth_subject(subject)
        holder = await repos.operators.get(profile.service_no)
        if holder is not None and (linked is None or holder.service_no != linked.service_no):
            raise Forbidden("Operator service number is already linked to another identity")

        if linked is None:
            return await repos.operators.add(NewOperator(
                service_no=profile.service_no,
                auth_subject=subject,
                name=profile.name,
                squadron_id=profile.squadron_id,
                qualification_level="operator",
            ))
        if linked.service_no != profile.service_no:
            raise Forbidden("Provider operator number does not match the linked identity")

        updated = replace(linked, name=profile.name, squadron_id=profile.squadron_id)
        # Every request signs in, so writing each time would make them queue for this row.
        if updated != linked:
            await repos.operators.update_identity(
                linked.service_no, name=profile.name, squadron_id=profile.squadron_id,
            )
        return updated

    async def get_me(self, principal: Principal) -> Operator:
        if not principal.operator_sn:
            raise Forbidden("Authenticated user is not mapped to an operator")
        return await self.get(principal, principal.operator_sn)

    async def get(self, principal: Principal, service_no: str) -> Operator:
        return await self._tx.run(lambda repos: self._authz.operator(repos, principal, service_no))

    async def list_for_squadron(self, principal: Principal, squadron_id: str) -> list[Operator]:
        self._authz.require_squadron(principal, squadron_id)
        return await self._tx.run(lambda repos: self._list_for_squadron(repos, squadron_id))

    async def _list_for_squadron(self, repos: Repos, squadron_id: str) -> list[Operator]:
        if not await repos.squadrons.exists(squadron_id):
            raise NotFound("Squadron not found")
        operators = await repos.operators.list_for_squadron(squadron_id)
        if not operators:
            raise NotFound("Operators not found")
        return operators
