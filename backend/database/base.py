from dataclasses import fields
from datetime import date, datetime, time, timedelta
from typing import TypeVar

from sqlalchemy import and_
from sqlalchemy.orm import DeclarativeBase

Entity = TypeVar("Entity")


class Base(DeclarativeBase):
    def to_entity(self, entity: type[Entity]) -> Entity:
        """Copy this row into a plain dataclass with the same field names."""
        return entity(**{field.name: getattr(self, field.name) for field in fields(entity)})


def on_day(column, day: date):
    """A filter for rows whose time falls on `day`."""
    start = datetime.combine(day, time.min)
    return and_(column >= start, column < start + timedelta(days=1))
