from pydantic import Field

from .common import CamelModel


class PersonListRequest(CamelModel):
    """人物列表无需筛选，保留空请求体以统一 POST 契约。"""


class PersonEntriesRequest(CamelModel):
    person_id: str
    limit: int = 200


class PersonRenameRequest(CamelModel):
    person_id: str
    name: str = Field(min_length=1, max_length=64)


class PersonSyncRequest(CamelModel):
    pass
