from pydantic import Field

from .common import CamelModel, DateTimeStr, StrId


class RegisterRequest(CamelModel):
    userid: str = Field(min_length=2, max_length=32)
    username: str = Field(min_length=1, max_length=64)
    email: str = Field(max_length=255)
    password: str
    confirm_password: str
    invite_code: str = ""


class LoginRequest(CamelModel):
    identifier: str = Field(min_length=1, max_length=255)
    password: str
    remember_me: bool = False


class ChangePasswordRequest(CamelModel):
    old_password: str
    new_password: str
    confirm_password: str


class SessionRevokeRequest(CamelModel):
    id: StrId


class UserInfo(CamelModel):
    id: StrId
    userid: str
    username: str
    email: str | None = None
    user_type: str = "1"
    role_code: str = "MEMBER"
    create_time: DateTimeStr | None = None
    ai_caption_enabled: bool = True


class LoginData(CamelModel):
    """登录/注册结果：Token 只写 HttpOnly Cookie，响应体不再下发。"""

    user_info: UserInfo


class SessionOut(CamelModel):
    id: StrId
    user_agent: str | None = None
    ip: str | None = None
    created_at: DateTimeStr
    last_seen_at: DateTimeStr
    expires_at: DateTimeStr
    current: bool = False


class SiteSettings(CamelModel):
    upload_max_mb: int = 200
    trash_keep_days: int = 30
    ai_enabled: bool = False
    # pgvector + AI 可用时前端才展示「语义检索」开关
    semantic_enabled: bool = False
    # 地图「按范围找照片」的默认半径（公里），所有者可在系统设置修改
    map_radius_km: int = 5


class MeData(CamelModel):
    user_info: UserInfo
    switches: dict[str, str] = Field(default_factory=dict)
    menus: list[dict] = Field(default_factory=list)
    settings: SiteSettings = Field(default_factory=SiteSettings)


class AiCaptionRequest(CamelModel):
    enabled: bool
