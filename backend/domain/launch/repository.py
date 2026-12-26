from datetime import datetime, timezone, date, time, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database.base import on_day
from domain.launch import entities
from domain.launch.model import Launch
from domain.winch.model import Winch


class LaunchRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def list_for_day(self, winch_id: int, day: date) -> list[entities.Launch]:
        rows = await self._session.scalars(
            select(Launch)
            .where(Launch.winch_id == winch_id, on_day(Launch.timestamp, day))
            .order_by(Launch.launch_id)
        )
        return [row.to_entity(entities.Launch) for row in rows]

    async def last_number_before(self, winch_id: int, drum: entities.Drum, day: date) -> int | None:
        """The drum's launch number brought forward into `day`. Burns have no number, so they are skipped."""
        return await self._session.scalar(
            select(Launch.launch_number)
            .where(
                Launch.winch_id == winch_id,
                Launch.drum == drum,
                Launch.launch_number.isnot(None),
                Launch.timestamp < datetime.combine(day, time.min),
            )
            .order_by(Launch.timestamp.desc(), Launch.launch_id.desc())
            .limit(1)
        )


async def add_launch(
    db_session: AsyncSession,
    squadron_id: str,
    winch_id: int,
    operator_sn: str,
    drum: Literal['left', 'right'],
    is_burn: bool = False,
):
    if not is_burn:
        await db_session.execute(select(Winch.id).where(Winch.id == winch_id).with_for_update())
        stmt = (
            select(Launch.launch_number)
            .where(Launch.winch_id == winch_id, Launch.drum == drum, Launch.launch_number.isnot(None))
            .order_by(Launch.launch_id.desc())
            .limit(1)
            .with_for_update()
        )
        result = await db_session.execute(stmt)
        last_num = result.scalars().first()
        launch_num = 1 if last_num is None else last_num + 1

        new_launch = Launch(
            squadron_id=squadron_id,
            winch_id=winch_id,
            drum=drum,
            launch_number=launch_num,
            timestamp=datetime.now(timezone.utc),
            operator_sn=operator_sn,
            remarks=None,
        )
        db_session.add(new_launch)
        await db_session.flush()
    else:
        new_launch = Launch(
            squadron_id=squadron_id,
            winch_id=winch_id,
            drum=drum,
            launch_number=None,
            timestamp=datetime.now(timezone.utc),
            operator_sn=operator_sn,
            remarks=None,
        )
        db_session.add(new_launch)
        await db_session.flush()

    return new_launch


async def add_launch_correction(
    db_session: AsyncSession,
    squadron_id: str,
    winch_id: int,
    operator_sn: str,
    drum: Literal['left', 'right'],
    launch_num: int,
    remarks: str = "corrected brought forward",
    timestamp: datetime | None = None,
) -> Launch:
    if timestamp is None:
        today = datetime.now(timezone.utc).date()
        timestamp = datetime.combine(today, time.min) - timedelta(seconds=1)

    new_launch = Launch(
        squadron_id=squadron_id,
        winch_id=winch_id,
        drum=drum,
        launch_number=launch_num,
        timestamp=timestamp,
        operator_sn=operator_sn,
        remarks=remarks,
    )
    db_session.add(new_launch)
    await db_session.flush()
    return new_launch


async def delete_launch(db_session: AsyncSession, launch_id: int):
    stmt = select(Launch).where(Launch.launch_id == launch_id)
    result = await db_session.execute(stmt)
    launch = result.scalars().first()
    if launch is not None:
        await db_session.delete(launch)
        await db_session.flush()
    return launch


async def add_remark_to_launch(db_session: AsyncSession, launch_id: int, remark: str):
    stmt = select(Launch).where(Launch.launch_id == launch_id)
    result = await db_session.execute(stmt)
    launch = result.scalars().first()

    if launch is None:
        raise ValueError("No previous launch")

    if launch.remarks is None:
        launch.remarks = remark
    else:
        launch.remarks = launch.remarks + ", " + remark

    await db_session.flush()
    return launch


async def add_repair_to_launch(db_session: AsyncSession, launch_id: int, repair: str, supervisor_id: str):
    stmt = select(Launch).where(Launch.launch_id == launch_id)
    result = await db_session.execute(stmt)
    launch = result.scalars().first()

    if launch is None:
        raise ValueError("No previous launch")

    if launch.remarks is None:
        launch.remarks = "Repair: " + repair + " S_id: " + supervisor_id
    else:
        launch.remarks = launch.remarks + ", " + "Repair: " + repair + " S_id: " + supervisor_id

    await db_session.flush()
    return launch


async def get_launches_from_date(db: AsyncSession, winch_id: int, day: date):
    return await LaunchRepository(db).list_for_day(winch_id, day)
