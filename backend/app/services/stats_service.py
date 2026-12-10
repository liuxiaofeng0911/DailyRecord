"""日历聚合、连续天数与年度统计。"""

import calendar as calendar_module
from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..models import DailyEntry, DailyRecordItem, Tag, entry_tag
from .entry_service import active_photos
from .record_service import (
    CATEGORY_COMP_LEAVE,
    CATEGORY_MEDIA,
    CATEGORY_OVERTIME,
    RECORD_CATEGORIES,
)
from .timeutil import today_shanghai

MEDIA_LABELS = {
    "MOVIE": "电影",
    "TV": "剧集",
    "ANIME": "动画",
    "DOCUMENTARY": "纪录片",
}


def compute_streaks(days: set[date]) -> tuple[int, int]:
    """返回 (当前连续天数, 历史最长连续天数)。"""
    if not days:
        return 0, 0
    ordered = sorted(days)
    longest = 1
    run = 1
    for previous, current in zip(ordered, ordered[1:], strict=False):
        if (current - previous).days == 1:
            run += 1
        else:
            run = 1
        longest = max(longest, run)

    today = today_shanghai()
    cursor = today if today in days else today - timedelta(days=1)
    current_streak = 0
    while cursor in days:
        current_streak += 1
        cursor -= timedelta(days=1)
    return current_streak, longest


def _entries_in_range(db: Session, user_id: int, start: date, end: date) -> list[DailyEntry]:
    return list(
        db.scalars(
            select(DailyEntry)
            .where(
                DailyEntry.user_id == user_id,
                DailyEntry.entry_date >= start,
                DailyEntry.entry_date <= end,
            )
            .options(selectinload(DailyEntry.tags), selectinload(DailyEntry.photos))
            .order_by(DailyEntry.entry_date.asc())
        ).unique()
    )


def _day_row(entry: DailyEntry) -> dict:
    photos = active_photos(list(entry.photos))
    cover = next((photo.id for photo in photos if photo.is_cover), None)
    return {
        "date": entry.entry_date.isoformat(),
        "hasEntry": True,
        "photos": len(photos),
        "mood": entry.mood,
        "tags": [tag.name for tag in entry.tags],
        "coverPhotoId": str(cover) if cover else None,
    }


def calendar(db: Session, user_id: int, start: date, end: date) -> dict:
    entries = _entries_in_range(db, user_id, start, end)
    days = [_day_row(entry) for entry in entries]

    month_days: dict[int, int] = defaultdict(int)
    month_photos: dict[int, int] = defaultdict(int)
    for entry in entries:
        month_days[entry.entry_date.month] += 1
        month_photos[entry.entry_date.month] += len(active_photos(list(entry.photos)))

    months = []
    for month in range(1, 13):
        days_in_month = calendar_module.monthrange(start.year, month)[1]
        recorded = month_days.get(month, 0)
        months.append(
            {
                "month": month,
                "days": recorded,
                "daysInMonth": days_in_month,
                "rate": round(recorded / days_in_month, 4) if days_in_month else 0,
                "photos": month_photos.get(month, 0),
            }
        )

    all_days = {
        row
        for row in db.scalars(
            select(DailyEntry.entry_date).where(DailyEntry.user_id == user_id)
        ).all()
    }
    current_streak, longest_streak = compute_streaks(all_days)

    return {
        "days": days,
        "months": months,
        "totals": {
            "days": len(days),
            "photos": sum(len(active_photos(list(entry.photos))) for entry in entries),
            "currentStreak": current_streak,
            "longestStreak": longest_streak,
        },
    }


