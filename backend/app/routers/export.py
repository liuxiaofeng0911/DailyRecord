import json
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..common import codes
from ..common.exceptions import ApiError
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..models import DailyEntry
from ..schemas.stats import ExportRequest
from ..services.entry_service import active_photos
from ..services.timeutil import now_shanghai, today_shanghai

router = APIRouter(
    prefix="/export",
    tags=["export"],
    dependencies=[Depends(xss_guard), Depends(get_current_user)],
)


def _range(payload: ExportRequest) -> tuple[date, date]:
    start = payload.start or date(1970, 1, 1)
    end = payload.end or today_shanghai()
    if start > end:
        raise ApiError(codes.BAD_REQUEST, "开始日期不能晚于结束日期")
    return start, end


def _photo_json(photo, include_captions: bool, include_asset_ids: bool) -> dict:
    """按脱敏选项输出单张照片；资产 ID 与描述都可关闭。"""
    item = {
        "id": str(photo.id),
        "mediaType": photo.media_type,
        "takenAt": photo.taken_at.strftime("%Y-%m-%d %H:%M:%S") if photo.taken_at else None,
        "timeUnknown": bool(photo.time_unknown),
    }
    if include_captions:
        item["caption"] = photo.caption
    if include_asset_ids:
        item["immichAssetId"] = photo.immich_asset_id
    return item


@router.post("")
def export_entries(
    payload: ExportRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    start, end = _range(payload)
    entries = list(
        db.scalars(
            select(DailyEntry)
            .where(
                DailyEntry.user_id == user.id,
                DailyEntry.entry_date >= start,
                DailyEntry.entry_date <= end,
            )
            .options(
                selectinload(DailyEntry.tags),
                selectinload(DailyEntry.photos),
                selectinload(DailyEntry.records),
            )
            .order_by(DailyEntry.entry_date.asc())
        ).unique()
    )

    fmt = (payload.format or "json").lower()
    if fmt == "json":
        data = {
            "exportedAt": now_shanghai().strftime("%Y-%m-%d %H:%M:%S"),
            "owner": user.userid,
            "entries": [
                {
                    "entryDate": entry.entry_date.isoformat(),
                    "note": entry.note,
                    "mood": entry.mood,
                    "tags": [tag.name for tag in entry.tags],
                    "photos": [
                        _photo_json(photo, payload.include_captions, payload.include_asset_ids)
                        for photo in active_photos(list(entry.photos))
                    ],
                    "records": [
                        {
                            "id": str(record.id),
                            "category": record.category,
                            "subType": record.sub_type,
                            "title": record.title,
                            "amount": float(record.amount) if record.amount is not None else None,
                            "unit": record.unit,
                            "note": record.note,
                            "extra": record.extra or {},
                        }
                        for record in sorted(
                            entry.records, key=lambda item: (item.sort_no or 0, item.id)
                        )
                    ],
                }
                for entry in entries
            ],
        }
        content = json.dumps(data, ensure_ascii=False, indent=2)
        mime = "application/json"
        filename = f"每日记录-{start.isoformat()}-{end.isoformat()}.json"
    elif fmt in ("markdown", "md"):
        lines = ["# 每日记录", ""]
        for entry in entries:
            lines.append(f"## {entry.entry_date.isoformat()}")
            lines.append("")
            if entry.mood:
                lines.append(f"- 情绪：{entry.mood}")
            if entry.tags:
                lines.append(f"- 标签：{'、'.join(tag.name for tag in entry.tags)}")
            if entry.mood or entry.tags:
                lines.append("")
            if entry.note:
                lines.append(entry.note)
                lines.append("")
            for record in sorted(entry.records, key=lambda item: (item.sort_no or 0, item.id)):
                if record.category == "OVERTIME":
                    text = f"加班 {float(record.amount or 0):g} 天"
                elif record.category == "COMP_LEAVE":
                    text = f"调休 {float(record.amount or 0):g} 天"
                else:
                    text = f"{record.sub_type or '影视'}《{record.title or ''}》"
                rating = (record.extra or {}).get("rating")
                if rating:
                    text += f" {rating} 星"
                if record.note:
                    text += f"：{record.note}"
                lines.append(f"- {text}")
            if entry.records:
                lines.append("")
            for photo in active_photos(list(entry.photos)):
                caption = photo.media_type
                if payload.include_captions and photo.caption:
                    caption = photo.caption
                time_note = "，时间未知" if photo.time_unknown else ""
                lines.append(f"- {caption}（{photo.media_type}{time_note}）")
            lines.append("")
        content = "\n".join(lines)
        mime = "text/markdown"
        filename = f"每日记录-{start.isoformat()}-{end.isoformat()}.md"
    else:
        raise ApiError(codes.BAD_REQUEST, "仅支持 json 或 markdown 格式")

    return ok(
        {
            "format": fmt,
            "filename": filename,
            "mimeType": mime,
            "count": len(entries),
            "content": content,
        }
    )
