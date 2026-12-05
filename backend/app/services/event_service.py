"""事件聚合：把相邻日期、相近地点的记录聚成一段事件，LLM 归纳事件名。

聚类只依赖本地数据；LLM 不可用时用「地点 + 天数」生成规则标题，并在页面提示。
"""

import hashlib
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..models import DailyEntry, DailyEvent, Photo
from ..services import site_config
from ..services.ollama import OllamaError, name_event
from ..services.timeutil import now_shanghai

logger = logging.getLogger(__name__)

# 相邻记录最多间隔 3 天（中间可空 2 天）仍视为同一段事件
MAX_GAP_DAYS = 3
MAX_HOP_KM = 150.0
MAX_EVENTS = 16
AI_GENERATE_LIMIT = 6
AI_TIME_BUDGET_SECONDS = 60
EARTH_RADIUS_KM = 6371.0
# 单个事件最多 21 天、跨度最多 45 天：长期全勤记录不能被合并成一个巨型事件
MAX_EVENT_DAYS = 21
MAX_EVENT_SPAN_DAYS = 45
# 长期连续、缺少事件信号的日常记录不当作事件，避免每天打卡刷出一堆“事件”
ROUTINE_MIN_DAYS = 14
ROUTINE_PHOTOS_PER_DAY = 3.0
ROUTINE_NOTE_CHARS_PER_DAY = 80
# 送给 AI 的素材上限：按天均匀抽样再截断，避免上下文膨胀
MATERIAL_SAMPLE_DAYS = 10
MAX_EVENT_MATERIAL_CHARS = 3000
# 单进程内只允许一个请求现场调 LLM，避免两个标签页同时排队拖住 Ollama
_generation_lock = threading.Lock()


@dataclass
class EventDay:
    entry_id: int
    day: date
    note: str
    mood: str | None
    tags: list[str]
    event_tag: bool
    city: str
    latitude: float | None
    longitude: float | None
    photos: list[Photo]
    material: str

    @property
    def photo_count(self) -> int:
        return len(self.photos)

    @property
    def cover_photo_id(self) -> int | None:
        if not self.photos:
            return None
        cover = next((photo for photo in self.photos if photo.is_cover), None)
        return (cover or self.photos[0]).id

    @property
    def photo_ids(self) -> list[str]:
        return [str(photo.id) for photo in self.photos[:3]]


