from datetime import date
from typing import Literal

from .common import CamelModel

PeriodType = Literal["week", "month", "year"]


class SummaryGetRequest(CamelModel):
    period_type: PeriodType
    # 周期内的任意一天，后端换算成该周期的起止日期（周从周一开始）
    anchor: date
    # 重新生成：忽略已有缓存
    refresh: bool = False
