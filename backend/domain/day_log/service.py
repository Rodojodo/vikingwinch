from datetime import date, datetime, timezone

from core.errors import Forbidden, NotFound
from core.principal import Principal
from database.transaction import TransactionRunner
from domain.auth.service import AuthorizationService
from domain.day_log.entities import DayLog, NewDayLog
from domain.day_log.schema import DayLogCreate
from domain.repositories import Repos


class DayLogService:
    def __init__(self, tx: TransactionRunner[Repos]):
        self._tx = tx
        self._authz = AuthorizationService()

    async def create(self, principal: Principal, winch_id: int, payload: DayLogCreate) -> DayLog:
        return await self._tx.run(lambda repos: self._create(repos, principal, winch_id, payload))

    async def list_for_day(self, principal: Principal, winch_id: int, day: date) -> list[DayLog]:
        return await self._tx.run(lambda repos: self._list_for_day(repos, principal, winch_id, day))

    async def latest_hours(self, principal: Principal, winch_id: int) -> float:
        return await self._tx.run(lambda repos: self._latest_hours(repos, principal, winch_id))

    async def _create(self, repos: Repos, principal: Principal, winch_id: int, payload: DayLogCreate) -> DayLog:
        winch = await self._authz.winch(repos, principal, winch_id)
        operator = await self._authz.operator(repos, principal, payload.operator_sn)
        if payload.squadron_id != winch.squadron_id or operator.squadron_id != winch.squadron_id:
            raise Forbidden("Day-log squadron and operator must match the authorized winch")
        return await repos.day_logs.add(
            NewDayLog(**payload.model_dump(), winch_id=winch_id, timestamp=datetime.now(timezone.utc))
        )

    async def _list_for_day(self, repos: Repos, principal: Principal, winch_id: int, day: date) -> list[DayLog]:
        await self._authz.winch(repos, principal, winch_id)
        return await repos.day_logs.list_for_day(winch_id, day)

    async def _latest_hours(self, repos: Repos, principal: Principal, winch_id: int) -> float:
        await self._authz.winch(repos, principal, winch_id)
        hours = await repos.day_logs.latest_hours(winch_id)
        if hours is None:
            raise NotFound("No day-log entries for this winch")
        return hours
