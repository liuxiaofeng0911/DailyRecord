from datetime import date

from .common import CamelModel


class EventListRequest(CamelModel):
    start: date
    end: date
    # 重新归纳：清掉本范围内的事件名缓存再生成
    refresh: bool = False
