"""周/月/年回顾接口：按周期生成并缓存摘要。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..schemas.summary import SummaryGetRequest
from ..services import summary_service

router = APIRouter(
    prefix="/summary",
    tags=["summary"],
    dependencies=[Depends(xss_guard), Depends(get_current_user)],
)


@router.post("/get")
def get_summary(
    payload: SummaryGetRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    if payload.anchor.year < 1970 or payload.anchor.year > 2200:
        raise ApiError(codes.BAD_REQUEST, "日期超出范围")
    return ok(
        summary_service.get_summary(
            db,
            user.id,
            payload.period_type,
            payload.anchor,
            refresh=payload.refresh,
        )
    )
