from dataclasses import asdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.base import on_day
from domain.day_log.entities import DayLog, NewDayLog
from domain.day_log.model import Day_Log


class DayLogRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def current_sign_on(self, winch_id: int, day: date) -> DayLog | None:
        """The latest sign-on to the winch on `day`, by any operator.

        Each sign-on takes the winch over: it replaces the previous operator and
        trainee, whoever signed on before.
        """
        row = await self._session.scalar(
            select(Day_Log)
            .where(Day_Log.winch_id == winch_id, Day_Log.type == "sign_on", on_day(Day_Log.timestamp, day))
            .order_by(Day_Log.timestamp.desc(), Day_Log.id.desc())
            .limit(1)
        )
        return row and row.to_entity(DayLog)

    async def list_for_day(self, winch_id: int, day: date) -> list[DayLog]:
        rows = await self._session.scalars(
            select(Day_Log).where(Day_Log.winch_id == winch_id, on_day(Day_Log.timestamp, day))
        )
        return [row.to_entity(DayLog) for row in rows]

    async def list_for_squadron_day(self, squadron_id: str, day: date) -> list[DayLog]:
        rows = await self._session.scalars(
            select(Day_Log).where(Day_Log.squadron_id == squadron_id, on_day(Day_Log.timestamp, day))
        )
        return [row.to_entity(DayLog) for row in rows]

    async def latest_hours(self, winch_id: int) -> float | None:
        return await self._session.scalar(
            select(Day_Log.hours)
            .where(Day_Log.winch_id == winch_id, Day_Log.hours.isnot(None))
            .order_by(Day_Log.timestamp.desc())
            .limit(1)
        )

    async def latest_inspection(self, winch_id: int, day: date) -> DayLog | None:
        row = await self._session.scalar(
            select(Day_Log)
            .where(Day_Log.winch_id == winch_id, Day_Log.type == "di", on_day(Day_Log.timestamp, day))
            .order_by(Day_Log.timestamp.desc())
            .limit(1)
        )
        return row and row.to_entity(DayLog)

    async def has_cable_check(self, winch_id: int, day: date) -> bool:
        return await self._has(winch_id, "cable_check", day)

    async def has_finish_day(self, winch_id: int, day: date) -> bool:
        return await self._has(winch_id, "finish_day", day)

    async def _has(self, winch_id: int, log_type: str, day: date) -> bool:
        found = await self._session.scalar(
            select(Day_Log.id)
            .where(Day_Log.winch_id == winch_id, Day_Log.type == log_type, on_day(Day_Log.timestamp, day))
            .limit(1)
        )
        return found is not None

    async def add(self, log: NewDayLog) -> DayLog:
        """Returns the values as given. Reading the row back would lose the time zone."""
        row = Day_Log(**asdict(log))
        self._session.add(row)
        await self._session.flush()
        return DayLog(id=row.id, **asdict(log))


async def has_cable_check_for_day(db: AsyncSession, winch_id: int, day: date) -> bool:
    return await DayLogRepository(db).has_cable_check(winch_id, day)


async def has_finish_day_for_day(db: AsyncSession, winch_id: int, day: date) -> bool:
    return await DayLogRepository(db).has_finish_day(winch_id, day)


async def get_di_for_day(db: AsyncSession, winch_id: int, day: date) -> DayLog | None:
    return await DayLogRepository(db).latest_inspection(winch_id, day)
