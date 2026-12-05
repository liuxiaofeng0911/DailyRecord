#!/usr/bin/env sh
# 从备份恢复：sh scripts/restore.sh backups/dailyrecord-20261130-030000.tar.gz.enc
# 兼容旧版目录备份：sh scripts/restore.sh backups/20261122-030000
# 口令：优先 BACKUP_PASSPHRASE，其次 BACKUP_PASSPHRASE_FILE
# 说明：本脚本恢复数据库与本地数据卷；Immich 的照片原件在其自己的卷里，请按 Immich 方案另行恢复。
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT_DIR"

SOURCE=${1:-}
if [ -z "$SOURCE" ]; then
    echo "用法：sh scripts/restore.sh <备份文件.tar.gz.enc | 备份目录>" >&2
    exit 1
fi

COMPOSE="docker compose"

# 未显式设置时，优先使用 compose 备份服务共用的 secrets/backup.pass
if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ -z "${BACKUP_PASSPHRASE_FILE:-}" ] && [ -f secrets/backup.pass ]; then
    BACKUP_PASSPHRASE_FILE=secrets/backup.pass
fi

# ---------- 定位备份内容：目录直接用，加密归档先解密到临时目录 ----------
WORK_DIR=""
SRC_DIR=""
cleanup() { [ -n "$WORK_DIR" ] && rm -rf "$WORK_DIR"; }
trap cleanup EXIT INT TERM

if [ -d "$SOURCE" ]; then
    SRC_DIR="$SOURCE"
elif [ -f "$SOURCE" ]; then
    if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ -n "${BACKUP_PASSPHRASE_FILE:-}" ] && [ -f "$BACKUP_PASSPHRASE_FILE" ]; then
        BACKUP_PASSPHRASE=$(tr -d '\r\n' < "$BACKUP_PASSPHRASE_FILE")
    fi
    if [ -z "${BACKUP_PASSPHRASE:-}" ]; then
        echo "!! 恢复加密归档需要口令：请导出 BACKUP_PASSPHRASE 或指定 BACKUP_PASSPHRASE_FILE" >&2
        exit 1
    fi
    export BACKUP_PASSPHRASE

    if [ -f "$SOURCE.sha256" ]; then
        echo "==> 校验归档完整性"
        ( cd "$(dirname "$SOURCE")" && sha256sum -c "$(basename "$SOURCE").sha256" )
    fi

    WORK_DIR=$(mktemp -d)
    echo "==> 解密归档"
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
        -pass env:BACKUP_PASSPHRASE -in "$SOURCE" | tar -xzf - -C "$WORK_DIR"
    SRC_DIR="$WORK_DIR"
else
    echo "!! 找不到备份：$SOURCE" >&2
    exit 1
fi

if [ ! -f "$SRC_DIR/diary.dump" ]; then
    echo "!! 备份中缺少 diary.dump，无法恢复数据库" >&2
    exit 1
fi

if [ -f .env ]; then
    # shellcheck disable=SC1091
    set -a; . ./.env; set +a
fi
POSTGRES_USER=${POSTGRES_USER:-diary}
POSTGRES_DB=${POSTGRES_DB:-diary}

echo "!! 即将覆盖数据库 $POSTGRES_DB 与容器内 /data，按 Ctrl+C 取消，10 秒后继续"
sleep 10

echo "==> 重建数据库"
$COMPOSE exec -T postgres psql -U "$POSTGRES_USER" -d postgres -c \
    "DROP DATABASE IF EXISTS $POSTGRES_DB WITH (FORCE);"
$COMPOSE exec -T postgres psql -U "$POSTGRES_USER" -d postgres -c \
    "CREATE DATABASE $POSTGRES_DB OWNER $POSTGRES_USER;"

echo "==> 导入 dump"
$COMPOSE exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner < "$SRC_DIR/diary.dump"

if [ -f "$SRC_DIR/apidata.tar.gz" ]; then
    echo "==> 恢复本地数据卷（/data：上传件与预览图）"
    $COMPOSE exec -T api sh -c 'find /data -mindepth 1 -maxdepth 1 -exec rm -rf {} +; tar -xzf - -C /data' \
        < "$SRC_DIR/apidata.tar.gz"
elif [ -f "$SRC_DIR/uploads.tar.gz" ]; then
    echo "==> 恢复旧版上传目录（backend/data）"
    mkdir -p backend/data
    tar -xzf "$SRC_DIR/uploads.tar.gz" -C backend/data
fi

echo "==> 重启服务"
$COMPOSE restart api

echo "恢复完成，请访问前端抽查数据。"
