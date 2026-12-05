"""地图视图接口：按坐标聚合打点、按半径找照片，以及同源瓦片代理。

地图只展示当前用户自己的照片：坐标属于敏感字段，不跨用户、不随共享下发。
"""

import logging
import math
from datetime import date, datetime, time

import httpx
from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..config import settings
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..models import DailyEntry, Photo
from ..schemas.entry import PhotoOut
from ..schemas.map import MapNearbyRequest, MapPointsRequest, MapUnlocatedRequest
from ..services import site_config

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/map",
    tags=["map"],
    dependencies=[Depends(xss_guard), Depends(get_current_user)],
)

MAX_POINTS = 2000
MAX_NEARBY_PHOTOS = 300
MAX_UNLOCATED_PHOTOS = 1000
EARTH_RADIUS_KM = 6371.0
TILE_HEADERS = {"User-Agent": "DailyRecord/1.0 (self-hosted personal diary)"}


def _date_bounds(start: date | None, end: date | None) -> tuple[datetime, datetime] | None:
    if start is None and end is None:
        return None
    if start is not None and end is not None and start > end:
        raise ApiError(codes.BAD_REQUEST, "开始日期不能晚于结束日期")
    lower = datetime.combine(start, time.min) if start else datetime(1970, 1, 1)
    upper = datetime.combine(end, time.max) if end else datetime(9999, 12, 31)
    return lower, upper


