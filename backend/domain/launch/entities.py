from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Drum = Literal["left", "right"]


@dataclass(frozen=True)
class NewLaunch:
    launch_number: int | None
    squadron_id: str
    winch_id: int
    drum: Drum
    timestamp: datetime | None
    operator_sn: str
    remarks: str | None


@dataclass(frozen=True)
class Launch(NewLaunch):
    """A saved launch."""

    launch_id: int
