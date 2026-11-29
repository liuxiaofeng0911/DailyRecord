from datetime import date

from pydantic import Field

from .common import CamelModel


class MapPointsRequest(CamelModel):
    start: date | None = None
    end: date | None = None


class MapNearbyRequest(CamelModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=5, gt=0, le=100)
    start: date | None = None
    end: date | None = None
