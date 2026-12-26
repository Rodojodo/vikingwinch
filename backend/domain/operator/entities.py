from dataclasses import dataclass


@dataclass(frozen=True)
class Operator:
    service_no: str
    name: str
    squadron_id: str
    qualification_level: str


@dataclass(frozen=True)
class NewOperator:
    service_no: str
    auth_subject: str
    name: str
    squadron_id: str
    qualification_level: str
