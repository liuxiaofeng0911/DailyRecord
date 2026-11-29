"""人物视图接口：人物名单、按人回看、改名与同步。

照片库不可用时降级为本地已同步的人物与关联，不影响日记与照片本身。
"""

import logging

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..common import codes
from ..common.exceptions import ApiError
from ..common.result import ok
from ..common.xss import guard as xss_guard
from ..db import get_db
from ..deps import UserContext, get_current_user
from ..models import ComUser
from ..schemas.person import PersonEntriesRequest, PersonRenameRequest
from ..services import credential_service, person_service
from ..services.immich import ImmichClient, ImmichError

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/person",
    tags=["person"],
    dependencies=[Depends(xss_guard), Depends(get_current_user)],
)


async def _prepare(db: Session, user: UserContext) -> ImmichClient | None:
    if not settings.immich_url:
        return None
    entity = db.get(ComUser, user.id)
    if entity is not None:
        await credential_service.ensure_credential(db, entity)
    return credential_service.user_client(db, user.id)


def _person_id(value: str) -> str:
    person_id = (value or "").strip()
    if not person_id or len(person_id) > 64:
        raise ApiError(codes.BAD_REQUEST, "人物 ID 不正确")
    return person_id


def _payload(db: Session, user_id: int, **extra) -> dict:
    data = person_service.list_persons(db, user_id)
    data.update(extra)
    return data


@router.post("/list")
async def person_list(
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    client = await _prepare(db, user)
    if client is None:
        return ok(_payload(db, user.id, available=False, message="照片库未接入，暂不能读取人脸"))
    try:
        await person_service.sync_people_only(db, client, user.id)
        return ok(_payload(db, user.id, available=True, message=""))
    except ImmichError as exc:
        message = str(exc)
        if "person.read" in message or "403" in message:
            message = "照片库凭据缺少人脸读取权限，点「同步人脸」会自动重新授权"
        return ok(_payload(db, user.id, available=True, message=message, needsRefresh=True))


@router.post("/sync")
async def person_sync(
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    client = await _prepare(db, user)
    if client is None:
        raise ApiError(codes.IMMICH_NOT_BOUND, "照片库未接入，无法同步人脸")
    try:
        result = await person_service.sync(db, client, user.id)
    except ImmichError as exc:
        if "403" not in str(exc):
            raise ApiError(codes.IMMICH_UNAVAILABLE, f"同步人脸失败：{exc}") from exc
        # 老账号的 API Key 不含 person.read：重新签发后重试一次
        entity = db.get(ComUser, user.id)
        if entity is None:
            raise ApiError(codes.NOT_FOUND, "用户不存在") from exc
        refreshed = await credential_service.refresh_api_key(db, entity)
        client = credential_service.user_client(db, user.id)
        if refreshed is None or client is None:
            raise ApiError(codes.IMMICH_NOT_BOUND, "照片库凭据刷新失败，请稍后重试") from exc
        try:
            result = await person_service.sync(db, client, user.id)
        except ImmichError as retry_exc:
            raise ApiError(codes.IMMICH_UNAVAILABLE, f"同步人脸失败：{retry_exc}") from retry_exc
    return ok(_payload(db, user.id, available=True, message="", sync=result))


@router.post("/entries")
def person_entries(
    payload: PersonEntriesRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    person_id = _person_id(payload.person_id)
    limit = min(max(int(payload.limit or 200), 1), person_service.MAX_DAY_PHOTOS)
    return ok(person_service.person_entries(db, user.id, person_id, limit))


@router.post("/rename")
async def person_rename(
    payload: PersonRenameRequest,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    person_id = _person_id(payload.person_id)
    name = payload.name.strip()
    if not name:
        raise ApiError(codes.BAD_REQUEST, "人名不能为空")
    client = await _prepare(db, user)
    result = await person_service.rename(db, client, user.id, person_id, name)
    return ok(result)


@router.get("/thumbnail/{person_id}")
async def person_thumbnail(
    person_id: str,
    db: Session = Depends(get_db),
    user: UserContext = Depends(get_current_user),
):
    if not person_id or len(person_id) > 64:
        return JSONResponse(status_code=404, content={"code": 404, "message": "人物不存在"})
    client = await _prepare(db, user)
    if client is None:
        return JSONResponse(status_code=404, content={"code": 404, "message": "人物不存在"})
    try:
        content, mime = await client.person_thumbnail(person_id)
    except ImmichError:
        return JSONResponse(status_code=404, content={"code": 404, "message": "人物头像不存在"})
    return Response(
        content=content,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=3600"},
    )
