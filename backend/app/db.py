import logging
from collections.abc import Generator

from sqlalchemy import MetaData, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

logger = logging.getLogger(__name__)

settings.data_dir.mkdir(parents=True, exist_ok=True)

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _engine_kwargs() -> dict:
    if settings.database_url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    return {"pool_pre_ping": True, "pool_size": 10, "max_overflow": 10}


engine = create_engine(settings.database_url, **_engine_kwargs())
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragma(dbapi_connection, _record):  # pragma: no cover - 驱动回调
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_extension_ready: bool | None = None
_embedding_table_ready: bool | None = None


def _extension_ready_or_install() -> bool:
    """pgvector 扩展是否可用；首次调用时尝试安装扩展。"""
    global _extension_ready
    if _extension_ready is not None:
        return _extension_ready
    if engine.dialect.name != "postgresql":
        _extension_ready = False
        return False
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        _extension_ready = True
    except Exception as exc:  # noqa: BLE001 - 缺少扩展时降级为纯关键词检索
        logger.warning("pgvector 不可用，语义检索关闭: %s", exc)
        _extension_ready = False
    return _extension_ready


def _embedding_table_exists() -> bool:
    global _embedding_table_ready
    if _embedding_table_ready is not None:
        return _embedding_table_ready
    if engine.dialect.name != "postgresql":
        _embedding_table_ready = False
        return False
    try:
        with engine.connect() as conn:
            exists = conn.execute(text("select to_regclass('entry_embedding')")).scalar()
        _embedding_table_ready = exists is not None
    except Exception:  # noqa: BLE001 - 查询失败按不可用处理
        _embedding_table_ready = False
    return _embedding_table_ready


def vector_supported(refresh: bool = False) -> bool:
    """语义索引是否可用：仅 PostgreSQL、扩展可用且已建 entry_embedding 表。"""
    global _embedding_table_ready
    if refresh:
        _embedding_table_ready = None
    return _extension_ready_or_install() and _embedding_table_exists()


def _tables_for(ready: bool) -> list:
    tables = list(Base.metadata.sorted_tables)
    if ready:
        return tables
    return [table for table in tables if table.name != "entry_embedding"]


def create_all() -> None:
    from . import models  # noqa: F401

    ready = _extension_ready_or_install()
    Base.metadata.create_all(bind=engine, tables=_tables_for(ready))
    if ready:
        vector_supported(refresh=True)
