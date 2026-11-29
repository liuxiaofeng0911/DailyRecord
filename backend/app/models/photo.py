from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .common import CommonFields

# 照片与人物的关联：只存 Immich 人物 ID，人名单独放在 immich_person 里便于自定义
photo_person = Table(
    "photo_person",
    Base.metadata,
    Column(
        "photo_id", BigInteger, ForeignKey("photo.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("immich_person_id", String(64), primary_key=True),
    Column("user_id", BigInteger, nullable=False, index=True),
)


class ImmichPerson(CommonFields, Base):
    """Immich 人物主档：每个用户各有一套人物，人名可本地自定义。"""

    __tablename__ = "immich_person"
    __table_args__ = (
        UniqueConstraint("user_id", "immich_person_id", name="uq_immich_person_user"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    immich_person_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    # immich：来自照片库；manual：用户在本应用里改过名
    name_source: Mapped[str] = mapped_column(String(8), nullable=False, default="immich")
    hidden: Mapped[bool] = mapped_column(default=False, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Photo(CommonFields, Base):
    __tablename__ = "photo"

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    entry_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("daily_entry.id", ondelete="SET NULL"), nullable=True, index=True
    )
    immich_asset_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    storage_kind: Mapped[str] = mapped_column(String(8), nullable=False, default="immich")
    local_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    media_type: Mapped[str] = mapped_column(String(8), nullable=False, default="IMAGE")
    origin: Mapped[str] = mapped_column(String(8), nullable=False, default="upload")
    taken_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # 人工只指定了日期、没有真实拍摄时间：taken_at 仅取当天 00:00 用于排序，不代表实际时刻
    time_unknown: Mapped[bool] = mapped_column(default=False, nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False, default="")
    caption_source: Mapped[str] = mapped_column(String(8), nullable=False, default="none")
    ai_state: Mapped[str] = mapped_column(String(12), nullable=False, default="disabled")
    ai_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # AI 关键词数组，PostgreSQL 用 JSONB，开发态 SQLite 退化为 JSON
    ai_keywords: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, default=list
    )
    is_cover: Mapped[bool] = mapped_column(default=False, nullable=False)
    # 地点来自 Immich EXIF：城市用于筛选/展示，经纬度留给地图打点（P2）
    city: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    place: Mapped[str | None] = mapped_column(String(128), nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    geo_state: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    # 最近一次从 Immich 同步人脸关联的时间；为空表示待同步（人物视图用）
    persons_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    deleted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    purge_after: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)

    entry: Mapped["DailyEntry | None"] = relationship(back_populates="photos")  # noqa: F821
