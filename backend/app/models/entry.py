from datetime import date

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..config import settings
from ..db import Base
from .common import CommonFields

entry_tag = Table(
    "entry_tag",
    Base.metadata,
    Column("entry_id", BigInteger, ForeignKey("daily_entry.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", BigInteger, ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True),
)


class DailyEntry(CommonFields, Base):
    __tablename__ = "daily_entry"
    __table_args__ = (UniqueConstraint("user_id", "entry_date", name="uq_daily_entry_user_date"),)

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    mood: Mapped[str | None] = mapped_column(String(32), nullable=True)

    tags: Mapped[list["Tag"]] = relationship(secondary=entry_tag, back_populates="entries")
    photos: Mapped[list["Photo"]] = relationship(  # noqa: F821
        back_populates="entry", order_by="Photo.taken_at"
    )
    records: Mapped[list["DailyRecordItem"]] = relationship(
        back_populates="entry",
        cascade="all, delete-orphan",
        order_by="DailyRecordItem.sort_no, DailyRecordItem.id",
    )


class DailyRecordItem(CommonFields, Base):
    """挂在当天记录下的类别化生活记录：加班 / 调休 / 影视。"""

    __tablename__ = "daily_record_item"

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("daily_entry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    sub_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    amount: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    unit: Mapped[str] = mapped_column(String(8), nullable=False, default="d")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    entry: Mapped[DailyEntry] = relationship(back_populates="records")


class Tag(CommonFields, Base):
    __tablename__ = "tag"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_tag_user_name"),)

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="tag")
    icon: Mapped[str | None] = mapped_column(String(32), nullable=True)

    entries: Mapped[list[DailyEntry]] = relationship(secondary=entry_tag, back_populates="tags")


class EntryEmbedding(CommonFields, Base):
    """天级语义向量：正文 + 当天照片注释 + 关键词，供语义检索与关键词混合排序。"""

    __tablename__ = "entry_embedding"
    __table_args__ = (
        UniqueConstraint("user_id", "entry_date", name="uq_entry_embedding_user_date"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("daily_entry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    embed_model: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    dim: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    embedding: Mapped[list[float]] = mapped_column(Vector(settings.embed_dim), nullable=False)
