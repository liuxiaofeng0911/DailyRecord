#!/usr/bin/env sh
# 每日备份：PostgreSQL dump + 本地数据卷（/data）+ 配置，整体打成口令加密的单个归档
# 用法：sh scripts/backup.sh [备份目录]
# 口令：优先 BACKUP_PASSPHRASE，其次 BACKUP_PASSPHRASE_FILE（文件里放一行口令，权限 600）
# 建议 crontab：
#   0 3 * * * cd /opt/dailyrecord && BACKUP_PASSPHRASE_FILE=/root/.dr-backup.pass sh scripts/backup.sh >> logs/backup.log 2>&1
# 说明：Immich 的照片原件在 immich_upload 卷，体积大，请按 Immich 自己的方案做冷备，本脚本不含。
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT_DIR"

BACKUP_ROOT=${1:-"$ROOT_DIR/backups"}
STAMP=$(date +%Y%m%d-%H%M%S)
ARCHIVE="$BACKUP_ROOT/dailyrecord-$STAMP.tar.gz.enc"
KEEP=7

mkdir -p "$BACKUP_ROOT"

# ---------- 口令 ----------
# 未显式设置时，优先使用 compose 备份服务共用的 secrets/backup.pass
if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ -z "${BACKUP_PASSPHRASE_FILE:-}" ] && [ -f secrets/backup.pass ]; then
    BACKUP_PASSPHRASE_FILE=secrets/backup.pass
fi
if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ -n "${BACKUP_PASSPHRASE_FILE:-}" ] && [ -f "$BACKUP_PASSPHRASE_FILE" ]; then
    BACKUP_PASSPHRASE=$(tr -d '\r\n' < "$BACKUP_PASSPHRASE_FILE")
fi
if [ -z "${BACKUP_PASSPHRASE:-}" ]; then
    echo "!! 未设置备份口令：请导出 BACKUP_PASSPHRASE，或把口令写入文件并用 BACKUP_PASSPHRASE_FILE 指定" >&2
    exit 1
fi
if [ "${#BACKUP_PASSPHRASE}" -lt 12 ]; then
    echo "!! 备份口令至少 12 位（备份含日记正文、照片与 .env 密钥）" >&2
    exit 1
fi
export BACKUP_PASSPHRASE

command -v openssl >/dev/null 2>&1 || { echo "!! 需要 openssl 做加密" >&2; exit 1; }

if [ -f .env ]; then
    # shellcheck disable=SC1091
    set -a; . ./.env; set +a
fi
COMPOSE="docker compose"
POSTGRES_USER=${POSTGRES_USER:-diary}
POSTGRES_DB=${POSTGRES_DB:-diary}

# 单个临时目录，最后统一加密，避免留下明文中间产物
STAGE=$(mktemp -d "$BACKUP_ROOT/.stage.XXXXXX")
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT INT TERM

echo "==> 导出 PostgreSQL"
$COMPOSE exec -T postgres pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > "$STAGE/diary.dump"

echo "==> 备份本地数据（api 容器的 /data：上传件与预览图）"
# MSYS_NO_PATHCONV 仅影响 Git Bash：避免把容器内 /data 转成 Windows 路径，Linux 上无副作用
if MSYS_NO_PATHCONV=1 $COMPOSE exec -T api tar -czf - -C /data . > "$STAGE/apidata.tar.gz" 2>/dev/null && [ -s "$STAGE/apidata.tar.gz" ]; then
    :
elif [ -d backend/data ]; then
    rm -f "$STAGE/apidata.tar.gz"
    echo "   api 容器不可用，改用宿主目录 backend/data" >&2
    tar -czf "$STAGE/apidata.tar.gz" -C backend data
else
    rm -f "$STAGE/apidata.tar.gz"
    echo "!! 未找到本地数据目录，归档中不含上传件与预览图" >&2
fi

echo "==> 收集配置"
cp .env "$STAGE/env.backup" 2>/dev/null || true
cp docker-compose.yml "$STAGE/" 2>/dev/null || true
[ -f VERSION ] && cp VERSION "$STAGE/"
VERSION_LABEL=$(tr -d ' \r\n' < VERSION 2>/dev/null || true)
printf 'version=%s\nbackup_at=%s\n' "${VERSION_LABEL:-unknown}" "$STAMP" > "$STAGE/version.txt"

echo "==> 加密归档"
tar -czf - -C "$STAGE" . | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt \
    -pass env:BACKUP_PASSPHRASE -out "$ARCHIVE"
chmod 600 "$ARCHIVE"
( cd "$BACKUP_ROOT" && sha256sum "$(basename "$ARCHIVE")" > "$(basename "$ARCHIVE").sha256" )

{
    printf 'version=%s\n' "${VERSION_LABEL:-unknown}"
    printf 'backup_at=%s\n' "$STAMP"
    printf 'archive=%s\n' "$(basename "$ARCHIVE")"
    printf 'size=%s\n' "$(wc -c < "$ARCHIVE" | tr -d ' ')"
} > "${ARCHIVE%.tar.gz.enc}.info"

echo "备份完成：$ARCHIVE"
echo "  口令丢失则无法恢复；备份文件含 .env 密钥，请与口令分开存放"

# 保留最近 KEEP 份
ls -1t "$BACKUP_ROOT"/dailyrecord-*.tar.gz.enc 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
    rm -f "$old" "$old.sha256" "${old%.tar.gz.enc}.info"
done
