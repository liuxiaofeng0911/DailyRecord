from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError
from ..common.page import MAX_PAGE_SIZE, page_payload
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..routers.entry import _serialize
from ..schemas.search import SearchRequest
from ..services.search_service import search_entries

router = APIRouter(tags=["search"], dependencies=[Depends(xss_guard), Depends(get_current_user)])


def _parse_page(payload: SearchRequest) -> tuple[int, int]:
    page_data = payload.page or {}
    raw_number = page_data.get("pageNumber") or payload.page_number or 1
    raw_size = page_data.get("pageSize") or payload.page_size or 20
    try:
        number = max(int(raw_number), 1)
        size = min(max(int(raw_size), 1), MAX_PAGE_SIZE)
    except (TypeError, ValueError):
        raise ApiError(codes.BAD_REQUEST, "分页参数不正确") from None
    return number, size


@router.post("/search")
def search(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    page_number, page_size = _parse_page(payload)
    rows, total = search_entries(
        db,
        user.id,
        keyword=payload.keyword,
        start=payload.start,
        end=payload.end,
        mood=payload.mood,
        tag=payload.tag,
        city=payload.city,
        page_number=page_number,
        page_size=page_size,
    )
    return ok(page_payload([_serialize(row) for row in rows], total, page_number, page_size))
