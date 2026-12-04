from sqlalchemy import String, Enum, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .squadron import Squadron

class Operator(Base):
    __tablename__ = "operators"
    __table_args__ = (UniqueConstraint("auth_subject", name="uq_operators_auth_subject"),)

    service_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    auth_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    squadron_id: Mapped[str] = mapped_column(ForeignKey("squadrons.id"), nullable=False)
    qualification_level: Mapped[str] = mapped_column(Enum('trainee', 'operator', 'instructor', 'examiner'), nullable=False)

    squadron: Mapped["Squadron"] = relationship()