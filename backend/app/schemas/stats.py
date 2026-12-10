from datetime import date

from .common import CamelModel


class CalendarRequest(CamelModel):
    year: int | None = None
    start: date | None = None
    end: date | None = None


class CategoryStatsRequest(CalendarRequest):
    category: str


class ExportRequest(CamelModel):
    format: str = "json"
    start: date | None = None
    end: date | None = None
    # 脱敏：照片库资产 ID 默认不导出（可用于定位照片库内部文件）
    include_asset_ids: bool = False
    # 照片 AI 描述属于用户内容，默认保留，导出给他人时可关闭
    include_captions: bool = True
