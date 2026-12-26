from dataclasses import fields
from typing import TypeVar

from sqlalchemy.orm import DeclarativeBase

Entity = TypeVar("Entity")


class Base(DeclarativeBase):
    def to_entity(self, entity: type[Entity]) -> Entity:
        """Copy this row into a plain dataclass with the same field names."""
        return entity(**{field.name: getattr(self, field.name) for field in fields(entity)})
