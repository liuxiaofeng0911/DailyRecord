import logging
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError, not_found
from ..common.page import MAX_PAGE_SIZE, page_payload
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..models import ComUser, DailyEntry, Photo
from ..schemas.entry import PhotoOut
from ..schemas.photo import (
    AiBackfillRequest,
    AiStatusRequest,
    AssignDatesRequest,
    BackfillDaySummary,
    BackfillResult,
    PhotoDeleteRequest,
    PhotoDescribeRequest,
    PhotoGeoRefreshRequest,
    PhotoIdsRequest,
    PhotoListRequest,
    PhotoLocationRequest,
    PhotoUpdateRequest,
    TrashListRequest,
    UploadError,
    UploadResult,
)
from ..services import (
    ai_caption,
    audit,
    backfill,
    credential_service,
    embedding,
    photo_service,
    share_service,
    site_config,
    storage,
)
from ..services.entry_service import clear_cover
from ..services.immich import ImmichError
from ..services.ollama import OllamaError
from ..services.timeutil import now_shanghai, parse_datetime

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/photo",
    tags=["photo"],
    dependencies=[Depends(xss_guard), Depends(get_current_user)],
)


@router.post("/upload")
async def upload(
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    form = await request.form()
    entry_date_raw = form.get("entryDate")
    taken_at_raw = form.get("takenAt")
    entry_date: date | None = None
    if entry_date_raw:
        try:
            entry_date = date.fromisoformat(str(entry_date_raw)[:10])
        except ValueError:
            raise ApiError(codes.BAD_REQUEST, "entryDate 格式不正确") from None

    uploads = [
        value
        for key, value in form.multi_items()
        if key in ("files", "files[]") and hasattr(value, "filename")
    ]
    if not uploads:
        raise ApiError(codes.BAD_REQUEST, "请选择要上传的文件")

    entry = None
    if entry_date is not None:
        entry = db.scalars(
            select(DailyEntry).where(
                DailyEntry.user_id == user.id, DailyEntry.entry_date == entry_date
            )
        ).first()

    created: list[Photo] = []
    errors: list[dict] = []
    explicit_taken = parse_datetime(str(taken_at_raw)) if taken_at_raw else None

    entity = db.get(ComUser, user.id)
    credential = await credential_service.ensure_credential(db, entity) if entity else None
    client = credential_service.user_client(db, user.id)
    album_id = (credential.album_id or "") if credential else ""
    upload_limit_mb = site_config.upload_max_mb(db)
    ai_ready = site_config.ai_enabled(db)

    for upload_file in uploads:
        filename = upload_file.filename or "upload"
        try:
            content = await storage.read_upload(upload_file, upload_limit_mb)
            stored = await storage.store(
                user_id=user.id,
                filename=filename,
                content=content,
                content_type=upload_file.content_type or "",
                client=client,
                album_id=album_id,
            )
        except ApiError as exc:
            errors.append({"filename": filename, "reason": exc.message})
            continue
        except ImmichError as exc:
            errors.append({"filename": filename, "reason": str(exc)})
            continue

        taken_at = explicit_taken or stored["taken_at"]
        if entry_date is not None and explicit_taken is None:
            taken_at = datetime.combine(entry_date, taken_at.time())
        ai_state = "disabled"
        if ai_ready and entity is not None and entity.ai_caption_enabled:
            ai_state = "pending"

        photo = Photo(
            user_id=user.id,
            entry_id=entry.id if entry else None,
            immich_asset_id=stored["immich_asset_id"],
            storage_kind=stored["storage_kind"],
            local_path=stored["local_path"],
            mime_type=stored["mime_type"],
            media_type=stored["media_type"],
            origin="upload",
            taken_at=taken_at,
            ai_state=ai_state,
            city=stored.get("city"),
            place=stored.get("place"),
            latitude=stored.get("latitude"),
            longitude=stored.get("longitude"),
            geo_state=stored.get("geo_state") or "none",
            width=stored["width"],
            height=stored["height"],
            duration_ms=stored["duration_ms"],
            insert_user=user.userid,
        )
        db.add(photo)
        created.append(photo)

    if not created:
        db.rollback()
        reason = "；".join(f"{item['filename']}: {item['reason']}" for item in errors)
        raise ApiError(codes.BAD_REQUEST, reason or "上传失败")

    db.flush()
    if entry is not None:
        has_cover = db.scalars(
            select(Photo).where(Photo.entry_id == entry.id, Photo.is_cover.is_(True))
        ).first()
        if has_cover is None and created:
            created[0].is_cover = True
    db.commit()
    ai_caption.enqueue([photo.id for photo in created if photo.ai_state == "pending"])
    return ok(UploadResult(photos=[PhotoOut.model_validate(p) for p in created], errors=errors))


BACKFILL_MAX_FILES = 60


@router.post("/import/batch")
async def import_batch(
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """历史照片批量回填：按 EXIF 拍摄时间自动归到当天，读不到时间的进入待归日列表。"""
    form = await request.form()
    uploads = [
        value
        for key, value in form.multi_items()
        if key in ("files", "files[]") and hasattr(value, "filename")
    ]
    if not uploads:
        raise ApiError(codes.BAD_REQUEST, "请选择要回填的文件")
    if len(uploads) > BACKFILL_MAX_FILES:
        raise ApiError(codes.BAD_REQUEST, f"单次最多回填 {BACKFILL_MAX_FILES} 个文件")

    entity = db.get(ComUser, user.id)
    credential = await credential_service.ensure_credential(db, entity) if entity else None
    client = credential_service.user_client(db, user.id)
    album_id = (credential.album_id or "") if credential else ""
    upload_limit_mb = site_config.upload_max_mb(db)
    ai_ready = site_config.ai_enabled(db) and entity is not None and entity.ai_caption_enabled

    grouped: dict[date, list[Photo]] = {}
    undated: list[Photo] = []
    created: list[Photo] = []
    errors: list[dict] = []
    for upload in uploads:
        filename = upload.filename or "upload"
        try:
            content = await storage.read_upload(upload, upload_limit_mb)
            shot_at = storage.exif_taken_at(content)
            stored = await storage.store(
                user_id=user.id,
                filename=filename,
                content=content,
                content_type=upload.content_type or "",
                client=client,
                album_id=album_id,
                taken_at=shot_at,
            )
        except ApiError as exc:
            errors.append({"filename": filename, "reason": exc.message})
            continue
        except ImmichError as exc:
            errors.append({"filename": filename, "reason": str(exc)})
            continue

        day = shot_at.date() if shot_at else None
        photo = Photo(
            user_id=user.id,
            entry_id=None,
            immich_asset_id=stored["immich_asset_id"],
            storage_kind=stored["storage_kind"],
            local_path=stored["local_path"],
            mime_type=stored["mime_type"],
            media_type=stored["media_type"],
            origin="upload",
            taken_at=shot_at,
            time_unknown=day is None,
            ai_state="pending" if day and ai_ready else "disabled",
            city=stored.get("city"),
            place=stored.get("place"),
            latitude=stored.get("latitude"),
            longitude=stored.get("longitude"),
            geo_state=stored.get("geo_state") or "none",
            width=stored["width"],
            height=stored["height"],
            duration_ms=stored["duration_ms"],
            insert_user=user.userid,
        )
        db.add(photo)
        created.append(photo)
        if day is None:
            undated.append(photo)
        else:
            grouped.setdefault(day, []).append(photo)

    if not created:
        db.rollback()
        reason = "；".join(f"{item['filename']}: {item['reason']}" for item in errors)
        raise ApiError(codes.BAD_REQUEST, reason or "回填失败")

    db.flush()
    entries: list[DailyEntry] = []
    summaries: list[BackfillDaySummary] = []
    for day in sorted(grouped):
        entry = backfill.attach_day(db, user.id, grouped[day], day, user.userid)
        entries.append(entry)
        summaries.append(BackfillDaySummary(date=day, count=len(grouped[day])))
    db.commit()
    ai_caption.enqueue([photo.id for photo in created if photo.ai_state == "pending"])
    embedding.enqueue([entry.id for entry in entries])
    return ok(
        BackfillResult(
            imported=len(created),
            dated=summaries,
            undated=[PhotoOut.model_validate(photo) for photo in undated],
            errors=[UploadError(**item) for item in errors],
            limit=BACKFILL_MAX_FILES,
        )
    )


@router.post("/import/undated")
def undated_list(
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """待人工归日的照片：没有拍摄时间、也未归属任何记录。"""
    rows = backfill.undated_photos(db, user.id)
    return ok([PhotoOut.model_validate(row) for row in rows])


@router.post("/import/assign")
def assign_dates(
    payload: AssignDatesRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """把勾选的照片一次性归到指定日期，并补做 AI 注释。"""
    ids = [int(item) for item in payload.ids if str(item).isdigit()]
    if not ids:
        raise ApiError(codes.BAD_REQUEST, "请选择要归日的照片")
    rows = list(
        db.scalars(
            select(Photo).where(
                Photo.id.in_(ids), Photo.user_id == user.id, Photo.deleted_at.is_(None)
            )
        ).all()
    )
    if not rows:
        raise not_found("照片不存在")

    before = {
        photo.id: photo.taken_at.strftime("%Y-%m-%d %H:%M:%S") if photo.taken_at else None
        for photo in rows
    }
    entity = db.get(ComUser, user.id)
    ai_ready = site_config.ai_enabled(db) and entity is not None and entity.ai_caption_enabled
    entry = backfill.attach_day(db, user.id, rows, payload.date, user.userid)

    queued: list[int] = []
    for photo in rows:
        after = photo.taken_at.strftime("%Y-%m-%d %H:%M:%S") if photo.taken_at else None
        if before[photo.id] != after:
            _log_photo(
                db,
                photo,
                user,
                "UPDATE",
                [
                    {
                        "field": "takenAt",
                        "op": "replace",
                        "before": before[photo.id],
                        "after": after,
                        # 只知日期、没有真实拍摄时间时明确标记，避免被当成 00:00 拍摄
                        "timeUnknown": bool(photo.time_unknown),
                    }
                ],
                request,
            )
        if (
            ai_ready
            and photo.caption_source != "manual"
            and not (photo.caption or "").strip()
        ):
            photo.ai_state = "pending"
            queued.append(photo.id)
    db.commit()
    ai_caption.enqueue(queued)
    embedding.enqueue([entry.id])
    return ok(
        {
            "assigned": len(rows),
            "date": payload.date.isoformat(),
            "aiQueued": len(queued),
        }
    )


@router.post("/list")
def list_photos(
    payload: PhotoListRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    stmt = (
        select(Photo)
        .where(Photo.user_id == user.id, Photo.deleted_at.is_(None))
        .order_by(Photo.taken_at.desc())
    )
    if payload.entry_id:
        stmt = stmt.where(Photo.entry_id == int(payload.entry_id))
    if payload.unattached:
        stmt = stmt.where(Photo.entry_id.is_(None))
    if payload.start:
        stmt = stmt.where(Photo.taken_at >= datetime.combine(payload.start, datetime.min.time()))
    if payload.end:
        stmt = stmt.where(Photo.taken_at <= datetime.combine(payload.end, datetime.max.time()))
    page_size = min(max(payload.page_size, 1), 200)
    rows = db.scalars(stmt.limit(page_size)).all()
    return ok([PhotoOut.model_validate(row) for row in rows])


@router.post("/location")
def photo_location(
    payload: PhotoLocationRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """照片详细位置：只对照片本人下发坐标；共享/他人照片只回城市与提示。"""
    photo = db.scalars(
        select(Photo).where(Photo.id == int(payload.id), Photo.deleted_at.is_(None))
    ).first()
    if photo is None or not _can_read_photo(db, user, photo):
        raise not_found("照片不存在")
    own = photo.user_id == user.id
    entry = _photo_entry(db, photo)
    day = photo.taken_at.date() if photo.taken_at else (entry.entry_date if entry else None)
    return ok(
        {
            "id": str(photo.id),
            "canView": own,
            "latitude": float(photo.latitude) if own and photo.latitude is not None else None,
            "longitude": float(photo.longitude) if own and photo.longitude is not None else None,
            "city": photo.city,
            "place": photo.place,
            "geoState": photo.geo_state,
            "takenAt": photo.taken_at.strftime("%Y-%m-%d %H:%M:%S") if photo.taken_at else None,
            "date": day.isoformat() if day else None,
            "entryId": str(entry.id) if entry else None,
            "message": "" if own else "位置仅照片本人可见",
        }
    )


GEO_REFRESH_MAX = 200


@router.post("/geo/refresh")
async def refresh_geo(
    payload: PhotoGeoRefreshRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """重新识别未定位照片：本地照片重读原图 EXIF，照片库照片回查资产详情。"""
    limit = min(max(payload.limit, 1), GEO_REFRESH_MAX)
    missing = or_(Photo.latitude.is_(None), Photo.longitude.is_(None))
    rows = list(
        db.scalars(
            select(Photo)
            .where(Photo.user_id == user.id, Photo.deleted_at.is_(None), missing)
            .order_by(Photo.id)
            .limit(limit)
        ).all()
    )
    client = credential_service.user_client(db, user.id)
    updated = 0
    for photo in rows:
        geo: dict | None = None
        if photo.storage_kind == "local" and photo.local_path:
            try:
                geo = storage.exif_location(Path(photo.local_path).read_bytes())
            except OSError:
                geo = None
        elif (
            photo.storage_kind == "immich"
            and photo.immich_asset_id
            and client is not None
            and client.configured
        ):
            try:
                asset = await client.get_asset(photo.immich_asset_id)
            except ImmichError:
                continue
            if asset.get("latitude") is not None and asset.get("longitude") is not None:
                geo = {
                    "latitude": asset["latitude"],
                    "longitude": asset["longitude"],
                    "city": asset.get("city"),
                    "place": asset.get("place"),
                }
        if not geo:
            continue
        photo.latitude = geo["latitude"]
        photo.longitude = geo["longitude"]
        if geo.get("city"):
            photo.city = geo["city"]
        if geo.get("place"):
            photo.place = geo["place"]
        photo.geo_state = "ok"
        photo.update_user = user.userid
        photo.update_time = now_shanghai()
        photo.version = int(photo.version or 0) + 1
        updated += 1
    db.commit()
    remaining = int(
        db.scalar(
            select(func.count())
            .select_from(Photo)
            .where(Photo.user_id == user.id, Photo.deleted_at.is_(None), missing)
        )
        or 0
    )
    return ok({"checked": len(rows), "updated": updated, "remaining": remaining})


def _can_read_photo(db: Session, user: UserContext, photo: Photo) -> bool:
    """本人、所有者可读；组织共享双向可见的成员也可读取对方共享记录中的照片。"""
    if photo.user_id == user.id or user.is_owner:
        return True
    return share_service.can_view_shared_entries(db, user.id, photo.user_id)


@router.get("/thumbnail/{photo_id}")
async def thumbnail(
    photo_id: int,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    photo = db.scalars(select(Photo).where(Photo.id == photo_id)).first()
    if photo is None or not _can_read_photo(db, user, photo):
        return JSONResponse(status_code=404, content={"code": 404, "message": "照片不存在"})
    client = credential_service.user_client(db, photo.user_id)
    if photo.storage_kind == "immich" and client is None:
        entity = db.get(ComUser, photo.user_id)
        if entity is not None:
            await credential_service.ensure_credential(db, entity)
            client = credential_service.user_client(db, photo.user_id)
    try:
        content, mime = await storage.read_bytes(photo, size="preview", client=client)
    except (FileNotFoundError, ImmichError):
        return JSONResponse(status_code=404, content={"code": 404, "message": "照片文件不存在"})
    return Response(
        content=content,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.get("/original/{photo_id}")
async def original(
    photo_id: int,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    photo = db.scalars(select(Photo).where(Photo.id == photo_id)).first()
    if photo is None or not _can_read_photo(db, user, photo):
        return JSONResponse(status_code=404, content={"code": 404, "message": "照片不存在"})
    client = credential_service.user_client(db, photo.user_id)
    if photo.storage_kind == "immich" and client is None:
        entity = db.get(ComUser, photo.user_id)
        if entity is not None:
            await credential_service.ensure_credential(db, entity)
            client = credential_service.user_client(db, photo.user_id)
    try:
        content, mime = await storage.read_bytes(photo, size="original", client=client)
    except (FileNotFoundError, ImmichError):
        return JSONResponse(status_code=404, content={"code": 404, "message": "照片文件不存在"})
    return Response(content=content, media_type=mime)


def _photo_entry(db: Session, photo: Photo) -> DailyEntry | None:
    return db.get(DailyEntry, photo.entry_id) if photo.entry_id else None


def _log_photo(
    db: Session,
    photo: Photo,
    user: UserContext,
    action: str,
    changes: list[dict],
    request: Request,
) -> None:
    entry = _photo_entry(db, photo)
    audit.add_log(
        db,
        user=user,
        action=action,
        entity_type="PHOTO",
        changes=changes,
        entity_id=photo.id,
        entry=entry,
        entry_date=entry.entry_date if entry else (photo.taken_at.date() if photo.taken_at else None),
        request=request,
    )


@router.post("/update")
def update_photo(
    payload: PhotoUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    photo = db.scalars(
        select(Photo).where(
            Photo.id == int(payload.id),
            Photo.user_id == user.id,
            Photo.deleted_at.is_(None),
        )
    ).first()
    if photo is None:
        raise not_found("照片不存在")

    changes: list[dict] = []
    if payload.caption is not None:
        before_caption = photo.caption or ""
        photo.caption = payload.caption.strip()[:1000]
        photo.caption_source = "manual"
        photo.ai_state = "manual"
        if before_caption != photo.caption:
            changes.append(
                {
                    "field": "caption",
                    "op": "replace",
                    "before": before_caption,
                    "after": photo.caption,
                }
            )
    if payload.taken_at is not None:
        before_taken = (
            photo.taken_at.strftime("%Y-%m-%d %H:%M:%S") if photo.taken_at else None
        )
        photo.taken_at = payload.taken_at
        # 用户明确填了具体时间，就不再标记为「时间未知」
        photo.time_unknown = False
        after_taken = photo.taken_at.strftime("%Y-%m-%d %H:%M:%S")
        if before_taken != after_taken:
            changes.append(
                {
                    "field": "takenAt",
                    "op": "replace",
                    "before": before_taken,
                    "after": after_taken,
                }
            )
    if payload.is_cover is not None:
        before_cover = bool(photo.is_cover)
        if payload.is_cover and photo.entry_id is None:
            raise ApiError(codes.BAD_REQUEST, "未关联记录的照片不能设为封面")
        if payload.is_cover:
            clear_cover(db, photo.entry_id, photo.id)
        photo.is_cover = payload.is_cover
        if before_cover != photo.is_cover:
            changes.append(
                {
                    "field": "cover",
                    "op": "replace",
                    "before": before_cover,
                    "after": photo.is_cover,
                }
            )
    photo.update_user = user.userid
    photo.update_time = now_shanghai()
    photo.version = int(photo.version or 0) + 1
    if changes:
        _log_photo(db, photo, user, "UPDATE", changes, request)
    db.commit()
    return ok(PhotoOut.model_validate(photo))


AI_BACKFILL_LIMIT = 200


def _ai_range(start: date, end: date) -> tuple[datetime, datetime]:
    if start > end:
        raise ApiError(codes.BAD_REQUEST, "开始日期不能晚于结束日期")
    return (
        datetime.combine(start, datetime.min.time()),
        datetime.combine(end, datetime.max.time()),
    )


@router.post("/ai/backfill")
def ai_backfill(
    payload: AiBackfillRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """按日期范围补注释：默认只挑缺注释的素材，显式要求时才重跑已有 AI 结果。"""
    if not site_config.ai_enabled(db):
        raise ApiError(codes.AI_DISABLED, "AI 能力未开启")
    start, end = _ai_range(payload.start, payload.end)
    rows = db.scalars(
        select(Photo)
        .where(
            Photo.user_id == user.id,
            Photo.deleted_at.is_(None),
            Photo.media_type.in_(("IMAGE", "VIDEO")),
            Photo.taken_at.is_not(None),
            Photo.taken_at >= start,
            Photo.taken_at <= end,
        )
        .order_by(Photo.taken_at)
        .limit(AI_BACKFILL_LIMIT)
    ).all()

    picked: list[int] = []
    skipped = 0
    for photo in rows:
        if photo.caption_source == "manual":
            skipped += 1
            continue
        if not payload.regenerate and photo.ai_state == "done" and photo.caption:
            skipped += 1
            continue
        photo.ai_state = "pending"
        picked.append(photo.id)
    db.commit()
    ai_caption.enqueue(picked)
    return ok({"queued": len(picked), "skipped": skipped, "limit": AI_BACKFILL_LIMIT})


@router.post("/ai/status")
def ai_status(
    payload: AiStatusRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    start, end = _ai_range(payload.start, payload.end)
    rows = db.execute(
        select(Photo.ai_state, func.count())
        .where(
            Photo.user_id == user.id,
            Photo.deleted_at.is_(None),
            Photo.media_type.in_(("IMAGE", "VIDEO")),
            Photo.taken_at.is_not(None),
            Photo.taken_at >= start,
            Photo.taken_at <= end,
        )
        .group_by(Photo.ai_state)
    ).all()
    counts = {state: count for state, count in rows}
    return ok(
        {
            "total": sum(counts.values()),
            "pending": counts.get("pending", 0),
            "done": counts.get("done", 0),
            "failed": counts.get("failed", 0),
            "disabled": counts.get("disabled", 0),
            "queued": ai_caption.pending_count(),
        }
    )


@router.post("/delete")
def delete_photo(
    payload: PhotoDeleteRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    photo = db.scalars(
        select(Photo).where(
            Photo.id == int(payload.id),
            Photo.user_id == user.id,
            Photo.deleted_at.is_(None),
        )
    ).first()
    if photo is None:
        raise not_found("照片不存在")
    photo_service.soft_delete(
        db, photo, user.userid, days=site_config.trash_keep_days(db)
    )
    item = photo_service.trash_item(photo, db)
    _log_photo(
        db,
        photo,
        user,
        "TRASH",
        [
            {
                "field": "photo",
                "op": "trash",
                "mediaType": photo.media_type,
                "purgeAfter": item["purgeAfter"],
            }
        ],
        request,
    )
    db.commit()
    return ok({"id": str(photo.id), "purgeAfter": item["purgeAfter"]})


def _photo_scope(user: UserContext):
    if user.is_owner:
        return or_(Photo.user_id == user.id, Photo.user_id.is_not(None))
    return Photo.user_id == user.id


@router.post("/trash/list")
def trash_list(
    payload: TrashListRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    page_data = payload.page or {}
    try:
        page_number = max(int(page_data.get("pageNumber") or payload.page_number or 1), 1)
        page_size = min(
            max(int(page_data.get("pageSize") or payload.page_size or 20), 1), MAX_PAGE_SIZE
        )
    except (TypeError, ValueError):
        raise ApiError(codes.BAD_REQUEST, "分页参数不正确") from None

    base = select(Photo).where(Photo.user_id == user.id, Photo.deleted_at.is_not(None))
    total = db.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0
    rows = db.scalars(
        base.order_by(Photo.deleted_at.desc())
        .offset((page_number - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [photo_service.trash_item(row, db) for row in rows]
    return ok(page_payload(items, total, page_number, page_size))


@router.post("/trash/restore")
def trash_restore(
    payload: PhotoIdsRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    ids = [int(item) for item in payload.ids if str(item).isdigit()]
    if not ids:
        raise ApiError(codes.BAD_REQUEST, "请选择要恢复的照片")
    rows = db.scalars(
        select(Photo).where(
            Photo.id.in_(ids), _photo_scope(user), Photo.deleted_at.is_not(None)
        )
    ).all()
    restored: list[str] = []
    failed: list[dict] = []
    found = {photo.id for photo in rows}
    for photo in rows:
        photo_service.restore(db, photo, user.userid)
        _log_photo(
            db,
            photo,
            user,
            "RESTORE",
            [{"field": "photo", "op": "restore", "mediaType": photo.media_type}],
            request,
        )
        restored.append(str(photo.id))
    for photo_id in ids:
        if photo_id not in found:
            failed.append({"id": str(photo_id), "reason": "照片不存在或不在回收站"})
    db.commit()
    return ok({"restored": len(restored), "ids": restored, "failed": failed})


@router.post("/trash/purge")
async def trash_purge(
    payload: PhotoIdsRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    ids = [int(item) for item in payload.ids if str(item).isdigit()]
    if not ids:
        raise ApiError(codes.BAD_REQUEST, "请选择要彻底删除的照片")
    rows = list(
        db.scalars(
            select(Photo).where(
                Photo.id.in_(ids), _photo_scope(user), Photo.deleted_at.is_not(None)
            )
        )
    )
    purged: list[str] = []
    failed: list[dict] = []
    found = {photo.id for photo in rows}
    for photo in rows:
        _log_photo(
            db,
            photo,
            user,
            "PURGE",
            [
                {
                    "field": "photo",
                    "op": "purge",
                    "mediaType": photo.media_type,
                    "origin": photo.origin,
                }
            ],
            request,
        )
        await photo_service.purge_photo(db, photo)
        purged.append(str(photo.id))
    for photo_id in ids:
        if photo_id not in found:
            failed.append({"id": str(photo_id), "reason": "照片不存在或不在回收站"})
    db.commit()
    return ok({"purged": len(purged), "ids": purged, "failed": failed})


@router.post("/describe")
async def describe_photo(
    payload: PhotoDescribeRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    if not site_config.ai_enabled(db):
        raise ApiError(codes.AI_DISABLED, "AI 能力未开启")
    photo = db.scalars(
        select(Photo).where(Photo.id == int(payload.id), Photo.user_id == user.id)
    ).first()
    if photo is None:
        raise not_found("照片不存在")
    if photo.caption_source == "manual":
        return ok(PhotoOut.model_validate(photo))

    try:
        await ai_caption.caption_photo(db, photo)
    except (OllamaError, ImmichError, FileNotFoundError) as exc:
        photo.ai_state = "failed"
        photo.ai_attempts = int(photo.ai_attempts or 0) + 1
        db.commit()
        raise ApiError(codes.AI_UNAVAILABLE, str(exc)) from exc

    db.commit()
    return ok(PhotoOut.model_validate(photo))
