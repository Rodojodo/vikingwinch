from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from domain.squadron.model import Squadron


class SquadronRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def exists(self, squadron_id: str) -> bool:
        found = await self._session.scalar(select(Squadron.id).where(Squadron.id == squadron_id))
        return found is not None


async def squadron_exists(db: AsyncSession, id: str):
    return await SquadronRepository(db).exists(id)
