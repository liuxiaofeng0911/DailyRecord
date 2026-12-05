from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 本地调试与 docker 共用仓库根目录的 .env（容器内不存在该文件，改用 compose 注入的环境变量）
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """全局配置，全部来自环境变量 / .env。"""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV), env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    env: str = "dev"
    log_level: str = "INFO"
    app_version: str = "1.0.0"

    database_url: str = "sqlite:///./data/diary.db"
    data_dir: Path = Path("./data")
    app_timezone: str = "Asia/Shanghai"
    # 开发/测试环境自动建表；生产由 alembic upgrade head 负责
    auto_create: bool = True

    jwt_secret: str = "dev-only-change-me-please-32bytes-minimum-secret"
    jwt_expire_minutes: int = 480
    jwt_refresh_threshold_minutes: int = 60
    session_max: int = 10

    rsa_private_key: str = ""
    rsa_public_key: str = ""
    rsa_private_key_path: str = ""
    rsa_public_key_path: str = ""

    argon2_memory_kib: int = 65536
    argon2_time_cost: int = 3
    argon2_parallelism: int = 2

    redis_url: str = ""

    immich_url: str = ""
    immich_api_key: str = ""
    immich_album_id: str = ""
    immich_write_description: bool = True
    immich_admin_api_key: str = ""
    immich_auto_provision: bool = True
    immich_provision_quota: int = 20
    credential_encryption_key: str = ""

    ai_enabled: bool = False
    ollama_url: str = "http://ollama:11434"
    ollama_vlm_model: str = "qwen3-vl:2b"
    # 文本模型：Today 页生成草稿使用，默认复用已拉取的视觉模型，避免再占一份显存
    ollama_text_model: str = "qwen3-vl:2b"
    # 天级语义索引：Ollama 向量模型与维度需与 pgvector 列维度一致
    ollama_embed_model: str = "bge-m3"
    embed_dim: int = 1024

    max_upload_mb: int = 200
    # 地图：瓦片由后端代理（同源，避免 CSP 与跨域问题）。默认高德，国内直连可用；可换 OSM/自建瓦片
    map_tile_url: str = (
        "https://webrd0{s}.is.autonavi.com/appmaptile"
        "?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}"
    )
    map_tile_subdomains: str = "1234"
    map_tile_attribution: str = "© 高德地图"
    # 瓦片坐标系：高德/腾讯等国内瓦片为 gcj02，OSM/自建瓦片通常为 wgs84
    map_tile_crs: str = "gcj02"
    map_radius_km: int = 5
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    photo_purge_enabled: bool = True
    photo_purge_hour: int = 3
    photo_purge_minute: int = 30

    @property
    def immich_enabled(self) -> bool:
        return bool(self.immich_url and (self.immich_admin_api_key or self.immich_api_key))

    @property
    def immich_provision_enabled(self) -> bool:
        return bool(
            self.immich_url
            and self.immich_admin_api_key
            and self.credential_encryption_key
            and self.immich_auto_provision
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def uploads_dir(self) -> Path:
        path = self.data_dir / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def previews_dir(self) -> Path:
        path = self.data_dir / "previews"
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
