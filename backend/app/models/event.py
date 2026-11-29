from datetime import date, datetime

from sqlalchemy import JSON, BigInteger, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .common import CommonFields


class DailyEvent(CommonFields, Base):
    """事件聚合结果缓存：按簇内容哈希命中，避免每次打开都调用 LLM。"""

    __tablename__ = "daily_event"
    __table_args__ = (
        UniqueConstraint("user_id", "signature", name="uq_daily_event_user_signature"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    signature: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    city: Mapped[str | None] = mapped_column(String(64), nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    day_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    photo_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    entry_ids: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    cover_photo_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    model: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    # ai：LLM 归纳；rule：AI 不可用时的规则标题
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="rule")
    generated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
