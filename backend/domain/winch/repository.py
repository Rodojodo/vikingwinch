from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from domain.winch import model
from domain.winch.entities import Winch


class WinchRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def get(self, winch_id: int) -> Winch | None:
        row = await self._session.get(model.Winch, winch_id)
        return row and row.to_entity(Winch)

    async def lock(self, winch_id: int) -> Winch | None:
        """Like get, but holds the row until the transaction ends. Others locking it wait."""
        row = await self._session.get(model.Winch, winch_id, with_for_update=True)
        return row and row.to_entity(Winch)

    async def list_for_squadron(self, squadron_id: str) -> list[Winch]:
        rows = await self._session.scalars(select(model.Winch).where(model.Winch.squadron_id == squadron_id))
        return [row.to_entity(Winch) for row in rows]
