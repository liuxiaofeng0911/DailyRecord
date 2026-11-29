"""周/月/年回顾：把一段时间里的记录与照片注释交给 LLM，归纳成三段式 Markdown。

结果按 `(user_id, period_type, period_start)` 缓存在 `daily_summary`，同一周期只有一条。
缓存是否过期依据区间内记录的最后修改时间：区间里有记录比摘要更新，就说明内容变了。
AI 总开关关闭或模型不可用时，按记录事实生成规则版摘要（不写库，不编造内容）。
"""

import logging
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..models import DailyEntry, DailySummary
from . import site_config, stats_service
from .entry_service import active_photos
from .ollama import OllamaError, summarize_period
from .timeutil import month_range, now_shanghai, today_shanghai, week_range, year_range

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v1"
# 交给模型的素材上限，避免一年记录把上下文撑爆
MATERIAL_LIMIT = 9000
NOTE_LIMIT = 120
CAPTION_LIMIT = 60
MAX_CAPTIONS_PER_DAY = 3
# 同一时间只让一个请求现场调模型，避免多个标签页一起把 Ollama 排队拖死
_generation_lock = threading.Lock()


def period_bounds(period_type: str, anchor: date) -> tuple[date, date]:
    """把一个日期换算成所属周期的起止日期；周以周一为第一天。"""
    if period_type == "week":
        return week_range(anchor)
    if period_type == "month":
        return month_range(anchor)
    return year_range(anchor.year)


def shift_anchor(period_type: str, anchor: date, offset: int) -> date:
    """前后翻一个周期，返回新周期的入口日期。"""
    if period_type == "week":
        return anchor + timedelta(days=7 * offset)
    if period_type == "month":
        index = anchor.year * 12 + (anchor.month - 1) + offset
        year, month = divmod(index, 12)
        return date(year, month + 1, 1)
    return date(anchor.year + offset, 1, 1)


def period_label(period_type: str, start: date, end: date) -> str:
    if period_type == "week":
        iso = start.isocalendar()
        return (
            f"{iso.year} 年第 {iso.week} 周"
            f"（{start.month} 月 {start.day} 日 - {end.month} 月 {end.day} 日）"
        )
    if period_type == "month":
        return f"{start.year} 年 {start.month} 月"
    return f"{start.year} 年"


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


def _overview(db: Session, user_id: int, start: date, end: date, entries: list[DailyEntry]) -> dict:
    photo_total = sum(len(active_photos(list(entry.photos))) for entry in entries)
    return {
        "days": len(entries),
        "photos": photo_total,
        "topTags": stats_service.top_tags(db, user_id, start, end, limit=8),
        "moods": stats_service.mood_distribution(entries)[:6],
    }


def _day_block(entry: DailyEntry) -> str:
    photos = active_photos(list(entry.photos))
    meta = [entry.entry_date.strftime("%Y-%m-%d")]
    cities: dict[str, int] = {}
    for photo in photos:
        if photo.city:
            cities[photo.city] = cities.get(photo.city, 0) + 1
    if cities:
        meta.append(max(cities, key=cities.get))
    if entry.mood:
        meta.append(f"心情：{entry.mood}")
    if entry.tags:
        meta.append("标签：" + "、".join(tag.name for tag in entry.tags))
    lines = ["，".join(meta)]
    note = " ".join((entry.note or "").split())
    if note:
        lines.append(f"正文：{note[:NOTE_LIMIT]}")
    captions = [
        photo.caption.strip()[:CAPTION_LIMIT] for photo in photos if (photo.caption or "").strip()
    ]
    if not captions:
        captions = [
            "、".join(str(word) for word in (photo.ai_keywords or [])[:4])
            for photo in photos
            if photo.ai_keywords
        ]
        captions = [caption[:CAPTION_LIMIT] for caption in captions if caption]
    if captions:
        lines.append("照片：" + "；".join(captions[:MAX_CAPTIONS_PER_DAY]))
    return "\n".join(lines)


def _material(label: str, entries: list[DailyEntry], overview: dict) -> str:
    head = [f"{label}：记录 {overview['days']} 天，素材 {overview['photos']} 个"]
    tags = overview["topTags"]
    if tags:
        head.append("常见标签：" + "、".join(item["name"] for item in tags[:5]))
    moods = overview["moods"]
    if moods:
        head.append("常见心情：" + "、".join(item["name"] for item in moods[:3]))
    blocks = [_day_block(entry) for entry in entries]
    return ("\n".join(head) + "\n\n" + "\n\n".join(blocks))[:MATERIAL_LIMIT]


def _highlights(entries: list[DailyEntry]) -> list[str]:
    ranked = sorted(
        entries,
        key=lambda entry: (len((entry.note or "").strip()), len(active_photos(list(entry.photos)))),
        reverse=True,
    )
    rows: list[str] = []
    for entry in ranked:
        note = " ".join((entry.note or "").split())
        photos = len(active_photos(list(entry.photos)))
        if not note and not photos:
            continue
        day = f"{entry.entry_date.month} 月 {entry.entry_date.day} 日"
        if note and photos:
            rows.append(f"- {day}：{note[:60]}（{photos} 个素材）")
        elif note:
            rows.append(f"- {day}：{note[:60]}")
        else:
            rows.append(f"- {day}：留下 {photos} 个素材")
        if len(rows) >= 3:
            break
    return rows


