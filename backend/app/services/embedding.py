"""天级语义索引：把当天正文与照片注释向量化存 pgvector，供语义检索与关键词混合排序。

设计要点：
- 一条记录一条向量，来源为「正文 + 当天照片注释 + 关键词 + 心情 + 标签」；
- 内容哈希不变则跳过重算，避免每次保存都调模型；
- 后台单线程串行消费，本地 Ollama 并发会挤爆内存；
- pgvector 不可用（SQLite / 未装扩展）时整个能力降级为纯关键词检索。
"""

import asyncio
import hashlib
import logging
import queue
import threading

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..db import SessionLocal, vector_supported
from ..models import DailyEntry, DailyRecordItem, EntryEmbedding, Photo
from . import site_config
from .ollama import OllamaError

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 2000
TOP_K = 120
_queue: queue.Queue[int] | None = None
_worker: threading.Thread | None = None
_lock = threading.Lock()


def is_ready(db: Session) -> bool:
    """语义检索可用条件：pgvector 可用且 AI 总开关打开。"""
    return vector_supported() and site_config.ai_enabled(db)


async def _post(path: str, payload: dict) -> dict:
    async with httpx.AsyncClient(base_url=settings.ollama_url.rstrip("/"), timeout=120) as client:
        response = await client.post(path, json=payload)
        response.raise_for_status()
        return response.json()


async def embed_text(text: str) -> list[float]:
    """调用 Ollama 文本向量模型；兼容 /api/embed 与旧版 /api/embeddings。"""
    payload = {"model": settings.ollama_embed_model, "input": text}
    vector: list[float] | None = None
    try:
        data = await _post("/api/embed", payload)
        items = data.get("embeddings") or []
        if items and isinstance(items[0], list):
            vector = [float(value) for value in items[0]]
    except (httpx.HTTPError, ValueError):
        vector = None
    if vector is None:
        try:
            data = await _post(
                "/api/embeddings", {"model": settings.ollama_embed_model, "prompt": text}
            )
            raw = data.get("embedding") or []
            vector = [float(value) for value in raw] if raw else None
        except (httpx.HTTPError, ValueError) as exc:
            raise OllamaError(
                f"调用向量模型失败：{exc}（请确认已 ollama pull {settings.ollama_embed_model}）"
            ) from exc
    if not vector:
        raise OllamaError("向量模型没有返回结果")
    if len(vector) != settings.embed_dim:
        raise OllamaError(
            f"向量维度不一致：模型返回 {len(vector)}，配置 EMBED_DIM={settings.embed_dim}"
        )
    return vector


def entry_text(db: Session, entry: DailyEntry) -> str:
    """拼出用于向量化的当天文本，顺序贴近人的回忆方式：正文 → 照片 → 标签。"""
    parts: list[str] = []
    note = (entry.note or "").strip()
    if note:
        parts.append(note)
    photos = db.scalars(
        select(Photo)
        .where(Photo.entry_id == entry.id, Photo.deleted_at.is_(None))
        .order_by(Photo.taken_at)
    ).all()
    for photo in photos:
        caption = (photo.caption or "").strip()
        if caption:
            parts.append(caption)
        keywords = [str(word).strip() for word in (photo.ai_keywords or []) if str(word).strip()]
        if keywords:
            parts.append("、".join(keywords))
        if photo.city:
            parts.append(str(photo.city))
    records = db.scalars(
        select(DailyRecordItem)
        .where(DailyRecordItem.entry_id == entry.id)
        .order_by(DailyRecordItem.sort_no, DailyRecordItem.id)
    ).all()
    for record in records:
        if record.category == "OVERTIME":
            parts.append(f"加班 {float(record.amount or 0):g} 天")
        elif record.category == "COMP_LEAVE":
            parts.append(f"调休 {float(record.amount or 0):g} 天")
        else:
            title = (record.title or "").strip()
            if title:
                parts.append(f"影视《{title}》")
        if record.note:
            parts.append(record.note.strip())
    if entry.mood:
        parts.append(f"心情：{entry.mood}")
    tags = [tag.name for tag in entry.tags]
    if tags:
        parts.append("标签：" + "、".join(tags))
    return "\n".join(parts)[:MAX_TEXT_CHARS]


def _content_hash(text: str) -> str:
    return hashlib.sha256(f"{settings.ollama_embed_model}|{text}".encode()).hexdigest()


