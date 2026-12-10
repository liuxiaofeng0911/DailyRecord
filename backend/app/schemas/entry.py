from datetime import date

from pydantic import Field

from .common import CamelModel, DateStr, DateTimeStr, OptDateTimeStr, StrId


class TagOut(CamelModel):
    id: StrId
    name: str
    kind: str
    icon: str | None = None


class TagSuggestOut(CamelModel):
    id: StrId
    name: str
    uses: int = 0


class PhotoOut(CamelModel):
    id: StrId
    entry_id: StrId | None = None
    immich_asset_id: str | None = None
    storage_kind: str = "immich"
    media_type: str
    mime_type: str
    origin: str = "upload"
    taken_at: OptDateTimeStr = None
    # 只知日期、没有真实拍摄时间时为 true（taken_at 仅用于排序）
    time_unknown: bool = False
    caption: str = ""
    caption_source: str = "none"
    ai_state: str = "disabled"
    ai_keywords: list[str] = Field(default_factory=list)
    is_cover: bool = False
    city: str | None = None
    place: str | None = None
    geo_state: str = "none"
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None


class RecordItemIn(CamelModel):
    id: StrId | None = None
    category: str
    sub_type: str | None = None
    title: str | None = None
    amount: float | None = None
    unit: str | None = None
    note: str | None = None
    extra: dict = Field(default_factory=dict)
    sort_no: int = 0


class RecordItemOut(CamelModel):
    id: StrId
    category: str
    sub_type: str | None = None
    title: str | None = None
    amount: float | None = None
    unit: str = "d"
    note: str | None = None
    extra: dict = Field(default_factory=dict)
    sort_no: int = 0


class EntryOut(CamelModel):
    id: StrId
    entry_date: DateStr
    note: str
    mood: str | None = None
    tags: list[TagOut] = Field(default_factory=list)
    photos: list[PhotoOut] = Field(default_factory=list)
    records: list[RecordItemOut] = Field(default_factory=list)
    version: int
    update_time: DateTimeStr
    changed_fields: list[str] = Field(default_factory=list)


class EntryGetRequest(CamelModel):
    date: date
    entry_date: date | None = None


class EntrySaveRequest(CamelModel):
    entry_date: date
    note: str | None = None
    mood: str | None = None
    tags: list[str] | None = None
    photo_ids: list[StrId] | None = None
    cover_photo_id: StrId | None = None
    version: int | None = None
    records: list[RecordItemIn] | None = None


class EntryDraftOut(CamelModel):
    draft: str
    photo_count: int = 0


class EntryDeleteRequest(CamelModel):
    entry_date: date


class EntryHistoryRequest(CamelModel):
    entry_date: date
    page: dict | None = None
    page_number: int | None = None
    page_size: int | None = None


class TagSaveRequest(CamelModel):
    id: StrId
    name: str | None = None
    icon: str | None = None


class EntryListRequest(CamelModel):
    page: dict | None = None
    wheres: list[dict] = Field(default_factory=list)
    order_bys: list[dict] = Field(default_factory=list, alias="orderBys")
    page_number: int | None = None
    page_size: int | None = None