def _rule_content(label: str, entries: list[DailyEntry], overview: dict) -> str:
    """AI 不可用时的兜底：只陈述统计与原文摘录，不写模型臆测的内容。"""
    lines = ["## 概况", f"- 记录 {overview['days']} 天，共 {overview['photos']} 个素材"]
    moods = overview["moods"]
    if moods:
        lines.append(f"- 最常见的心情是「{moods[0]['name']}」，{moods[0]['count']} 天")
    tags = overview["topTags"]
    if tags:
        lines.append("- 常写到的标签：" + "、".join(item["name"] for item in tags[:5]))
    highlights = _highlights(entries)
    if highlights:
        lines.extend(["", "## 值得记住的片段", *highlights])
    lines.extend(
        [
            "",
            "## 一句话回顾",
            f"{label}留下了 {overview['days']} 天的记录和 {overview['photos']} 个素材。",
        ]
    )
    return "\n".join(lines)


def _is_stale(db: Session, user_id: int, start: date, end: date, row: DailySummary) -> bool:
    """区间内有记录比摘要更新，说明正文/心情/标签/照片数变了，缓存不再可信。"""
    latest = db.scalar(
        select(func.max(DailyEntry.update_time)).where(
            DailyEntry.user_id == user_id,
            DailyEntry.entry_date >= start,
            DailyEntry.entry_date <= end,
        )
    )
    return bool(latest and row.update_time and latest > row.update_time)


def _cached_payload(payload: dict, row: DailySummary) -> dict:
    payload.update(
        {
            "content": row.content,
            "source": "ai",
            "model": row.model,
            "generatedAt": (
                row.update_time.strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(row.update_time, datetime)
                else None
            ),
        }
    )
    return payload


def _save(
    db: Session,
    user_id: int,
    period_type: str,
    start: date,
    end: date,
    row: DailySummary | None,
    content: str,
) -> None:
    if row is None:
        row = DailySummary(
            user_id=user_id,
            period_type=period_type,
            period_start=start,
            period_end=end,
            content=content,
            model=settings.ollama_text_model,
            prompt_version=PROMPT_VERSION,
            insert_user=str(user_id),
        )
        db.add(row)
    else:
        row.period_end = end
        row.content = content
        row.model = settings.ollama_text_model
        row.prompt_version = PROMPT_VERSION
        row.version += 1
        row.update_user = str(user_id)
    db.commit()


def get_summary(
    db: Session,
    user_id: int,
    period_type: str,
    anchor: date,
    refresh: bool = False,
) -> dict:
    start, end = period_bounds(period_type, anchor)
    label = period_label(period_type, start, end)
    today = today_shanghai()
    entries = _entries_in_range(db, user_id, start, end)
    overview = _overview(db, user_id, start, end, entries)
    ai_ready = site_config.ai_enabled(db)
    row = db.scalars(
        select(DailySummary).where(
            DailySummary.user_id == user_id,
            DailySummary.period_type == period_type,
            DailySummary.period_start == start,
        )
    ).first()

    payload = {
        "periodType": period_type,
        "periodStart": start.isoformat(),
        "periodEnd": end.isoformat(),
        "label": label,
        "hasPrev": True,
        "hasNext": period_bounds(period_type, shift_anchor(period_type, anchor, 1))[0] <= today,
        "stats": overview,
        "aiEnabled": ai_ready,
        "content": "",
        "source": "none",
        "model": "",
        "generatedAt": None,
        "message": "",
    }

    if not entries:
        payload["message"] = "这段时间还没有记录，先在今天页写点什么再回来"
        return payload

    fresh = (
        row is not None
        and row.prompt_version == PROMPT_VERSION
        and not _is_stale(db, user_id, start, end, row)
    )
    if fresh and not refresh:
        return _cached_payload(payload, row)

    if not ai_ready:
        if row is not None and not refresh:
            payload = _cached_payload(payload, row)
            payload["message"] = (
                "AI 总开关已关闭，显示上次生成的摘要；记录有更新，内容可能不是最新的"
                if not fresh
                else "AI 总开关已关闭，这里显示上次生成的摘要"
            )
            return payload
        payload["content"] = _rule_content(label, entries, overview)
        payload["source"] = "rule"
        payload["message"] = "AI 总开关未开启，先按记录事实生成摘要；开启后可由模型写得更自然"
        return payload

    if not _generation_lock.acquire(blocking=False):
        if row is not None:
            payload = _cached_payload(payload, row)
            payload["message"] = "上一次摘要还在生成，先显示已缓存的结果"
        else:
            payload["content"] = _rule_content(label, entries, overview)
            payload["source"] = "rule"
            payload["message"] = "正在生成其他摘要，先按记录事实展示"
        return payload

    try:
        content = summarize_period(label, _material(label, entries, overview))
    except OllamaError as exc:
        logger.info("周期摘要生成失败: %s", exc)
        if row is not None:
            payload = _cached_payload(payload, row)
            payload["message"] = "AI 暂时不可用，先显示上次生成的摘要"
        else:
            payload["content"] = _rule_content(label, entries, overview)
            payload["source"] = "rule"
            payload["message"] = "AI 暂时不可用，先按记录事实展示"
        return payload
    finally:
        _generation_lock.release()

    _save(db, user_id, period_type, start, end, row, content)
    payload.update(
        {
            "content": content,
            "source": "ai",
            "model": settings.ollama_text_model,
            "generatedAt": now_shanghai().strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    return payload
