"""人物视图：复用 Immich 人脸，把照片关联到人物，再按人回看已记录的每一天。

- 人名以本地 `immich_person` 为准，可自定义；照片与人物的关联存 `photo_person`。
- 只读取照片库已有的人脸结果，不做人脸识别。
- 照片在导入/上传时若已带回 people 字段会直接关联，其余由「同步人脸」补齐。
"""

import asyncio
import logging
from datetime import date

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from ..models import DailyEntry, ImmichPerson, Photo, photo_person
from ..schemas.entry import PhotoOut
from ..services.immich import ImmichClient, ImmichError
from ..services.timeutil import now_shanghai

logger = logging.getLogger(__name__)

MAX_PEOPLE = 500
SYNC_PHOTO_LIMIT = 80
SYNC_CONCURRENCY = 6
MAX_DAY_PHOTOS = 200


async def fetch_people(client: ImmichClient, with_hidden: bool = False) -> list[dict]:
    """翻页读取照片库人物，最多 500 个，避免一次拉取过多。"""
    collected: list[dict] = []
    seen: set[str] = set()
    page = 1
    while page <= 5 and len(collected) < MAX_PEOPLE:
        data = await client.list_people(page=page, size=100, with_hidden=with_hidden)
        for item in data["people"]:
            if item["id"] and item["id"] not in seen:
                seen.add(item["id"])
                collected.append(item)
        if not data["hasNextPage"] or not data["people"]:
            break
        page += 1
    return collected[:MAX_PEOPLE]


def person_index(db: Session, user_id: int) -> dict[str, ImmichPerson]:
    """当前用户已同步的人物主档，批量关联时复用，避免逐个查询。"""
    return {
        row.immich_person_id: row
        for row in db.scalars(select(ImmichPerson).where(ImmichPerson.user_id == user_id)).all()
    }


def _upsert_person(
    db: Session, user_id: int, item: dict, existing: dict[str, ImmichPerson]
) -> ImmichPerson:
    person_id = str(item.get("id") or "")
    row = existing.get(person_id)
    now = now_shanghai()
    if row is None:
        row = ImmichPerson(
            user_id=user_id,
            immich_person_id=person_id,
            name=str(item.get("name") or "")[:64],
            name_source="immich",
            hidden=bool(item.get("hidden")),
            last_synced_at=now,
            insert_user=str(user_id),
        )
        db.add(row)
        db.flush()
        existing[person_id] = row
        return row
    if row.name_source != "manual" and item.get("name"):
        row.name = str(item["name"])[:64]
    row.hidden = bool(item.get("hidden"))
    row.last_synced_at = now
    return row


def link_people(
    db: Session,
    user_id: int,
    photo: Photo,
    people: list[dict],
    existing: dict[str, ImmichPerson] | None = None,
) -> int:
    """覆盖某张照片的人物关联，并标记已同步（没有脸也算同步完成）。"""
    if existing is None:
        existing = {
            row.immich_person_id: row
            for row in db.scalars(
                select(ImmichPerson).where(ImmichPerson.user_id == user_id)
            ).all()
        }
    db.execute(delete(photo_person).where(photo_person.c.photo_id == photo.id))
    linked = 0
    seen: set[str] = set()
    for item in people:
        person_id = str(item.get("id") or "")
        if not person_id or person_id in seen:
            continue
        seen.add(person_id)
        _upsert_person(db, user_id, item, existing)
        db.execute(
            insert(photo_person).values(
                photo_id=photo.id, immich_person_id=person_id, user_id=user_id
            )
        )
        linked += 1
    photo.persons_synced_at = now_shanghai()
    return linked


def pending_count(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Photo)
            .where(
                Photo.user_id == user_id,
                Photo.deleted_at.is_(None),
                Photo.immich_asset_id.is_not(None),
                Photo.persons_synced_at.is_(None),
            )
        )
        or 0
    )


async def sync_people_only(db: Session, client: ImmichClient, user_id: int) -> int:
    """只刷新人物名单（不含照片关联），打开人物页时调用一次即可。"""
    people = await fetch_people(client)
    existing = {
        row.immich_person_id: row
        for row in db.scalars(select(ImmichPerson).where(ImmichPerson.user_id == user_id)).all()
    }
    for item in people:
        _upsert_person(db, user_id, item, existing)
    db.commit()
    return len(people)


async def sync(db: Session, client: ImmichClient, user_id: int) -> dict:
    """同步人物主档，并为待同步照片补人物关联。"""
    people = await fetch_people(client)
    existing = {
        row.immich_person_id: row
        for row in db.scalars(select(ImmichPerson).where(ImmichPerson.user_id == user_id)).all()
    }
    for item in people:
        _upsert_person(db, user_id, item, existing)
    db.flush()

    targets = db.execute(
        select(Photo.id, Photo.immich_asset_id)
        .where(
            Photo.user_id == user_id,
            Photo.deleted_at.is_(None),
            Photo.immich_asset_id.is_not(None),
            Photo.persons_synced_at.is_(None),
        )
        .order_by(Photo.taken_at.desc().nullslast())
        .limit(SYNC_PHOTO_LIMIT)
    ).all()

    semaphore = asyncio.Semaphore(SYNC_CONCURRENCY)

    async def probe(photo_id: int, asset_id: str) -> tuple[int, list[dict] | None, str | None]:
        async with semaphore:
            try:
                asset = await client.get_asset(asset_id)
                return photo_id, asset.get("people") or [], None
            except ImmichError as exc:
                return photo_id, None, str(exc)

    results = await asyncio.gather(*(probe(row[0], row[1]) for row in targets))
    linked = 0
    failed = 0
    for photo_id, items, error in results:
        if items is None:
            # 403 要交给上层刷新凭据；其他错误（如资产已删除）标记完成，避免反复重试
            if error and "403" in error:
                raise ImmichError(error)
            failed += 1
            db.execute(
                update(Photo).where(Photo.id == photo_id).values(persons_synced_at=now_shanghai())
            )
            continue
        photo = db.get(Photo, photo_id)
        if photo is not None:
            linked += link_people(db, user_id, photo, items, existing)
        db.execute(
            update(Photo).where(Photo.id == photo_id).values(persons_synced_at=now_shanghai())
        )
    db.commit()
    return {
        "people": len(people),
        "photos": len(targets),
        "linked": linked,
        "failed": failed,
        "pending": pending_count(db, user_id),
    }


