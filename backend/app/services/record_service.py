"""类别化生活记录：加班 / 调休天数与影视明细的校验、写入与序列化。"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError
from ..models import DailyEntry, DailyRecordItem
from ..schemas.entry import RecordItemIn, RecordItemOut

CATEGORY_OVERTIME = "OVERTIME"
CATEGORY_COMP_LEAVE = "COMP_LEAVE"
CATEGORY_MEDIA = "MEDIA"
RECORD_CATEGORIES = (CATEGORY_OVERTIME, CATEGORY_COMP_LEAVE, CATEGORY_MEDIA)

MEDIA_SUB_TYPES = ("MOVIE", "TV", "ANIME", "DOCUMENTARY")
MAX_RECORDS = 50
MAX_TITLE = 200
MAX_NOTE = 2000
MAX_DAYS = Decimal("2")
MIN_DAYS = Decimal("0.5")


def _clean(value: str | None, limit: int, label: str) -> str:
    text = (value or "").strip()
    if len(text) > limit:
        raise ApiError(codes.BAD_REQUEST, f"{label}不能超过 {limit} 字")
    return text


def _days(value: float | None, label: str) -> Decimal:
    if value is None:
        raise ApiError(codes.BAD_REQUEST, f"{label}天数不能为空")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ApiError(codes.BAD_REQUEST, f"{label}天数格式不正确") from None
    if amount < MIN_DAYS or amount > MAX_DAYS:
        raise ApiError(codes.BAD_REQUEST, f"{label}天数需在 0.5-2 天之间")
    steps = amount / Decimal("0.5")
    if steps != steps.to_integral_value():
        raise ApiError(codes.BAD_REQUEST, f"{label}天数必须以 0.5 天为步长")
    return amount


def _rating(extra: dict) -> int | None:
    raw = (extra or {}).get("rating")
    if raw in (None, "", 0):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ApiError(codes.BAD_REQUEST, "评分必须是 1-5 的整数") from None
    if value < 1 or value > 5:
        raise ApiError(codes.BAD_REQUEST, "评分必须是 1-5 的整数")
    return value


def normalize_records(
    db: Session, user_id: int, entry: DailyEntry, items: list[RecordItemIn]
) -> list[dict]:
    """校验并归一化提交的类别项；返回按提交顺序排列、含最终字段的列表。"""
    if len(items) > MAX_RECORDS:
        raise ApiError(codes.BAD_REQUEST, f"单日类别记录不能超过 {MAX_RECORDS} 条")

    normalized: list[dict] = []
    seen_ids: set[int] = set()
    single_categories: set[str] = set()

    for index, item in enumerate(items):
        category = (item.category or "").strip().upper()
        if category not in RECORD_CATEGORIES:
            raise ApiError(codes.BAD_REQUEST, "未知的记录类别")

        record_id: int | None = None
        if item.id:
            try:
                record_id = int(item.id)
            except (TypeError, ValueError):
                raise ApiError(codes.BAD_REQUEST, "类别记录 ID 不正确") from None
            if record_id in seen_ids:
                raise ApiError(codes.BAD_REQUEST, "类别记录 ID 重复")
            seen_ids.add(record_id)
            existing = db.get(DailyRecordItem, record_id)
            if (
                existing is None
                or existing.user_id != user_id
                or existing.entry_id != entry.id
                or existing.category != category
            ):
                raise ApiError(codes.BAD_REQUEST, "类别记录不存在或不属于当天记录")

        fields: dict = {
            "entry_date": entry.entry_date,
            "category": category,
            "unit": "d",
            "sort_no": 0,
        }

        if category in (CATEGORY_OVERTIME, CATEGORY_COMP_LEAVE):
            if category in single_categories:
                raise ApiError(codes.BAD_REQUEST, "加班与调休每天各只能有一条")
            single_categories.add(category)
            title = None
            if category == CATEGORY_COMP_LEAVE:
                title = _clean(item.title, MAX_TITLE, "调休事由") or None
            fields.update(
                sub_type=None,
                amount=_days(item.amount, "加班" if category == CATEGORY_OVERTIME else "调休"),
                title=title,
                note=_clean(item.note, MAX_NOTE, "备注") or None,
            )
        else:
            title = _clean(item.title, MAX_TITLE, "影视标题")
            if not title:
                raise ApiError(codes.BAD_REQUEST, "影视作品需要填写标题")
            sub_type = (item.sub_type or "MOVIE").strip().upper()
            if sub_type not in MEDIA_SUB_TYPES:
                raise ApiError(codes.BAD_REQUEST, "未知的影视类型")
            fields.update(
                sub_type=sub_type,
                title=title,
                amount=None,
                unit="count",
                note=_clean(item.note, MAX_NOTE, "感受 / 影评") or None,
                sort_no=index,
            )
            rating = _rating(item.extra)
            fields["extra"] = {"rating": rating} if rating else {}

        normalized.append({"id": record_id, "fields": fields})

    return normalized


def replace_records(
    db: Session, user_id: int, entry: DailyEntry, normalized: list[dict]
) -> None:
    """按提交结果整体替换当天类别项；缺失的旧项删除。"""
    existing = {
        int(row.id): row
        for row in db.scalars(
            select(DailyRecordItem).where(
                DailyRecordItem.entry_id == entry.id,
                DailyRecordItem.user_id == user_id,
            )
        ).all()
    }
    kept: set[int] = set()
    for item in normalized:
        record_id = item["id"]
        fields = item["fields"]
        if record_id is not None:
            row = existing.get(record_id)
            if row is None:  # normalize_records 已校验，这里只做防御
                raise ApiError(codes.BAD_REQUEST, "类别记录不存在")
            for key, value in fields.items():
                setattr(row, key, value)
            row.update_user = entry.update_user
        else:
            row = DailyRecordItem(
                user_id=user_id,
                entry_id=entry.id,
                insert_user=entry.insert_user,
                update_user=entry.update_user,
                **fields,
            )
            db.add(row)
        if record_id is not None:
            kept.add(record_id)

    for record_id, row in existing.items():
        if record_id not in kept:
            db.delete(row)
    db.flush()
    # 关系集合可能已被 selectinload 缓存，过期后让响应重新从库里取当天的最终明细
    db.expire(entry, ["records"])


def serialize_record(row: DailyRecordItem) -> RecordItemOut:
    return RecordItemOut(
        id=row.id,
        category=row.category,
        sub_type=row.sub_type,
        title=row.title,
        amount=float(row.amount) if row.amount is not None else None,
        unit=row.unit or "d",
        note=row.note,
        extra=row.extra or {},
        sort_no=row.sort_no or 0,
    )


def serialize_records(rows: list[DailyRecordItem]) -> list[RecordItemOut]:
    return [serialize_record(row) for row in sorted(rows, key=lambda item: (item.sort_no or 0, item.id))]


def record_summary(row: DailyRecordItem) -> str:
    """留痕用可读摘要，不写整段 JSON。"""
    if row.category == CATEGORY_OVERTIME:
        text = f"加班 {float(row.amount or 0):g} 天"
    elif row.category == CATEGORY_COMP_LEAVE:
        text = f"调休 {float(row.amount or 0):g} 天"
        if row.title:
            text += f"（{row.title}）"
    else:
        label = {
            "MOVIE": "电影",
            "TV": "剧集",
            "ANIME": "动画",
            "DOCUMENTARY": "纪录片",
        }.get(row.sub_type or "", "影视")
        text = f"{label}《{row.title or ''}》"
    rating = (row.extra or {}).get("rating")
    if rating:
        text += f" {rating} 星"
    note = (row.note or "").strip()
    if note:
        text += f"（{note[:40]}{'…' if len(note) > 40 else ''}）"
    return text