async def refresh_entry(db: Session, entry_id: int) -> bool:
    """重算单天向量；返回是否真正写入。内容为空时清掉旧向量。"""
    entry = db.scalars(
        select(DailyEntry)
        .where(DailyEntry.id == entry_id)
        .options(selectinload(DailyEntry.tags))
    ).first()
    if entry is None:
        return False
    row = db.scalars(
        select(EntryEmbedding).where(
            EntryEmbedding.user_id == entry.user_id,
            EntryEmbedding.entry_date == entry.entry_date,
        )
    ).first()
    text = entry_text(db, entry)
    if not text.strip():
        if row is not None:
            db.delete(row)
            return True
        return False

    digest = _content_hash(text)
    if (
        row is not None
        and row.content_hash == digest
        and row.dim == settings.embed_dim
        and row.embed_model == settings.ollama_embed_model
    ):
        return False

    vector = await embed_text(text)
    if row is None:
        row = EntryEmbedding(
            user_id=entry.user_id,
            entry_id=entry.id,
            entry_date=entry.entry_date,
            insert_user=entry.update_user or entry.insert_user,
        )
        db.add(row)
    row.entry_date = entry.entry_date
    row.embed_model = settings.ollama_embed_model
    row.dim = len(vector)
    row.content_hash = digest
    row.embedding = vector
    return True


def delete_for_entry(db: Session, entry_id: int) -> None:
    if not vector_supported():
        return
    db.execute(delete(EntryEmbedding).where(EntryEmbedding.entry_id == entry_id))


def _process(entry_id: int) -> None:
    with SessionLocal() as db:
        if not is_ready(db):
            return
        try:
            changed = asyncio.run(refresh_entry(db, entry_id))
            if changed:
                db.commit()
                logger.info("语义索引已更新：entry=%s", entry_id)
        except (OllamaError, httpx.HTTPError) as exc:
            db.rollback()
            logger.warning("语义索引更新失败 entry=%s：%s", entry_id, exc)


def _run(work: queue.Queue[int]) -> None:
    while True:
        entry_id = work.get()
        try:
            _process(entry_id)
        except Exception:  # pragma: no cover - 后台任务防御
            logger.exception("语义索引任务异常 entry=%s", entry_id)
        finally:
            work.task_done()


def enqueue(entry_ids: list[int]) -> None:
    """把待重算的记录加入后台队列；同步/异步路由都可安全调用。"""
    global _queue, _worker
    ids = {int(item) for item in entry_ids if item}
    if not ids:
        return
    with _lock:
        if _queue is None:
            _queue = queue.Queue()
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, args=(_queue,), daemon=True, name="embedding")
            _worker.start()
        for entry_id in ids:
            _queue.put_nowait(entry_id)


def pending_count() -> int:
    return 0 if _queue is None else _queue.qsize()


def search_entries(
    db: Session, user_id: int, keyword: str, limit: int = TOP_K
) -> list[tuple[int, float]]:
    """按余弦距离召回最近的天，返回 [(entry_id, distance)]，距离越小越相似。"""
    if not vector_supported():
        raise OllamaError("当前数据库未启用 pgvector")
    text = (keyword or "").strip()
    if not text:
        return []
    vector = asyncio.run(embed_text(text))
    distance = EntryEmbedding.embedding.cosine_distance(vector)
    rows = db.execute(
        select(EntryEmbedding.entry_id, distance.label("distance"))
        .where(
            EntryEmbedding.user_id == user_id,
            EntryEmbedding.dim == settings.embed_dim,
            EntryEmbedding.embed_model == settings.ollama_embed_model,
        )
        .order_by(distance)
        .limit(limit)
    ).all()
    return [(int(entry_id), float(score)) for entry_id, score in rows]


def status(db: Session, user_id: int) -> dict:
    total = db.scalar(
        select(func.count()).select_from(DailyEntry).where(DailyEntry.user_id == user_id)
    ) or 0
    embedded = 0
    if vector_supported():
        embedded = db.scalar(
            select(func.count())
            .select_from(EntryEmbedding)
            .where(
                EntryEmbedding.user_id == user_id,
                EntryEmbedding.dim == settings.embed_dim,
                EntryEmbedding.embed_model == settings.ollama_embed_model,
            )
        ) or 0
    return {
        "supported": vector_supported(),
        "enabled": is_ready(db),
        "model": settings.ollama_embed_model,
        "dim": settings.embed_dim,
        "total": int(total),
        "embedded": int(embedded),
        "queued": pending_count(),
    }


def rebuild(db: Session, user_id: int, limit: int = 2000) -> int:
    """把当前账号的记录重新排队；返回入队数量。"""
    rows = db.scalars(
        select(DailyEntry.id)
        .where(DailyEntry.user_id == user_id)
        .order_by(DailyEntry.entry_date.desc())
        .limit(limit)
    ).all()
    enqueue([int(item) for item in rows])
    return len(rows)
