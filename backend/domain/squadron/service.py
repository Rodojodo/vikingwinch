from core.principal import Principal
from database.transaction import TransactionRunner
from domain.auth.service import AuthorizationService
from domain.repositories import Repos


class SquadronService:
    def __init__(self, tx: TransactionRunner[Repos]):
        self._tx = tx
        self._authz = AuthorizationService()

    async def exists(self, principal: Principal, squadron_id: str) -> bool:
        self._authz.require_squadron(principal, squadron_id)
        return await self._tx.run(lambda repos: repos.squadrons.exists(squadron_id))
