"""上传文件校验与存储。

优先存 Immich；未配置 Immich 时退化为本地目录（开发/单机模式）。
文件名一律 UUID 重命名，扩展名白名单，防止路径穿越。
"""

import io
import logging
import math
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

try:  # iPhone 的 HEIC/HEIF 需要额外解码器；缺失时仍支持其他格式
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover - 依赖可选
    pass

from ..common import codes
from ..common.exceptions import ApiError
from ..config import settings
from ..models import Photo
from .immich import ImmichClient, ImmichError
from .timeutil import now_shanghai

logger = logging.getLogger(__name__)

# 浏览器可直接展示的格式：原样存储
IMAGE_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "MPO": ("jpg", "image/jpeg"),  # 手机多帧 JPEG（微信/iPhone 常见）
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
    "GIF": ("gif", "image/gif"),
    "BMP": ("bmp", "image/bmp"),
    "TIFF": ("tiff", "image/tiff"),
}
# 浏览器兼容性差或无法直接展示的格式（HEIF/HEIC/AVIF 等）统一转 JPEG
VIDEO_TYPES = {
    "video/mp4": "mp4",
    "video/quicktime": "mov",
    "video/webm": "webm",
    "video/x-matroska": "mkv",
    "video/x-msvideo": "avi",
    "video/x-m4v": "m4v",
    "video/mp4v-es": "m4v",
    "video/3gpp": "3gp",
    "video/mpeg": "mpeg",
    "video/mp2t": "ts",
    "video/hevc": "hevc",
}
VIDEO_EXTS = {
    "mp4": "video/mp4",
    "m4v": "video/x-m4v",
    "mov": "video/quicktime",
    "webm": "video/webm",
    "mkv": "video/x-matroska",
    "avi": "video/x-msvideo",
    "3gp": "video/3gpp",
    "mpg": "video/mpeg",
    "mpeg": "video/mpeg",
    "ts": "video/mp2t",
    "hevc": "video/hevc",
}
CHUNK = 1024 * 1024
# 本地图片预览最长边，避免手机端网格加载数 MB 原图
PREVIEW_MAX_EDGE = 1280
# EXIF 拍摄时间：DateTimeOriginal / DateTimeDigitized / DateTime
EXIF_DATE_TAGS = (36867, 36868, 306)
EXIF_DATE_RE = re.compile(r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})")
# EXIF GPS IFD：华为等 Android 机型把拍摄坐标写在标准 GPS 标签里
GPS_IFD_TAG = 34853
GPS_LATITUDE_REF_TAG = 1
GPS_LATITUDE_TAG = 2
GPS_LONGITUDE_REF_TAG = 3
GPS_LONGITUDE_TAG = 4


def _parse_exif_datetime(text: str) -> datetime | None:
    match = EXIF_DATE_RE.match((text or "").strip())
    if match is None:
        return None
    try:
        value = datetime(*(int(part) for part in match.groups()))
    except ValueError:
        return None
    # 明显不合理的年份（未设置时间、设备时钟错乱）不当作拍摄时间，交给人工归日
    if value.year < 1970 or value > now_shanghai() + timedelta(days=1):
        return None
    return value


def exif_taken_at(content: bytes) -> datetime | None:
    """读取图片 EXIF 拍摄时间，回填旧照片时用来自动归到拍摄当天。"""
    try:
        with Image.open(io.BytesIO(content)) as image:
            exif = image.getexif()
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    for tag in EXIF_DATE_TAGS:
        raw = exif.get(tag)
        if not raw:
            continue
        text = raw.decode("ascii", "ignore") if isinstance(raw, bytes) else str(raw)
        parsed = _parse_exif_datetime(text)
        if parsed is not None:
            return parsed
    return None


def _exif_number(value) -> float | None:
    """把 EXIF 的 IFDRational / 分数 / 普通数字统一转成 float。"""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return number if math.isfinite(number) else None


def _exif_degrees(raw, ref) -> float | None:
    """把 GPS 坐标换成十进制度，兼容「度/分/秒」三元组与直接存十进制度。"""
    if raw is None:
        return None
    parts = raw if isinstance(raw, (tuple, list)) else (raw,)
    values = [value for value in (_exif_number(part) for part in parts) if value is not None]
    if not values:
        return None
    if len(values) >= 3:
        degrees = values[0] + values[1] / 60 + values[2] / 3600
    elif len(values) == 2:
        degrees = values[0] + values[1] / 60
    else:
        degrees = values[0]
    text = ref.decode("ascii", "ignore") if isinstance(ref, (bytes, bytearray)) else str(ref or "")
    if "S" in text.upper() or "W" in text.upper():
        degrees = -degrees
    return degrees


