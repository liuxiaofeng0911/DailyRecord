from datetime import date

from pydantic import Field

from .common import CamelModel


class MapPointsRequest(CamelModel):
    start: date | None = None
    end: date | None = None


class MapUnlocatedRequest(CamelModel):
    """未定位照片：按日期分组返回，便于用户找出并重新上传带定位的原图。"""

    start: date | None = None
    end: date | None = None
    limit: int = Field(default=300, ge=1, le=1000)


class MapNearbyRequest(CamelModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=5, gt=0, le=100)
    start: date | None = None
    end: date | None = None
