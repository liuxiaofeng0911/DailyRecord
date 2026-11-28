from datetime import date

from .common import CamelModel


class CalendarRequest(CamelModel):
    year: int | None = None
    start: date | None = None
    end: date | None = None


class ExportRequest(CamelModel):
    format: str = "json"
    start: date | None = None
    end: date | None = None
