import os
from datetime import datetime, timedelta

from core.errors import NotFound
from core.principal import Principal
from database.transaction import TransactionRunner
from domain.auth.service import AuthorizationService
from domain.day_log.entities import NewDayLog
from domain.launch.entities import NewLaunch
from domain.repositories import Repos

SQUADRON_ID = "testvgs"
WINCH_HOURS = {101: 315.6, 102: 285.1}
LAUNCH_NUMBERS = {"left": 3156, "right": 3142}


class ResetService:
    """Puts the test squadron back to a known state, as if yesterday was its last finished day."""

    def __init__(self, tx: TransactionRunner[Repos]):
        self._tx = tx
        self._authz = AuthorizationService()

    async def reset(self, principal: Principal) -> dict[str, object]:
        self._authz.require_admin(principal)
        if os.getenv("ENVIRONMENT", "").lower() not in {"local", "preview"}:
            raise NotFound("Development reset is unavailable")
        reset_day = datetime.now() - timedelta(days=1)
        await self._tx.run(lambda repos: self._reset(repos, principal.operator_sn, reset_day))
        return {
            "squadron_id": SQUADRON_ID,
            "winches_reset": len(WINCH_HOURS),
            "finish_day": reset_day.date().isoformat(),
            "launches_created": len(WINCH_HOURS) * len(LAUNCH_NUMBERS),
        }

    async def _reset(self, repos: Repos, operator_sn: str, reset_day: datetime) -> None:
        await repos.day_logs.delete_for_winches(SQUADRON_ID, tuple(WINCH_HOURS))
        await repos.launches.delete_for_winches(SQUADRON_ID, tuple(WINCH_HOURS))
        for winch_id, hours in WINCH_HOURS.items():
            await repos.day_logs.add(NewDayLog(
                squadron_id=SQUADRON_ID,
                winch_id=winch_id,
                type="finish_day",
                timestamp=reset_day,
                operator_sn=operator_sn,
                trainee=None,
                hours=hours,
            ))
            for drum, launch_number in LAUNCH_NUMBERS.items():
                await repos.launches.add(NewLaunch(
                    launch_number=launch_number,
                    squadron_id=SQUADRON_ID,
                    winch_id=winch_id,
                    drum=drum,
                    timestamp=reset_day,
                    operator_sn=operator_sn,
                    remarks="development reset brought forward",
                ))
