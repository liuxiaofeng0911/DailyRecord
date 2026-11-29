"""历史照片回填：按拍摄日期自动归日，无法识别日期的进入「待归日」列表等人工指派。"""

from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DailyEntry, Photo
from .entry_service import clear_cover
from .timeutil import now_shanghai

UNDATED_LIMIT = 200


def ensure_entry(db: Session, user_id: int, day: date, operator: str) -> DailyEntry:
    """取当天记录，没有则建一条空正文的记录，让照片能在时间线里成组出现。"""
    entry = db.scalars(
        select(DailyEntry).where(DailyEntry.user_id == user_id, DailyEntry.entry_date == day)
    ).first()
    if entry is not None:
        return entry
    entry = DailyEntry(
        user_id=user_id,
        entry_date=day,
        note="",
        insert_user=operator,
        version=0,
    )
    db.add(entry)
    db.flush()
    return entry


def _ensure_cover(db: Session, entry: DailyEntry, photos: list[Photo]) -> None:
    cover = db.scalars(
        select(Photo).where(Photo.entry_id == entry.id, Photo.is_cover.is_(True))
    ).first()
    if cover is None and photos:
        photos[0].is_cover = True


def attach_day(
    db: Session, user_id: int, photos: list[Photo], day: date, operator: str
) -> DailyEntry:
    """把一批照片挂到指定日期：补拍摄时间、解除旧归属、维护封面。

    没有真实拍摄时间的照片只把 taken_at 置为当天 00:00 用于排序，同时标记
    time_unknown=True，避免把「只知日期」误当成当天 00:00 或 12:00 拍摄。
    """
    entry = ensure_entry(db, user_id, day, operator)
    day_start = datetime.combine(day, time.min)
    for photo in photos:
        if photo.entry_id is not None and photo.entry_id != entry.id:
            clear_cover(db, photo.entry_id, photo.id)
            photo.is_cover = False
        photo.entry_id = entry.id
        if photo.taken_at is None or photo.taken_at.date() != day:
            photo.taken_at = day_start
            photo.time_unknown = True
        photo.update_user = operator
        photo.update_time = now_shanghai()
        photo.version = int(photo.version or 0) + 1
    db.flush()
    _ensure_cover(db, entry, photos)
    db.flush()
    return entry


def undated_photos(db: Session, user_id: int, limit: int = UNDATED_LIMIT) -> list[Photo]:
    """待人工归日的照片：没有拍摄时间且未归属任何记录。"""
    return list(
        db.scalars(
            select(Photo)
            .where(
                Photo.user_id == user_id,
                Photo.deleted_at.is_(None),
                Photo.taken_at.is_(None),
                Photo.entry_id.is_(None),
            )
            .order_by(Photo.insert_time.desc(), Photo.id.desc())
            .limit(limit)
        ).all()
    )
