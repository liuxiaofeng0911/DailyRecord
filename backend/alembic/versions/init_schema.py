"""建表脚本：按模型一次性创建全部表结构并写入种子数据

本文件是项目中唯一的数据库脚本：
- 结构变更直接修改模型，再删库重建，不新增任何增量迁移文件；
- 旧库残留的历史版本号会在 alembic/env.py 中自动清理后重新执行本脚本；
- 已有的历史库不会被自动加列，需要加字段时自行迁移数据或重建。

Revision ID: init_schema
Revises:
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.orm import Session

from app.db import Base
import app.models  # noqa: F401
from app.services.bootstrap import ensure_seed_data

revision = "init_schema"
down_revision = None
branch_labels = None
depends_on = None

AUDIT_COLUMNS = ("insert_user", "update_user")


def _align_legacy_columns(bind) -> None:
    """历史库审计字段沿用 BigTrans 的 varchar(10)，写入较长账号会报错，这里按模型放宽。"""
    if bind.dialect.name != "postgresql":
        return
    inspector = sa.inspect(bind)
    for table in Base.metadata.sorted_tables:
        existing = {column["name"]: column for column in inspector.get_columns(table.name)}
        for name in AUDIT_COLUMNS:
            column = table.columns.get(name)
            if column is None or name not in existing:
                continue
            db_length = getattr(existing[name]["type"], "length", None)
            model_length = getattr(column.type, "length", None)
            if db_length and model_length and db_length < model_length:
                bind.execute(
                    sa.text(
                        f'ALTER TABLE "{table.name}" ALTER COLUMN "{name}" '
                        f"TYPE VARCHAR({model_length})"
                    )
                )


def _vector_ready(bind) -> bool:
    """语义检索依赖 pgvector；扩展不可用时跳过向量表，其余功能照常。"""
    if bind.dialect.name != "postgresql":
        return False
    try:
        bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
        return True
    except Exception:  # noqa: BLE001 - 缺少扩展时降级为纯关键词检索
        return False


def upgrade() -> None:
    bind = op.get_bind()
    ready = _vector_ready(bind)
    tables = list(Base.metadata.sorted_tables)
    if not ready:
        tables = [table for table in tables if table.name != "entry_embedding"]
    # 一次性创建全部表（含 BigTrans 系统表与扩展字段），再写入种子数据
    Base.metadata.create_all(bind=bind, tables=tables)
    _align_legacy_columns(bind)
    with Session(bind=bind) as session:
        ensure_seed_data(session)


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
