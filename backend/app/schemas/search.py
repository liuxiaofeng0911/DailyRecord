from datetime import date

from .common import CamelModel


class SearchRequest(CamelModel):
    """搜索页请求：关键词 + 结构化筛选，分页返回按日卡片。"""

    keyword: str = ""
    start: date | None = None
    end: date | None = None
    mood: str | None = None
    tag: str | None = None
    city: str | None = None
    page: dict | None = None
    page_number: int | None = None
    page_size: int | None = None
