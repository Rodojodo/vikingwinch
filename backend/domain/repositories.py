from domain.day_log.repository import DayLogRepository
from domain.launch.repository import LaunchRepository
from domain.operator.repository import OperatorRepository
from domain.squadron.repository import SquadronRepository
from domain.winch.repository import WinchRepository


class Repos:
    """Every repository, sharing one database session and so one transaction."""

    def __init__(self, session):
        self.squadrons = SquadronRepository(session)
        self.operators = OperatorRepository(session)
        self.winches = WinchRepository(session)
        self.day_logs = DayLogRepository(session)
        self.launches = LaunchRepository(session)