def _distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine：个人数据量级直接 Python 计算，避免依赖数据库扩展。"""
    rad = math.radians
    dlat = rad(lat2 - lat1)
    dlng = rad(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(dlng / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _photo_date(photo: Photo) -> date:
    return photo.taken_at.date() if photo.taken_at else photo.insert_time.date()


def _coord_type() -> str:
    value = (settings.map_tile_crs or "gcj02").strip().lower()
    return value if value in {"gcj02", "wgs84"} else "gcj02"


@router.post("/config")
def map_config(db: Session = Depends(get_db)):
    return ok(
        {
            "tileUrl": "/api/map/tile/{z}/{x}/{y}",
            "attribution": settings.map_tile_attribution,
            "defaultRadiusKm": site_config.map_radius_km(db),
            "maxRadiusKm": site_config.MAP_RADIUS_LIMIT,
            "tileEnabled": bool(settings.map_tile_url),
            # 前端据此在 WGS-84 数据与 GCJ-02 瓦片之间转换，避免国内地图偏移
            "coordType": _coord_type(),
        }
    )


@router.post("/points")
def map_points(
    payload: MapPointsRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """按「日期 + 城市/近似坐标」聚合，减少重叠圆点；每个点可直达当天。"""
    bounds = _date_bounds(payload.start, payload.end)
    stmt = select(Photo).where(
        Photo.user_id == user.id,
        Photo.deleted_at.is_(None),
        Photo.latitude.is_not(None),
        Photo.longitude.is_not(None),
    )
    if bounds:
        stmt = stmt.where(
            Photo.taken_at.is_not(None),
            Photo.taken_at >= bounds[0],
            Photo.taken_at <= bounds[1],
        )
    rows = list(
        db.scalars(stmt.order_by(Photo.taken_at.desc().nullslast()).limit(MAX_POINTS * 4)).all()
    )

    groups: dict[tuple[date, str], dict] = {}
    for photo in rows:
        lat = float(photo.latitude)
        lng = float(photo.longitude)
        day = _photo_date(photo)
        key = (day, photo.city or f"{round(lat, 2)},{round(lng, 2)}")
        item = groups.get(key)
        if item is None:
            item = {
                "date": day.isoformat(),
                "entryId": str(photo.entry_id) if photo.entry_id else None,
                "city": photo.city or "",
                "place": photo.place or "",
                "latitude": lat,
                "longitude": lng,
                "photoCount": 0,
                "coverPhotoId": str(photo.id),
                "photoIds": [],
                "_lat_sum": 0.0,
                "_lng_sum": 0.0,
            }
            groups[key] = item
        item["photoCount"] += 1
        item["_lat_sum"] += lat
        item["_lng_sum"] += lng
        if item["entryId"] is None and photo.entry_id:
            item["entryId"] = str(photo.entry_id)
        if photo.is_cover:
            item["coverPhotoId"] = str(photo.id)
        if len(item["photoIds"]) < 8:
            item["photoIds"].append(str(photo.id))

    points = []
    for item in groups.values():
        count = item.pop("photoCount")
        lat_sum = item.pop("_lat_sum")
        lng_sum = item.pop("_lng_sum")
        item["photoCount"] = count
        item["latitude"] = round(lat_sum / count, 6)
        item["longitude"] = round(lng_sum / count, 6)
        points.append(item)
    points.sort(key=lambda item: (item["date"], item["photoCount"]), reverse=True)
    points = points[:MAX_POINTS]

    unlocated = int(
        db.scalar(
            select(func.count())
            .select_from(Photo)
            .where(
                Photo.user_id == user.id,
                Photo.deleted_at.is_(None),
                (Photo.latitude.is_(None)) | (Photo.longitude.is_(None)),
            )
        )
        or 0
    )
    bounds_data = None
    if points:
        latitudes = [item["latitude"] for item in points]
        longitudes = [item["longitude"] for item in points]
        bounds_data = {
            "minLat": min(latitudes),
            "maxLat": max(latitudes),
            "minLng": min(longitudes),
            "maxLng": max(longitudes),
        }
    return ok(
        {
            "points": points,
            "bounds": bounds_data,
            "unlocated": unlocated,
            "totalPhotoCount": sum(item["photoCount"] for item in points),
        }
    )


@router.post("/unlocated")
def map_unlocated(
    payload: MapUnlocatedRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """按日期分组返回没有坐标的本人照片，便于找出并重新上传带定位的原图。"""
    limit = min(max(payload.limit, 1), MAX_UNLOCATED_PHOTOS)
    bounds = _date_bounds(payload.start, payload.end)
    missing = (Photo.latitude.is_(None)) | (Photo.longitude.is_(None))
    stmt = select(Photo).where(
        Photo.user_id == user.id,
        Photo.deleted_at.is_(None),
        missing,
    )
    if bounds:
        stmt = stmt.where(
            Photo.taken_at.is_not(None),
            Photo.taken_at >= bounds[0],
            Photo.taken_at <= bounds[1],
        )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(Photo.taken_at.desc().nullslast(), Photo.id.desc()).limit(limit)
        ).all()
    )
    groups: dict[date, dict] = {}
    for photo in rows:
        day = _photo_date(photo)
        group = groups.setdefault(day, {"date": day.isoformat(), "count": 0, "photos": []})
        group["count"] += 1
        group["photos"].append(
            {
                "id": str(photo.id),
                "mediaType": photo.media_type,
                "takenAt": photo.taken_at.strftime("%Y-%m-%d %H:%M:%S")
                if photo.taken_at
                else None,
                "timeUnknown": bool(photo.time_unknown),
                "city": photo.city or "",
                "place": photo.place or "",
                "caption": (photo.caption or "")[:120],
            }
        )
    items = sorted(groups.values(), key=lambda item: item["date"], reverse=True)
    return ok(
        {
            "total": total,
            "returned": len(rows),
            "truncated": total > len(rows),
            "groups": items,
        }
    )


@router.post("/nearby")
def map_nearby(
    payload: MapNearbyRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    """按选中点与半径找照片：先做经纬度包围盒过滤，再算精确球面距离。"""
    radius = min(float(payload.radius_km), float(site_config.MAP_RADIUS_LIMIT))
    lat = float(payload.latitude)
    lng = float(payload.longitude)
    lat_delta = radius / 111.0
    lng_delta = radius / max(0.01, 111.0 * math.cos(math.radians(lat)))

    bounds = _date_bounds(payload.start, payload.end)
    stmt = select(Photo, DailyEntry.note).outerjoin(
        DailyEntry, DailyEntry.id == Photo.entry_id
    ).where(
        Photo.user_id == user.id,
        Photo.deleted_at.is_(None),
        Photo.latitude.is_not(None),
        Photo.longitude.is_not(None),
        Photo.latitude >= lat - lat_delta,
        Photo.latitude <= lat + lat_delta,
        Photo.longitude >= lng - lng_delta,
        Photo.longitude <= lng + lng_delta,
    )
    if bounds:
        stmt = stmt.where(
            Photo.taken_at.is_not(None),
            Photo.taken_at >= bounds[0],
            Photo.taken_at <= bounds[1],
        )

    hits: list[tuple[float, Photo, str]] = []
    for photo, note in db.execute(stmt).all():
        distance = _distance_km(lat, lng, float(photo.latitude), float(photo.longitude))
        if distance <= radius:
            hits.append((distance, photo, note or ""))
    hits.sort(key=lambda item: item[0])
    hits = hits[:MAX_NEARBY_PHOTOS]

    days: dict[date, dict] = {}
    for distance, photo, note in hits:
        day = _photo_date(photo)
        group = days.setdefault(
            day,
            {
                "date": day.isoformat(),
                "entryId": str(photo.entry_id) if photo.entry_id else None,
                "note": note,
                "city": photo.city or "",
                "nearestKm": round(distance, 2),
                "photos": [],
            },
        )
        if group["entryId"] is None and photo.entry_id:
            group["entryId"] = str(photo.entry_id)
        group["nearestKm"] = min(group["nearestKm"], round(distance, 2))
        if len(group["photos"]) < 12:
            group["photos"].append(PhotoOut.model_validate(photo))

    items = sorted(days.values(), key=lambda item: (item["nearestKm"], item["date"]))
    return ok(
        {
            "days": items,
            "photoCount": len(hits),
            "radiusKm": radius,
            "center": {"latitude": lat, "longitude": lng},
        }
    )


@router.get("/tile/{z}/{x}/{y}")
async def map_tile(z: int, x: int, y: int):
    """同源瓦片代理：不把外部瓦片域名写进 CSP，离线部署可换成本地瓦片服务。"""
    if not settings.map_tile_url:
        return Response(status_code=404)
    if z < 0 or z > 19 or x < 0 or y < 0 or x >= 2**z or y >= 2**z:
        return Response(status_code=404)
    url = settings.map_tile_url
    subdomains = (settings.map_tile_subdomains or "a").strip() or "a"
    if "{s}" in url:
        url = url.replace("{s}", subdomains[(x + y) % len(subdomains)])
    try:
        url = url.format(z=z, x=x, y=y)
    except (KeyError, IndexError, ValueError):
        logger.warning("地图瓦片地址模板不正确: %s", settings.map_tile_url)
        return Response(status_code=404)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0), trust_env=False
        ) as client:
            response = await client.get(url, headers=TILE_HEADERS)
    except httpx.HTTPError as exc:
        logger.info("地图瓦片获取失败: %s", exc)
        return Response(status_code=404)
    if response.status_code >= 400:
        return Response(status_code=404)
    content_type = response.headers.get("content-type", "image/png")
    if not content_type.startswith("image/"):
        return Response(status_code=404)
    return Response(
        content=response.content,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=604800"},
    )
