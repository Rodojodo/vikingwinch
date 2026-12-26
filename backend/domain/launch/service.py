from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

from core.errors import Forbidden, NotFound, RuleViolation
from core.principal import Principal
from database.transaction import TransactionRunner
from domain.auth.service import AuthorizationService
from domain.launch.entities import Launch, NewLaunch
from domain.launch.schema import LaunchCorrectionCreate, LaunchCreate, RemarkCreate, RepairCreate
from domain.repositories import Repos


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class LaunchService:
    """Recording a launch or correction locks the winch first, so nothing else can be recorded or
    finished meanwhile. The clock is read after the lock, which keeps times in the same order as numbers.
    """

    def __init__(self, tx: TransactionRunner[Repos], now: Callable[[], datetime] = _utc_now):
        self._tx = tx
        self._now = now
        self._authz = AuthorizationService()

    async def create_launch(self, principal: Principal, payload: LaunchCreate) -> Launch:
        return await self._tx.run(lambda repos: self._create_launch(repos, principal, payload))

    async def create_corrections(self, principal: Principal, payload: LaunchCorrectionCreate) -> list[Launch]:
        """Replace the brought-forward number of each drum given."""
        return await self._tx.run(lambda repos: self._create_corrections(repos, principal, payload))

    async def delete(self, principal: Principal, launch_id: int) -> None:
        await self._tx.run(lambda repos: self._delete(repos, principal, launch_id))

    async def add_remark(self, principal: Principal, payload: RemarkCreate) -> Launch:
        return await self._tx.run(lambda repos: self._add_text(repos, principal, payload.launch_id, payload.remark))

    async def add_repair(self, principal: Principal, payload: RepairCreate) -> Launch:
        text = f"Repair: {payload.repair} S_id: {payload.supervisor_id}"
        return await self._tx.run(lambda repos: self._add_text(repos, principal, payload.launch_id, text))

    async def list_for_day(self, principal: Principal, winch_id: int, day: date) -> list[Launch]:
        return await self._tx.run(lambda repos: self._list_for_day(repos, principal, winch_id, day))

    async def _create_launch(self, repos: Repos, principal: Principal, payload: LaunchCreate) -> Launch:
        winch = await self._authz.lock_winch(repos, principal, payload.winch_id)
        now = self._now()
        today = now.date()
        operator = await self._authz.launch_operator(repos, principal, payload.operator_sn, winch.id, today)
        if payload.squadron_id != winch.squadron_id or operator.squadron_id != winch.squadron_id:
            raise Forbidden("Launch squadron and operator must match the authorized winch")
        await self._require_day_not_finished(repos, winch.id, today)
        if not await repos.day_logs.has_cable_check(winch.id, today):
            raise RuleViolation("A cable check must be signed before launches can be recorded.")

        number = None if payload.is_burn else (await repos.launches.last_number(winch.id, payload.drum) or 0) + 1
        return await repos.launches.add(NewLaunch(
            launch_number=number,
            squadron_id=payload.squadron_id,
            winch_id=winch.id,
            drum=payload.drum,
            timestamp=now,
            operator_sn=payload.operator_sn,
            remarks=None,
        ))

    async def _create_corrections(
        self, repos: Repos, principal: Principal, payload: LaunchCorrectionCreate
    ) -> list[Launch]:
        winch = await self._authz.lock_winch(repos, principal, payload.winch_id)
        today = self._now().date()
        await self._require_day_not_finished(repos, winch.id, today)
        inspection = await repos.day_logs.latest_inspection(winch.id, today)
        if inspection is None:
            raise RuleViolation(
                "A signed Daily Inspection (DI) for this winch on today's date is required before recording corrections"
            )
        squadron_id = (payload.squadron_id or "").strip() or inspection.squadron_id
        operator_sn = (payload.operator_sn or "").strip() or inspection.operator_sn
        if not squadron_id or not operator_sn:
            raise RuleViolation("Missing squadron_id or operator_sn for launch correction")
        operator = await self._authz.launch_operator(repos, principal, operator_sn, winch.id, today)
        if squadron_id != winch.squadron_id or operator.squadron_id != winch.squadron_id:
            raise Forbidden("Correction squadron and operator must match the authorized winch")

        # Dated just before today, so it counts as brought forward and not as one of today's launches.
        last_night = datetime.combine(today, time.min) - timedelta(seconds=1)
        return [
            await repos.launches.add(NewLaunch(
                launch_number=number,
                squadron_id=squadron_id,
                winch_id=winch.id,
                drum=drum,
                timestamp=last_night,
                operator_sn=operator_sn,
                remarks="corrected brought forward",
            ))
            for drum, number in (("left", payload.left), ("right", payload.right))
            if number is not None
        ]

    async def _require_day_not_finished(self, repos: Repos, winch_id: int, day: date) -> None:
        if await repos.day_logs.has_finish_day(winch_id, day):
            raise RuleViolation("The day has already been finished; no further launches can be recorded.")

    async def _delete(self, repos: Repos, principal: Principal, launch_id: int) -> None:
        launch = await repos.launches.get(launch_id)
        if launch is None:
            raise NotFound("Launch not found")
        await self._authz.winch(repos, principal, launch.winch_id)
        await repos.launches.delete(launch_id)

    async def _add_text(self, repos: Repos, principal: Principal, launch_id: int, text: str) -> Launch:
        launch = await repos.launches.get(launch_id)
        if launch is None:
            raise NotFound("No previous launch")
        await self._authz.winch(repos, principal, launch.winch_id)
        remarks = text if launch.remarks is None else f"{launch.remarks}, {text}"
        await repos.launches.set_remarks(launch_id, remarks)
        return replace(launch, remarks=remarks)

    async def _list_for_day(self, repos: Repos, principal: Principal, winch_id: int, day: date) -> list[Launch]:
        await self._authz.winch(repos, principal, winch_id)
        return await repos.launches.list_for_day(winch_id, day)