def list_persons(db: Session, user_id: int) -> dict:
    """人物卡片数据：照片数、记录天数、最近日期与封面。"""
    rows = list(db.scalars(select(ImmichPerson).where(ImmichPerson.user_id == user_id)).all())
    links = db.execute(
        select(photo_person.c.immich_person_id, Photo.id, Photo.entry_id, Photo.taken_at)
        .join(Photo, Photo.id == photo_person.c.photo_id)
        .where(photo_person.c.user_id == user_id, Photo.deleted_at.is_(None))
        .order_by(Photo.taken_at.desc().nullslast())
    ).all()

    stats: dict[str, dict] = {}
    for person_id, photo_id, entry_id, taken_at in links:
        item = stats.setdefault(
            person_id,
            {
                "photo_count": 0,
                "days": set(),
                "cover_photo_id": photo_id,
                "last_date": None,
            },
        )
        item["photo_count"] += 1
        if entry_id:
            item["days"].add(entry_id)
        if taken_at is not None:
            day = taken_at.date()
            if item["last_date"] is None or day > item["last_date"]:
                item["last_date"] = day

    persons = []
    for row in rows:
        item = stats.get(row.immich_person_id, {})
        persons.append(
            {
                "id": row.immich_person_id,
                "name": row.name or "",
                "displayName": row.name or "未命名",
                "nameSource": row.name_source,
                "photoCount": int(item.get("photo_count") or 0),
                "dayCount": len(item.get("days") or ()),
                "coverPhotoId": str(item["cover_photo_id"]) if item.get("cover_photo_id") else None,
                "lastDate": item["last_date"],
            }
        )
    persons.sort(
        key=lambda item: (
            -item["photoCount"],
            -(item["lastDate"].toordinal() if item["lastDate"] else 0),
            item["displayName"],
        )
    )
    synced_at = max(
        (row.last_synced_at for row in rows if row.last_synced_at is not None), default=None
    )
    return {
        "persons": persons,
        "pending": pending_count(db, user_id),
        "syncedAt": synced_at,
    }


def person_entries(db: Session, user_id: int, person_id: str, limit: int = MAX_DAY_PHOTOS) -> dict:
    """按天返回某个人的已记录照片，点日期可直达当天。"""
    rows = list(
        db.scalars(
            select(Photo)
            .join(photo_person, photo_person.c.photo_id == Photo.id)
            .where(
                Photo.user_id == user_id,
                Photo.deleted_at.is_(None),
                photo_person.c.immich_person_id == person_id,
            )
            .order_by(Photo.taken_at.desc().nullslast())
            .limit(limit + 1)
        ).all()
    )
    truncated = len(rows) > limit
    rows = rows[:limit]

    entry_ids = {photo.entry_id for photo in rows if photo.entry_id}
    entries = {
        entry.id: entry
        for entry in db.scalars(select(DailyEntry).where(DailyEntry.id.in_(entry_ids))).all()
    } if entry_ids else {}

    days: dict[date, dict] = {}
    for photo in rows:
        day = photo.taken_at.date() if photo.taken_at else photo.insert_time.date()
        group = days.setdefault(
            day,
            {"date": day, "entryId": None, "note": "", "photos": []},
        )
        if photo.entry_id and group["entryId"] is None:
            entry = entries.get(photo.entry_id)
            group["entryId"] = str(photo.entry_id)
            group["note"] = (entry.note or "") if entry else ""
        group["photos"].append(PhotoOut.model_validate(photo))

    person = db.scalars(
        select(ImmichPerson).where(
            ImmichPerson.user_id == user_id, ImmichPerson.immich_person_id == person_id
        )
    ).first()
    return {
        "personId": person_id,
        "name": (person.name if person else "") or "未命名",
        "days": [days[key] for key in sorted(days, reverse=True)],
        "truncated": truncated,
    }


async def rename(
    db: Session, client: ImmichClient | None, user_id: int, person_id: str, name: str
) -> dict:
    """本地改名；照片库凭据有 person.update 时一并写回 Immich。"""
    normalized = name.strip()[:64]
    row = db.scalars(
        select(ImmichPerson).where(
            ImmichPerson.user_id == user_id, ImmichPerson.immich_person_id == person_id
        )
    ).first()
    if row is None:
        row = ImmichPerson(
            user_id=user_id,
            immich_person_id=person_id,
            name=normalized,
            name_source="manual",
            insert_user=str(user_id),
        )
        db.add(row)
    else:
        row.name = normalized
        row.name_source = "manual"
    db.commit()

    synced = False
    message = ""
    if client is not None:
        try:
            await client.update_person_name(person_id, normalized)
            synced = True
        except ImmichError as exc:
            message = "已保存在本应用；照片库未同步（缺少 person.update 权限或网络不可用）"
            logger.info("人物改名写回 Immich 失败: %s", exc)
    return {"id": person_id, "name": normalized, "writtenToImmich": synced, "message": message}