def top_tags(db: Session, user_id: int, start: date, end: date, limit: int = 12) -> list[dict]:
    rows = db.execute(
        select(Tag.name, func.count(entry_tag.c.entry_id).label("count"))
        .join(entry_tag, entry_tag.c.tag_id == Tag.id)
        .join(DailyEntry, DailyEntry.id == entry_tag.c.entry_id)
        .where(
            DailyEntry.user_id == user_id,
            Tag.user_id == user_id,
            DailyEntry.entry_date >= start,
            DailyEntry.entry_date <= end,
        )
        .group_by(Tag.name)
        .order_by(func.count(entry_tag.c.entry_id).desc(), Tag.name.asc())
        .limit(limit)
    ).all()
    return [{"name": name, "count": int(count)} for name, count in rows]


def mood_distribution(entries: list[DailyEntry]) -> list[dict]:
    counter = Counter(entry.mood for entry in entries if entry.mood)
    total = sum(counter.values())
    rows = [
        {
            "name": name,
            "count": count,
            "rate": round(count / total, 4) if total else 0,
        }
        for name, count in counter.most_common()
    ]
    return rows


def recent_days(db: Session, user_id: int, days: int = 30) -> list[dict]:
    today = today_shanghai()
    start = today - timedelta(days=days - 1)
    rows = db.scalars(
        select(DailyEntry.entry_date).where(
            DailyEntry.user_id == user_id,
            DailyEntry.entry_date >= start,
            DailyEntry.entry_date <= today,
        )
    ).all()
    recorded = set(rows)
    return [
        {
            "date": (start + timedelta(days=offset)).isoformat(),
            "recorded": (start + timedelta(days=offset)) in recorded,
        }
        for offset in range(days)
    ]


def overview(db: Session, user_id: int, start: date, end: date) -> dict:
    data = calendar(db, user_id, start, end)
    entries = _entries_in_range(db, user_id, start, end)
    return {
        "totals": data["totals"],
        "months": data["months"],
        "days": data["days"],
        "topTags": top_tags(db, user_id, start, end),
        "moods": mood_distribution(entries),
        "recentDays": recent_days(db, user_id),
    }


def _category_balance(db: Session, user_id: int) -> float:
    """全量加班与调休的差值，仅作参考，不受年份 / 区间筛选影响。"""
    overtime = db.scalar(
        select(func.coalesce(func.sum(DailyRecordItem.amount), 0)).where(
            DailyRecordItem.user_id == user_id,
            DailyRecordItem.category == CATEGORY_OVERTIME,
        )
    )
    leave = db.scalar(
        select(func.coalesce(func.sum(DailyRecordItem.amount), 0)).where(
            DailyRecordItem.user_id == user_id,
            DailyRecordItem.category == CATEGORY_COMP_LEAVE,
        )
    )
    return round(float(overtime or 0) - float(leave or 0), 2)


def _record_value(row: DailyRecordItem, category: str) -> float:
    if category == CATEGORY_MEDIA:
        return 1.0
    return float(row.amount or 0)


