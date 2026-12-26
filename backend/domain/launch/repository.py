from dataclasses import asdict
from datetime import date, datetime, time

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database.base import on_day
from domain.launch import model
from domain.launch.entities import Drum, Launch, NewLaunch


class LaunchRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def get(self, launch_id: int) -> Launch | None:
        row = await self._session.get(model.Launch, launch_id)
        return row and row.to_entity(Launch)

    async def list_for_day(self, winch_id: int, day: date) -> list[Launch]:
        rows = await self._session.scalars(
            select(model.Launch)
            .where(model.Launch.winch_id == winch_id, on_day(model.Launch.timestamp, day))
            .order_by(model.Launch.launch_id)
        )
        return [row.to_entity(Launch) for row in rows]

    async def last_number(self, winch_id: int, drum: Drum) -> int | None:
        """The number on the drum's newest launch, which a correction can make lower than an older one.

        Burns have no number, so they are skipped. The row is locked, so this waits for an undo in progress.
        """
        return await self._session.scalar(
            select(model.Launch.launch_number)
            .where(
                model.Launch.winch_id == winch_id,
                model.Launch.drum == drum,
                model.Launch.launch_number.isnot(None),
            )
            .order_by(model.Launch.launch_id.desc())
            .limit(1)
            .with_for_update()
        )

    async def last_number_before(self, winch_id: int, drum: Drum, day: date) -> int | None:
        """The drum's launch number brought forward into `day`. Burns have no number, so they are skipped."""
        return await self._session.scalar(
            select(model.Launch.launch_number)
            .where(
                model.Launch.winch_id == winch_id,
                model.Launch.drum == drum,
                model.Launch.launch_number.isnot(None),
                model.Launch.timestamp < datetime.combine(day, time.min),
            )
            .order_by(model.Launch.timestamp.desc(), model.Launch.launch_id.desc())
            .limit(1)
        )

    async def add(self, launch: NewLaunch) -> Launch:
        """Returns the values as given. Reading the row back would lose the time zone."""
        row = model.Launch(**asdict(launch))
        self._session.add(row)
        await self._session.flush()
        return Launch(launch_id=row.launch_id, **asdict(launch))

    async def set_remarks(self, launch_id: int, remarks: str) -> None:
        await self._session.execute(
            update(model.Launch).where(model.Launch.launch_id == launch_id).values(remarks=remarks)
        )

    async def delete(self, launch_id: int) -> None:
        await self._session.execute(delete(model.Launch).where(model.Launch.launch_id == launch_id))

    async def delete_for_winches(self, squadron_id: str, winch_ids: tuple[int, ...]) -> None:
        await self._session.execute(
            delete(model.Launch).where(model.Launch.squadron_id == squadron_id, model.Launch.winch_id.in_(winch_ids))
        )
