"""事件聚合接口：按时间/地点聚类，由 LLM 归纳事件名。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..schemas.event import EventListRequest
from ..services import event_service

router = APIRouter(
    prefix="/event",
    tags=["event"],
    dependencies=[Depends(xss_guard), Depends(get_current_user)],
)


@router.post("/list")
def list_events(
    payload: EventListRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    if (payload.end - payload.start).days > 366:
        raise ApiError(codes.BAD_REQUEST, "事件范围最多一年")
    return ok(
        event_service.list_events(
            db, user.id, payload.start, payload.end, refresh=payload.refresh
        )
    )
