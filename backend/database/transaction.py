from collections.abc import Awaitable, Callable
from typing import Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

Repos = TypeVar("Repos")
Result = TypeVar("Result")


class TransactionRunner(Generic[Repos]):
    """Runs a function as one database transaction.

    Each run opens its own session. On MySQL, a session that has already read
    something keeps seeing the data as it was then, even after waiting for a
    lock, so sharing the request's session would hide a finish that was saved
    while a launch waited.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        build_repos: Callable[[AsyncSession], Repos],
    ):
        self._session_factory = session_factory
        self._build_repos = build_repos

    async def run(self, fn: Callable[[Repos], Awaitable[Result]]) -> Result:
        """Commit when fn returns, or save nothing if it raises or is cancelled.

        fn may be run more than once in future, so it must not change anything
        outside itself.
        """
        async with self._session_factory.begin() as session:
            return await fn(self._build_repos(session))