def exif_location(content: bytes) -> dict | None:
    """读取图片 EXIF 的 GPS 坐标；没有有效坐标时返回 None。

    华为/小米等 Android 照片通常把坐标写在标准 GPS IFD（34853），
    部分设备只写十进制度而非度分秒三元组，这里一并兼容。
    """
    try:
        with Image.open(io.BytesIO(content)) as image:
            exif = image.getexif()
            gps = exif.get_ifd(GPS_IFD_TAG) if exif else {}
    except (AttributeError, KeyError, TypeError, UnidentifiedImageError, OSError, ValueError):
        return None
    if not gps:
        return None
    latitude = _exif_degrees(gps.get(GPS_LATITUDE_TAG), gps.get(GPS_LATITUDE_REF_TAG))
    longitude = _exif_degrees(gps.get(GPS_LONGITUDE_TAG), gps.get(GPS_LONGITUDE_REF_TAG))
    if latitude is None or longitude is None:
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    # 0,0 基本是「未定位」的占位值，不当作真实地点
    if abs(latitude) < 1e-6 and abs(longitude) < 1e-6:
        return None
    return {
        "latitude": Decimal(str(latitude)).quantize(Decimal("0.000001")),
        "longitude": Decimal(str(longitude)).quantize(Decimal("0.000001")),
    }


def _geo_payload(
    *,
    city: str | None = None,
    place: str | None = None,
    latitude: Decimal | None = None,
    longitude: Decimal | None = None,
) -> dict:
    has_geo = bool(city) or (latitude is not None and longitude is not None)
    return {
        "city": city or None,
        "place": place or None,
        "latitude": latitude,
        "longitude": longitude,
        "geo_state": "ok" if has_geo else "none",
    }


def max_bytes(limit_mb: int | None = None) -> int:
    return int(limit_mb or settings.max_upload_mb) * 1024 * 1024


