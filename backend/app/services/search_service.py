"""搜索服务：正文、照片描述与关键词的字面检索，叠加日期/心情/标签结构化筛选。"""

from datetime import date

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..models import DailyEntry, Photo, Tag


def _photo_keyword_hits(user_id: int, like: str):
    return select(Photo.entry_id).where(
        Photo.user_id == user_id,
        Photo.entry_id.is_not(None),
        Photo.deleted_at.is_(None),
        or_(
            Photo.caption.ilike(like),
            cast(Photo.ai_keywords, String).ilike(like),
        ),
    )


def _photo_city_hits(user_id: int, city: str):
    return select(Photo.entry_id).where(
        Photo.user_id == user_id,
        Photo.entry_id.is_not(None),
        Photo.deleted_at.is_(None),
        Photo.city.ilike(f"%{city}%"),
    )


def search_entries(
    db: Session,
    user_id: int,
    *,
    keyword: str = "",
    start: date | None = None,
    end: date | None = None,
    mood: str | None = None,
    tag: str | None = None,
    city: str | None = None,
    page_number: int = 1,
    page_size: int = 20,
) -> tuple[list[DailyEntry], int]:
    """返回当前账号命中的记录与总数；空条件等价于按日期倒序浏览全部记录。"""
    stmt = select(DailyEntry).where(DailyEntry.user_id == user_id)
    if start is not None:
        stmt = stmt.where(DailyEntry.entry_date >= start)
    if end is not None:
        stmt = stmt.where(DailyEntry.entry_date <= end)
    if mood:
        stmt = stmt.where(DailyEntry.mood == mood)
    if tag:
        stmt = stmt.where(
            DailyEntry.id.in_(
                select(DailyEntry.id)
                .join(DailyEntry.tags)
                .where(Tag.user_id == user_id, Tag.name == tag)
            )
        )
    city_text = (city or "").strip()
    if city_text:
        stmt = stmt.where(DailyEntry.id.in_(_photo_city_hits(user_id, city_text)))

    text = (keyword or "").strip()
    if text:
        like = f"%{text}%"
        stmt = stmt.where(
            or_(
                DailyEntry.note.ilike(like),
                DailyEntry.id.in_(_photo_keyword_hits(user_id, like)),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = (
        db.scalars(
            stmt.options(selectinload(DailyEntry.tags), selectinload(DailyEntry.photos))
            .order_by(DailyEntry.entry_date.desc())
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return list(rows), total
