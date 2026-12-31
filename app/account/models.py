"""The database table for people who have signed in."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class AccountRole(StrEnum):
    """Which of the three logins an account belongs to."""

    user = "user"
    admin = "admin"
    agent = "agent"


class Account(Base):
    """A person who has signed in through one of the Okta logins."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("role", "issuer", "okta_user_id", name="uq_accounts_identity"),
        CheckConstraint("role IN ('user', 'admin', 'agent')", name="ck_accounts_role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    issuer: Mapped[str] = mapped_column(String(300))
    okta_user_id: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10))
    email: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