async def read_upload(upload: UploadFile, limit_mb: int | None = None) -> bytes:
    buffer = io.BytesIO()
    total = 0
    limit = int(limit_mb or settings.max_upload_mb)
    while True:
        chunk = await upload.read(CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes(limit):
            raise ApiError(codes.BAD_REQUEST, f"文件超过 {limit}MB 限制")
        buffer.write(chunk)
    return buffer.getvalue()


def _file_ext(filename: str) -> str:
    name = (filename or "").strip().lower()
    if "." not in name:
        return ""
    return name.rsplit(".", 1)[-1]


def _is_video(subtype: str, ext: str) -> bool:
    if subtype in VIDEO_TYPES:
        return True
    if subtype.startswith("video/"):
        return True
    # 手机/微信常见：content-type 缺失或为 application/octet-stream，只能靠扩展名
    return ext in VIDEO_EXTS and (not subtype or subtype == "application/octet-stream")


def _video_info(subtype: str, ext: str) -> dict:
    if subtype in VIDEO_TYPES:
        video_ext = VIDEO_TYPES[subtype]
    else:
        video_ext = ext if ext in VIDEO_EXTS else "mp4"
    mime = VIDEO_EXTS.get(video_ext) or (subtype if subtype.startswith("video/") else "video/mp4")
    return {
        "media_type": "VIDEO",
        "mime_type": mime,
        "ext": video_ext,
        "width": None,
        "height": None,
        "duration_ms": None,
    }


def _convert_to_jpeg(content: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(content)) as image:
            image.load()
            # 手机拍摄的照片方向记录在 EXIF 中，转换时必须先摆正，否则会横倒
            frame = ImageOps.exif_transpose(image)
            # exif_transpose 已移除方向标记，但保留 GPS/拍摄时间等其余元数据
            try:
                exif = frame.getexif()
                exif_bytes = exif.tobytes() if exif else None
            except (AttributeError, KeyError, OSError, TypeError, ValueError):
                exif_bytes = None
            if frame.mode not in ("RGB", "L"):
                frame = frame.convert("RGB")
            buffer = io.BytesIO()
            options = {"format": "JPEG", "quality": 92}
            if exif_bytes:
                options["exif"] = exif_bytes
            frame.save(buffer, **options)
            return buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ApiError(codes.BAD_REQUEST, "图片解码失败，请换一张图片") from exc


def inspect_media(filename: str, content: bytes, content_type: str) -> dict:
    if not content:
        raise ApiError(codes.BAD_REQUEST, f"{filename} 内容为空")
    subtype = (content_type or "").split(";")[0].strip().lower()
    ext = _file_ext(filename)

    if _is_video(subtype, ext):
        return {**_video_info(subtype, ext), "content": content}

    try:
        with Image.open(io.BytesIO(content)) as image:
            image.verify()
        with Image.open(io.BytesIO(content)) as image:
            image_format = (image.format or "").upper()
            width, height = image.size
            try:
                orientation = image.getexif().get(274, 1)
            except (AttributeError, OSError, ValueError):
                orientation = 1
        # EXIF 方向为 90/270 度时，实际显示尺寸需要交换宽高
        if orientation in (5, 6, 7, 8):
            width, height = height, width
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ApiError(
            codes.BAD_REQUEST,
            f"{filename} 不是有效的图片文件（支持 JPG/PNG/WebP/GIF/BMP/TIFF/HEIC/AVIF）",
        ) from exc

    if image_format in IMAGE_FORMATS:
        out_ext, mime = IMAGE_FORMATS[image_format]
        final_content = content
    else:
        # 未知但可解码的格式（含 HEIC/AVIF）统一转 JPEG，保证浏览器与 Immich 都能显示
        final_content = _convert_to_jpeg(content)
        out_ext, mime = "jpg", "image/jpeg"
        logger.info("图片格式 %s 已转换为 JPEG：%s", image_format or "unknown", filename)

    return {
        "media_type": "IMAGE",
        "mime_type": mime,
        "ext": out_ext,
        "width": width,
        "height": height,
        "duration_ms": None,
        "content": final_content,
    }


def _local_dir(user_id: int) -> Path:
    path = settings.uploads_dir / str(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def store(
    *,
    user_id: int,
    filename: str,
    content: bytes,
    content_type: str,
    client: ImmichClient | None = None,
    album_id: str = "",
    taken_at: datetime | None = None,
) -> dict:
    info = inspect_media(filename, content, content_type)
    payload = info.pop("content")
    # 原图 EXIF 的 GPS 是本地存储与照片库缺坐标时的共同兜底
    exif_geo = exif_location(content) or {}
    # 回填旧照片时传入 EXIF 拍摄时间，正常上传则用当前时间
    shot_at = taken_at or now_shanghai()
    if client is not None and client.configured:
        try:
            asset = await client.upload_asset(
                f"{uuid.uuid4().hex}.{info['ext']}",
                payload,
                info["mime_type"],
                shot_at,
                album_id=album_id,
            )
            latitude = asset.get("latitude")
            longitude = asset.get("longitude")
            if latitude is None or longitude is None:
                latitude = exif_geo.get("latitude")
                longitude = exif_geo.get("longitude")
            return {
                **info,
                "storage_kind": "immich",
                "immich_asset_id": asset["id"],
                "local_path": None,
                "taken_at": asset.get("taken_at") or shot_at,
                **_geo_payload(
                    city=asset.get("city"),
                    place=asset.get("place"),
                    latitude=latitude,
                    longitude=longitude,
                ),
            }
        except ImmichError as exc:
            logger.warning("Immich 上传失败，退化为本地存储: %s", exc)

    target = _local_dir(user_id) / f"{uuid.uuid4().hex}.{info['ext']}"
    target.write_bytes(payload)
    return {
        **info,
        "storage_kind": "local",
        "immich_asset_id": None,
        "local_path": str(target),
        "taken_at": shot_at,
        **_geo_payload(
            latitude=exif_geo.get("latitude"),
            longitude=exif_geo.get("longitude"),
        ),
    }


def _preview_file(photo: Photo) -> Path:
    return settings.data_dir / "previews" / str(photo.user_id) / f"{photo.id}.jpg"


def _local_preview(photo: Photo, source: Path) -> tuple[bytes, str]:
    cache = _preview_file(photo)
    if cache.exists():
        return cache.read_bytes(), "image/jpeg"
    try:
        with Image.open(source) as image:
            image.load()
            frame = ImageOps.exif_transpose(image)
            frame.thumbnail((PREVIEW_MAX_EDGE, PREVIEW_MAX_EDGE))
            if frame.mode not in ("RGB", "L"):
                frame = frame.convert("RGB")
            buffer = io.BytesIO()
            frame.save(buffer, format="JPEG", quality=82)
            data = buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        logger.warning("生成缩略图失败，退化为原图: %s", exc)
        return source.read_bytes(), photo.mime_type or "application/octet-stream"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return data, "image/jpeg"


async def read_bytes(
    photo: Photo, size: str = "preview", client: ImmichClient | None = None
) -> tuple[bytes, str]:
    if photo.storage_kind == "immich" and photo.immich_asset_id:
        if client is None or not client.configured:
            raise FileNotFoundError("照片库凭据不可用")
        if size == "original":
            return await client.original(photo.immich_asset_id)
        return await client.thumbnail(photo.immich_asset_id, size="preview")
    if not photo.local_path:
        raise FileNotFoundError("照片文件不存在")
    path = Path(photo.local_path)
    if not path.exists():
        raise FileNotFoundError("照片文件不存在")
    if size != "original" and photo.media_type == "IMAGE":
        return _local_preview(photo, path)
    return path.read_bytes(), photo.mime_type or "application/octet-stream"


def delete_local(photo: Photo) -> None:
    try:
        _preview_file(photo).unlink(missing_ok=True)
    except OSError as exc:  # pragma: no cover
        logger.warning("删除本地缩略图失败: %s", exc)
    if photo.storage_kind != "local" or not photo.local_path:
        return
    try:
        Path(photo.local_path).unlink(missing_ok=True)
    except OSError as exc:  # pragma: no cover
        logger.warning("删除本地照片失败: %s", exc)
