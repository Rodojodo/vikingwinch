from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    """The signed-in user a request is made by."""

    subject: str
    squadron_id: str
    operator_sn: str | None = None
    bypass_authorization: bool = False