def category_stats(db: Session, user_id: int, category: str, start: date, end: date) -> dict:
    """按类别聚合；加班 / 调休按天，影视按作品数，不跨类别混算。"""
    if category not in RECORD_CATEGORIES:
        raise ValueError("unknown category")

    items = list(
        db.scalars(
            select(DailyRecordItem)
            .where(
                DailyRecordItem.user_id == user_id,
                DailyRecordItem.category == category,
                DailyRecordItem.entry_date >= start,
                DailyRecordItem.entry_date <= end,
            )
            .order_by(DailyRecordItem.entry_date.asc(), DailyRecordItem.sort_no, DailyRecordItem.id)
        ).all()
    )

    day_values: dict[date, dict] = defaultdict(lambda: {"amount": 0.0, "count": 0})
    month_values: dict[int, dict] = defaultdict(lambda: {"amount": 0.0, "count": 0})
    month_days: dict[int, set[date]] = defaultdict(set)
    for row in items:
        value = _record_value(row, category)
        day_values[row.entry_date]["amount"] += value
        day_values[row.entry_date]["count"] += 1
        month_values[row.entry_date.month]["amount"] += value
        month_values[row.entry_date.month]["count"] += 1
        month_days[row.entry_date.month].add(row.entry_date)

    months = []
    for month in range(1, 13):
        values = month_values.get(month, {"amount": 0.0, "count": 0})
        months.append(
            {
                "month": month,
                "days": len(month_days.get(month, set())),
                "amount": round(values["amount"], 2),
                "count": values["count"],
                "daysInMonth": calendar_module.monthrange(start.year, month)[1],
            }
        )

    if category == CATEGORY_MEDIA:
        grouped: dict[str, dict] = defaultdict(lambda: {"count": 0, "amount": 0})
        for row in items:
            name = MEDIA_LABELS.get(row.sub_type or "", "其他")
            grouped[name]["count"] += 1
            grouped[name]["amount"] += 1
        breakdown = [
            {"name": name, "count": value["count"], "amount": value["amount"]}
            for name, value in grouped.items()
        ]
    else:
        breakdown = [
            {
                "name": f"{month} 月",
                "count": int(values["count"] > 0),
                "amount": round(values["amount"], 2),
            }
            for month, values in sorted(month_values.items())
        ]

    today = today_shanghai()
    recent_start = today - timedelta(days=29)
    recent_values: dict[date, dict] = defaultdict(lambda: {"amount": 0.0, "count": 0})
    for row in db.scalars(
        select(DailyRecordItem).where(
            DailyRecordItem.user_id == user_id,
            DailyRecordItem.category == category,
            DailyRecordItem.entry_date >= recent_start,
            DailyRecordItem.entry_date <= today,
        )
    ).all():
        recent_values[row.entry_date]["amount"] += _record_value(row, category)
        recent_values[row.entry_date]["count"] += 1
    recent = [
        {
            "date": (recent_start + timedelta(days=offset)).isoformat(),
            "amount": round(recent_values[(recent_start + timedelta(days=offset))]["amount"], 2),
            "count": recent_values[(recent_start + timedelta(days=offset))]["count"],
        }
        for offset in range(30)
    ]

    days = [
        {
            "date": day.isoformat(),
            "hasEntry": True,
            "amount": round(values["amount"], 2),
            "count": values["count"],
        }
        for day, values in sorted(day_values.items())
    ]

    if category == CATEGORY_MEDIA:
        total_amount = len(items)
    else:
        total_amount = round(sum(_record_value(row, category) for row in items), 2)
    top_titles = []
    ratings = []
    if category == CATEGORY_MEDIA:
        title_counter = Counter((row.title or "").strip() for row in items if (row.title or "").strip())
        top_titles = [{"title": title, "count": count} for title, count in title_counter.most_common(8)]
        rating_counter = Counter(
            int((row.extra or {}).get("rating"))
            for row in items
            if (row.extra or {}).get("rating")
        )
        ratings = [
            {"score": score, "count": rating_counter.get(score, 0)} for score in range(1, 6)
        ]

    recent_items = [
        {
            "id": str(row.id),
            "date": row.entry_date.isoformat(),
            "category": row.category,
            "subType": row.sub_type,
            "title": row.title,
            "amount": float(row.amount) if row.amount is not None else None,
            "note": row.note or "",
            "rating": (row.extra or {}).get("rating"),
        }
        for row in sorted(
            items,
            key=lambda item: (item.entry_date, item.sort_no or 0, item.id),
            reverse=True,
        )[:20]
    ]

    return {
        "category": category,
        "unit": "count" if category == CATEGORY_MEDIA else "d",
        "totals": {
            "days": len(day_values),
            "items": len(items),
            "amount": total_amount,
            "compLeaveBalance": _category_balance(db, user_id)
            if category in (CATEGORY_OVERTIME, CATEGORY_COMP_LEAVE)
            else None,
        },
        "months": months,
        "breakdown": breakdown,
        "days": days,
        "recent": recent,
        "recentItems": recent_items,
        "topTitles": top_titles,
        "ratings": ratings,
    }
