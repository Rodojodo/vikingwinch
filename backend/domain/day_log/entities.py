from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class NewDayLog:
    squadron_id: str
    winch_id: int
    type: str
    timestamp: datetime | None
    operator_sn: str
    trainee: str | None
    hours: float | None


@dataclass(frozen=True)
class DayLog(NewDayLog):
    """A saved day log."""

    id: int
