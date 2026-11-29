from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..common import codes
from ..common.exceptions import ApiError
from ..common.page import MAX_PAGE_SIZE, page_payload
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db, vector_supported
from ..deps import UserContext, get_current_user
from ..routers.entry import _serialize
from ..schemas.search import SearchRequest
from ..services import embedding, site_config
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
    result = search_entries(
        db,
        user.id,
        keyword=payload.keyword,
        start=payload.start,
        end=payload.end,
        mood=payload.mood,
        tag=payload.tag,
        city=payload.city,
        semantic=payload.semantic,
        page_number=page_number,
        page_size=page_size,
    )
    data = page_payload(
        [_serialize(row) for row in result.rows], result.total, page_number, page_size
    )
    data["meta"] = {"mode": result.mode, "message": result.message, **result.extra}
    return ok(data)


@router.post("/search/embedding/status")
def embedding_status(
    db: Session = Depends(get_db), user: UserContext = Depends(get_current_user)
):
    return ok(embedding.status(db, user.id))


@router.post("/search/embedding/rebuild")
def embedding_rebuild(
    db: Session = Depends(get_db), user: UserContext = Depends(get_current_user)
):
    """把当前账号的记录重新排队做向量化；结果异步写入。"""
    if not vector_supported():
        raise ApiError(
            codes.BAD_REQUEST,
            "当前数据库未启用向量索引（需要 pgvector 扩展与 entry_embedding 表，按部署文档重建库后生效）",
        )
    if not site_config.ai_enabled(db):
        raise ApiError(codes.AI_DISABLED, "AI 总开关未开启，无法调用向量模型")
    queued = embedding.rebuild(db, user.id)
    return ok({"queued": queued})