@dataclass
class EventCluster:
    days: list[EventDay] = field(default_factory=list)

    @property
    def start_date(self) -> date:
        return self.days[0].day

    @property
    def end_date(self) -> date:
        return self.days[-1].day

    @property
    def day_count(self) -> int:
        return len(self.days)

    @property
    def photo_count(self) -> int:
        return sum(day.photo_count for day in self.days)

    @property
    def cities(self) -> list[str]:
        counts: dict[str, int] = {}
        for day in self.days:
            if day.city:
                counts[day.city] = counts.get(day.city, 0) + 1
        return [name for name, _ in sorted(counts.items(), key=lambda item: -item[1])]

    @property
    def cover_photo_id(self) -> int | None:
        for day in reversed(self.days):
            if day.cover_photo_id:
                return day.cover_photo_id
        return None

    @property
    def worthy(self) -> bool:
        note_length = sum(len(day.note) for day in self.days)
        return (
            self.day_count >= 2
            or self.photo_count >= 4
            or note_length >= 40
            or any(day.event_tag for day in self.days)
        )

    @property
    def routine(self) -> bool:
        """长期连续、没有旅行/事件标签/高密度照片的日常记录，不应当作事件。"""
        if self.day_count < ROUTINE_MIN_DAYS:
            return False
        if any(day.event_tag for day in self.days):
            return False
        if len(self.cities) >= 2:
            return False
        note_length = sum(len(day.note) for day in self.days)
        photos_per_day = self.photo_count / self.day_count
        return (
            photos_per_day < ROUTINE_PHOTOS_PER_DAY
            and note_length < self.day_count * ROUTINE_NOTE_CHARS_PER_DAY
        )

    @property
    def signature(self) -> str:
        raw = "\n".join(day.material for day in self.days)
        key = f"{self.start_date}|{self.end_date}|{'/'.join(self.cities)}|{raw}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:64]

    def rule_title(self) -> tuple[str, str]:
        city = self.cities[0] if self.cities else ""
        if city:
            title = f"{city}的 {self.day_count} 天" if self.day_count > 1 else f"{city}的一天"
        elif self.day_count > 1:
            title = f"{self.start_date.month} 月的 {self.day_count} 天"
        else:
            title = f"{self.start_date.month} 月 {self.start_date.day} 日"
        summary = next((day.note.strip() for day in self.days if day.note.strip()), "")
        if not summary and self.photo_count:
            summary = f"{self.day_count} 天里留下了 {self.photo_count} 张照片"
        return title, summary[:80]

    def material(self) -> str:
        days = self.days
        if len(days) > MATERIAL_SAMPLE_DAYS:
            # 均匀抽样并保留首尾，避免只截到前几天的内容
            indexes = sorted(
                {
                    round(index * (len(days) - 1) / (MATERIAL_SAMPLE_DAYS - 1))
                    for index in range(MATERIAL_SAMPLE_DAYS)
                }
            )
            days = [days[index] for index in indexes]
        # 按天分配预算，保证抽样后的每天都能进入上下文，而不是只保留开头
        budget = max((MAX_EVENT_MATERIAL_CHARS - 100) // max(len(days), 1), 80)
        text = "\n\n".join(day.material[:budget] for day in days)
        if len(text) > MAX_EVENT_MATERIAL_CHARS:
            text = text[:MAX_EVENT_MATERIAL_CHARS].rstrip() + "\n（后面还有记录，已省略）"
        return text

    def label(self) -> str:
        if self.start_date == self.end_date:
            return self.start_date.strftime("%Y 年 %m 月 %d 日")
        return (
            f"{self.start_date.strftime('%Y 年 %m 月 %d 日')} 到 "
            f"{self.end_date.strftime('%m 月 %d 日')}"
        )


def _distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    rad = math.radians
    dlat = rad(lat2 - lat1)
    dlng = rad(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(dlng / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _day_material(entry: DailyEntry, photos: list[Photo], city: str) -> str:
    head = entry.entry_date.strftime("%Y-%m-%d")
    meta = "，".join(
        item
        for item in (
            city,
            f"心情：{entry.mood}" if entry.mood else "",
            f"标签：{'、'.join(tag.name for tag in entry.tags)}" if entry.tags else "",
        )
        if item
    )
    lines = [f"{head} {meta}".strip()]
    if entry.note.strip():
        lines.append(f"正文：{entry.note.strip()[:240]}")
    captions = []
    for photo in photos[:6]:
        if photo.caption:
            captions.append(photo.caption[:80])
        elif photo.ai_keywords:
            captions.append("、".join(str(word) for word in photo.ai_keywords[:5]))
    if captions:
        lines.append("照片：" + "；".join(captions))
    return "\n".join(lines)


def _build_days(db: Session, user_id: int, start: date, end: date) -> list[EventDay]:
    entries = (
        db.scalars(
            select(DailyEntry)
            .where(
                DailyEntry.user_id == user_id,
                DailyEntry.entry_date >= start,
                DailyEntry.entry_date <= end,
            )
            .options(selectinload(DailyEntry.tags), selectinload(DailyEntry.photos))
            .order_by(DailyEntry.entry_date.asc())
        )
        .unique()
        .all()
    )
    days: list[EventDay] = []
    for entry in entries:
        photos = [photo for photo in entry.photos if photo.deleted_at is None]
        cities: dict[str, int] = {}
        coords: list[tuple[float, float]] = []
        for photo in photos:
            if photo.city:
                cities[photo.city] = cities.get(photo.city, 0) + 1
            if photo.latitude is not None and photo.longitude is not None:
                coords.append((float(photo.latitude), float(photo.longitude)))
        city = max(cities, key=cities.get) if cities else ""
        latitude = sum(item[0] for item in coords) / len(coords) if coords else None
        longitude = sum(item[1] for item in coords) / len(coords) if coords else None
        tags = [tag.name for tag in entry.tags]
        days.append(
            EventDay(
                entry_id=entry.id,
                day=entry.entry_date,
                note=entry.note or "",
                mood=entry.mood,
                tags=tags,
                event_tag=any(tag.kind == "event" for tag in entry.tags),
                city=city,
                latitude=latitude,
                longitude=longitude,
                photos=photos,
                material=_day_material(entry, photos, city),
            )
        )
    return days


def _can_merge(previous: EventDay, current: EventDay) -> bool:
    if (current.day - previous.day).days > MAX_GAP_DAYS:
        return False
    if previous.city and current.city and previous.city != current.city:
        # 跨城市只在相邻两天内合并（例如连续赶路）；隔天回城不并入旅行
        if (current.day - previous.day).days > 1:
            return False
        if (
            previous.latitude is None
            or previous.longitude is None
            or current.latitude is None
            or current.longitude is None
        ):
            return False
        return (
            _distance_km(
                previous.latitude, previous.longitude, current.latitude, current.longitude
            )
            <= MAX_HOP_KM
        )
    return True


def _split_segment(segment: list[EventDay]) -> list[EventCluster]:
    """把过长的连续记录切成多个有上限的事件候选。"""
    clusters: list[EventCluster] = []
    current: list[EventDay] = []
    for day in segment:
        too_many = len(current) >= MAX_EVENT_DAYS
        too_long = bool(current) and (day.day - current[0].day).days > MAX_EVENT_SPAN_DAYS
        if current and (too_many or too_long):
            clusters.append(EventCluster(days=current))
            current = []
        current.append(day)
    if current:
        clusters.append(EventCluster(days=current))
    return clusters


def build_clusters(db: Session, user_id: int, start: date, end: date) -> list[EventCluster]:
    days = _build_days(db, user_id, start, end)
    segments: list[list[EventDay]] = []
    for day in days:
        if segments and _can_merge(segments[-1][-1], day):
            segments[-1].append(day)
        else:
            segments.append([day])
    clusters: list[EventCluster] = []
    for segment in segments:
        # 整段长期日常记录直接跳过，避免切分后的零头又被当成事件
        if EventCluster(days=segment).routine:
            continue
        # 长段里夹杂旅行时，只保留有事件信号的切片，日常切片不再刷屏
        clusters.extend(
            cluster
            for cluster in _split_segment(segment)
            if cluster.worthy and not cluster.routine
        )
    clusters.sort(key=lambda cluster: (cluster.end_date, cluster.start_date), reverse=True)
    return clusters[:MAX_EVENTS]


def _event_payload(cluster: EventCluster, title: str, summary: str, source: str) -> dict:
    return {
        "signature": cluster.signature,
        "title": title,
        "summary": summary,
        "source": source,
        "city": cluster.cities[0] if cluster.cities else None,
        "cities": cluster.cities,
        "startDate": cluster.start_date.isoformat(),
        "endDate": cluster.end_date.isoformat(),
        "dayCount": cluster.day_count,
        "photoCount": cluster.photo_count,
        "coverPhotoId": str(cluster.cover_photo_id) if cluster.cover_photo_id else None,
        "days": [
            {
                "date": day.day.isoformat(),
                "entryId": str(day.entry_id),
                "note": day.note,
                "mood": day.mood,
                "photoCount": day.photo_count,
                "coverPhotoId": str(day.cover_photo_id) if day.cover_photo_id else None,
                "photoIds": day.photo_ids,
            }
            for day in cluster.days
        ],
    }


def list_events(
    db: Session,
    user_id: int,
    start: date,
    end: date,
    refresh: bool = False,
) -> dict:
    if start > end:
        from ..common import codes
        from ..common.exceptions import ApiError

        raise ApiError(codes.BAD_REQUEST, "开始日期不能晚于结束日期")
    clusters = build_clusters(db, user_id, start, end)
    signatures = [cluster.signature for cluster in clusters]
    ai_ready = site_config.ai_enabled(db)

    if refresh:
        db.execute(
            delete(DailyEvent).where(
                DailyEvent.user_id == user_id,
                DailyEvent.start_date >= start,
                DailyEvent.end_date <= end,
            )
        )
        db.commit()

    cached: dict[str, DailyEvent] = {}
    if signatures:
        cached = {
            row.signature: row
            for row in db.scalars(
                select(DailyEvent).where(
                    DailyEvent.user_id == user_id, DailyEvent.signature.in_(signatures)
                )
            ).all()
        }

    events = []
    generated = 0
    failed = 0
    pending = 0
    can_generate = ai_ready and _generation_lock.acquire(blocking=False)
    deadline = time.monotonic() + AI_TIME_BUDGET_SECONDS
    try:
        for cluster in clusters:
            signature = cluster.signature
            row = cached.get(signature)
            if row is not None:
                events.append(_event_payload(cluster, row.title, row.summary, row.source))
                continue

            if (
                can_generate
                and generated < AI_GENERATE_LIMIT
                and time.monotonic() < deadline
            ):
                try:
                    title, summary = name_event(cluster.label(), cluster.material())
                    row = DailyEvent(
                        user_id=user_id,
                        signature=signature,
                        title=title,
                        summary=summary,
                        city=cluster.cities[0] if cluster.cities else None,
                        start_date=cluster.start_date,
                        end_date=cluster.end_date,
                        day_count=cluster.day_count,
                        photo_count=cluster.photo_count,
                        entry_ids=[str(day.entry_id) for day in cluster.days],
                        cover_photo_id=cluster.cover_photo_id,
                        model=settings.ollama_text_model,
                        source="ai",
                        generated_at=now_shanghai(),
                        insert_user=str(user_id),
                    )
                    db.add(row)
                    db.flush()
                    generated += 1
                    events.append(_event_payload(cluster, title, summary, "ai"))
                    continue
                except OllamaError as exc:
                    logger.info("事件归纳失败，改用规则标题: %s", exc)
                    failed += 1
            elif ai_ready:
                pending += 1

            title, summary = cluster.rule_title()
            events.append(_event_payload(cluster, title, summary, "rule"))
    finally:
        if can_generate:
            _generation_lock.release()

    if ai_ready and generated:
        db.commit()

    # 清理本次范围内已失效的缓存（正文或照片变了会生成新 signature）
    if signatures:
        db.execute(
            delete(DailyEvent).where(
                DailyEvent.user_id == user_id,
                DailyEvent.start_date >= start,
                DailyEvent.end_date <= end,
                DailyEvent.signature.not_in(signatures),
            )
        )
    else:
        db.execute(
            delete(DailyEvent).where(
                DailyEvent.user_id == user_id,
                DailyEvent.start_date >= start,
                DailyEvent.end_date <= end,
            )
        )
    db.commit()

    message = ""
    if not ai_ready:
        message = "AI 总开关未开启，事件名按地点与天数生成；开启后可由模型归纳更自然的名称"
    elif failed:
        message = "部分事件归纳失败，已先用规则标题展示，稍后可点「重新归纳」重试"
    elif pending:
        message = f"还有 {pending} 段事件待归纳，再次打开或点「重新归纳」继续"
    return {
        "events": events,
        "aiEnabled": ai_ready,
        "generated": generated,
        "pending": pending,
        "failed": failed,
        "message": message,
        "range": {"start": start.isoformat(), "end": end.isoformat()},
    }
