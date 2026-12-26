from datetime import date, datetime, time, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database.base import on_day
from domain.day_log.entities import DayLog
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

    async def has_cable_check(self, winch_id: int, day: date) -> bool:
        found = await self._session.scalar(
            select(Day_Log.id)
            .where(Day_Log.winch_id == winch_id, Day_Log.type == "cable_check", on_day(Day_Log.timestamp, day))
            .limit(1)
        )
        return found is not None


async def get_day_log_from_date(db: AsyncSession, winch_id: int, day: date):
    return await DayLogRepository(db).list_for_day(winch_id, day)


async def get_winch_hours(db: AsyncSession, winch_id: int):
    return await DayLogRepository(db).latest_hours(winch_id)


async def add_day_log(db: AsyncSession, winch_id: int, payload):
    from datetime import timezone
    new_log = Day_Log(
        squadron_id=payload.squadron_id,
        winch_id=winch_id,
        type=payload.type,
        timestamp=datetime.now(timezone.utc),
        operator_sn=payload.operator_sn,
        trainee=payload.trainee,
        hours=payload.hours
    )
    db.add(new_log)
    await db.flush()
    return new_log


async def has_di_for_day(db: AsyncSession, winch_id: int, day: date) -> bool:
    start_of_day = datetime.combine(day, time.min)
    start_of_next_day = start_of_day + timedelta(days=1)

    stmt = (
        select(Day_Log.id)
        .where(
            Day_Log.winch_id == winch_id,
            Day_Log.type == "di",
            Day_Log.timestamp >= start_of_day,
            Day_Log.timestamp < start_of_next_day,
        )
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalars().first() is not None


async def has_cable_check_for_day(db: AsyncSession, winch_id: int, day: date) -> bool:
    return await DayLogRepository(db).has_cable_check(winch_id, day)


async def has_finish_day_for_day(db: AsyncSession, winch_id: int, day: date) -> bool:
    start_of_day = datetime.combine(day, time.min)
    start_of_next_day = start_of_day + timedelta(days=1)

    stmt = (
        select(Day_Log.id)
        .where(
            Day_Log.winch_id == winch_id,
            Day_Log.type == "finish_day",
            Day_Log.timestamp >= start_of_day,
            Day_Log.timestamp < start_of_next_day,
        )
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalars().first() is not None


async def get_di_for_day(db: AsyncSession, winch_id: int, day: date) -> Day_Log | None:
    start_of_day = datetime.combine(day, time.min)
    start_of_next_day = start_of_day + timedelta(days=1)

    stmt = (
        select(Day_Log)
        .where(
            Day_Log.winch_id == winch_id,
            Day_Log.type == "di",
            Day_Log.timestamp >= start_of_day,
            Day_Log.timestamp < start_of_next_day,
        )
        .order_by(Day_Log.timestamp.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalars().first()
