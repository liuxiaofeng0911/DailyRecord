"""搜索服务：正文、照片描述与关键词的字面检索，叠加日期/心情/标签结构化筛选。

开启语义检索时，用天级向量召回叠加关键词结果，按 RRF 融合后分页；
pgvector / 向量模型不可用时自动退回纯关键词检索，并在 meta 里说明原因。
"""

import logging
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..models import DailyEntry, DailyRecordItem, Photo, Tag
from . import embedding
from .ollama import OllamaError

logger = logging.getLogger(__name__)

# 关键词与向量各自召回的上限，融合后再分页
RECALL_LIMIT = 120
RRF_K = 60


@dataclass
class SearchResult:
    rows: list[DailyEntry]
    total: int
    mode: str = "keyword"
    message: str = ""
    extra: dict = field(default_factory=dict)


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


def _base_filters(
    user_id: int,
    *,
    start: date | None,
    end: date | None,
    mood: str | None,
    tag: str | None,
    city: str | None,
) -> list:
    filters = [DailyEntry.user_id == user_id]
    if start is not None:
        filters.append(DailyEntry.entry_date >= start)
    if end is not None:
        filters.append(DailyEntry.entry_date <= end)
    if mood:
        filters.append(DailyEntry.mood == mood)
    if tag:
        filters.append(
            DailyEntry.id.in_(
                select(DailyEntry.id)
                .join(DailyEntry.tags)
                .where(Tag.user_id == user_id, Tag.name == tag)
            )
        )
    city_text = (city or "").strip()
    if city_text:
        filters.append(DailyEntry.id.in_(_photo_city_hits(user_id, city_text)))
    return filters


def _record_keyword_hits(user_id: int, like: str):
    return select(DailyRecordItem.entry_id).where(
        DailyRecordItem.user_id == user_id,
        or_(
            DailyRecordItem.title.ilike(like),
            DailyRecordItem.note.ilike(like),
        ),
    )


def _keyword_where(user_id: int, text: str):
    like = f"%{text}%"
    return or_(
        DailyEntry.note.ilike(like),
        DailyEntry.id.in_(_photo_keyword_hits(user_id, like)),
        DailyEntry.id.in_(_record_keyword_hits(user_id, like)),
    )


def _fuse(vector_ids: list[int], keyword_ids: list[int]) -> dict[int, float]:
    """RRF：两路排名倒数求和，避免余弦距离与字面命中直接比大小。"""
    scores: dict[int, float] = {}
    for rank, entry_id in enumerate(vector_ids):
        scores[entry_id] = scores.get(entry_id, 0.0) + 1.0 / (RRF_K + rank + 1)
    for rank, entry_id in enumerate(keyword_ids):
        scores[entry_id] = scores.get(entry_id, 0.0) + 1.0 / (RRF_K + rank + 1)
    return scores


def _load(db: Session, entry_ids: list[int]) -> dict[int, DailyEntry]:
    if not entry_ids:
        return {}
    rows = (
        db.scalars(
            select(DailyEntry)
            .where(DailyEntry.id.in_(entry_ids))
            .options(
                selectinload(DailyEntry.tags),
                selectinload(DailyEntry.photos),
                selectinload(DailyEntry.records),
            )
        )
        .unique()
        .all()
    )
    return {row.id: row for row in rows}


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
    semantic: bool = False,
    page_number: int = 1,
    page_size: int = 20,
) -> SearchResult:
    """返回当前账号命中的记录与总数；空条件等价于按日期倒序浏览全部记录。"""
    filters = _base_filters(user_id, start=start, end=end, mood=mood, tag=tag, city=city)
    text = (keyword or "").strip()

    if semantic and text:
        result = _semantic_search(db, user_id, filters, text, page_number, page_size)
        if result is not None:
            return result

    stmt = select(DailyEntry).where(*filters)
    if text:
        stmt = stmt.where(_keyword_where(user_id, text))
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = (
        db.scalars(
            stmt.options(
                selectinload(DailyEntry.tags),
                selectinload(DailyEntry.photos),
                selectinload(DailyEntry.records),
            )
            .order_by(DailyEntry.entry_date.desc())
            .offset((page_number - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    message = ""
    if semantic and text:
        message = "语义检索当前不可用，已按关键词匹配"
    return SearchResult(rows=list(rows), total=total, mode="keyword", message=message)


def _semantic_search(
    db: Session,
    user_id: int,
    filters: list,
    text: str,
    page_number: int,
    page_size: int,
) -> SearchResult | None:
    """混合检索；环境不支持或模型调用失败时返回 None，由调用方退回关键词。"""
    if not embedding.is_ready(db):
        return None
    try:
        vector_hits = embedding.search_entries(db, user_id, text, limit=RECALL_LIMIT)
    except OllamaError as exc:
        logger.warning("语义检索失败，退回关键词: %s", exc)
        return None

    allowed = set(db.scalars(select(DailyEntry.id).where(*filters)).all())
    vector_ids = [entry_id for entry_id, _ in vector_hits if entry_id in allowed]
    keyword_ids = [
        int(entry_id)
        for entry_id in db.scalars(
            select(DailyEntry.id)
            .where(*filters, _keyword_where(user_id, text))
            .order_by(DailyEntry.entry_date.desc())
            .limit(RECALL_LIMIT)
        ).all()
    ]
    scores = _fuse(vector_ids, keyword_ids)
    if not scores:
        return SearchResult(rows=[], total=0, mode="hybrid")

    loaded = _load(db, list(scores))
    order = sorted(
        scores,
        key=lambda entry_id: (
            -scores[entry_id],
            -(loaded[entry_id].entry_date.toordinal() if entry_id in loaded else 0),
        ),
    )
    total = len(order)
    page_ids = order[(page_number - 1) * page_size : page_number * page_size]
    rows = [loaded[entry_id] for entry_id in page_ids if entry_id in loaded]
    return SearchResult(
        rows=rows,
        total=total,
        mode="hybrid",
        extra={"vectorHit": len(vector_ids), "keywordHit": len(keyword_ids)},
    )
