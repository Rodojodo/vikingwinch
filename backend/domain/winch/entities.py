from dataclasses import dataclass


@dataclass(frozen=True)
class Winch:
    id: int
    registration: str
    squadron_id: str
