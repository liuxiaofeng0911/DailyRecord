#!/bin/sh
# compose 内置自动备份：每天 BACKUP_AT 导出 PostgreSQL + /data + 配置，加密后写入 backups/，保留 BACKUP_KEEP 份
# 用法：sh backup_container.sh        # 常驻，按计划执行
#       sh backup_container.sh once   # 立即备份一次后退出
set -u

BACKUP_DIR=${BACKUP_DIR:-/backups}
BACKUP_KEEP=${BACKUP_KEEP:-7}
BACKUP_AT=${BACKUP_AT:-03:40}
DATA_DIR=${DATA_DIR:-/data}
CONFIG_DIR=${CONFIG_DIR:-/config}
PGHOST=${PGHOST:-postgres}
PGPORT=${PGPORT:-5432}
PGUSER=${PGUSER:-diary}
PGDATABASE=${PGDATABASE:-diary}

log() { echo "[$(date '+%F %T')] $*"; }

read_passphrase() {
    if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
        printf '%s' "$BACKUP_PASSPHRASE"
        return 0
    fi
    if [ -n "${BACKUP_PASSPHRASE_FILE:-}" ] && [ -f "$BACKUP_PASSPHRASE_FILE" ]; then
        tr -d '\r\n' < "$BACKUP_PASSPHRASE_FILE"
        return 0
    fi
    return 1
}

rotate() {
    ls -1t "$BACKUP_DIR"/dailyrecord-*.tar.gz.enc 2>/dev/null \
        | tail -n +$((BACKUP_KEEP + 1)) \
        | while IFS= read -r old; do
            rm -f "$old" "$old.sha256" "${old%.tar.gz.enc}.info"
          done
}

backup_once() {
    pass=$(read_passphrase) || {
        log "!! 未找到备份口令：请挂载 secrets/backup.pass 或设置 BACKUP_PASSPHRASE"
        return 1
    }
    if [ "${#pass}" -lt 12 ]; then
        log "!! 备份口令至少 12 位"
        return 1
    fi
    BACKUP_PASSPHRASE=$pass
    export BACKUP_PASSPHRASE

    stamp=$(date +%Y%m%d-%H%M%S)
    archive="$BACKUP_DIR/dailyrecord-$stamp.tar.gz.enc"
    stage=$(mktemp -d "$BACKUP_DIR/.stage.XXXXXX") || return 1

    log "==> 导出 PostgreSQL"
    if ! pg_dump -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -Fc "$PGDATABASE" > "$stage/diary.dump"; then
        log "!! pg_dump 失败"
        rm -rf "$stage"
        return 1
    fi

    log "==> 打包应用数据 $DATA_DIR"
    if ! tar -czf "$stage/apidata.tar.gz" -C "$DATA_DIR" . 2>/dev/null; then
        log "!! 打包 $DATA_DIR 失败"
        rm -rf "$stage"
        return 1
    fi

    log "==> 收集配置"
    cp "$CONFIG_DIR/.env" "$stage/env.backup" 2>/dev/null || true
    cp "$CONFIG_DIR/docker-compose.yml" "$stage/" 2>/dev/null || true
    [ -f "$CONFIG_DIR/VERSION" ] && cp "$CONFIG_DIR/VERSION" "$stage/"
    version_label=$(tr -d ' \r\n' < "$CONFIG_DIR/VERSION" 2>/dev/null || true)
    printf 'version=%s\nbackup_at=%s\n' "${version_label:-unknown}" "$stamp" > "$stage/version.txt"

    log "==> 加密归档"
    if ! tar -czf - -C "$stage" . | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt \
        -pass env:BACKUP_PASSPHRASE -out "$archive"; then
        log "!! 加密归档失败"
        rm -rf "$stage"
        return 1
    fi
    chmod 600 "$archive" 2>/dev/null || true
    ( cd "$BACKUP_DIR" && sha256sum "$(basename "$archive")" > "$(basename "$archive").sha256" ) || true

    {
        printf 'version=%s\n' "${version_label:-unknown}"
        printf 'backup_at=%s\n' "$stamp"
        printf 'archive=%s\n' "$(basename "$archive")"
        printf 'size=%s\n' "$(wc -c < "$archive" | tr -d ' ')"
    } > "${archive%.tar.gz.enc}.info"

    rm -rf "$stage"
    rotate
    log "备份完成：$archive"
    return 0
}

if [ "${1:-}" = "once" ]; then
    backup_once
    exit $?
fi

log "自动备份已启动：每天 $BACKUP_AT，目录 $BACKUP_DIR，保留 $BACKUP_KEEP 份"
while :; do
    now=$(date +%s)
    target=$(date -d "$(date +%F) $BACKUP_AT" +%s 2>/dev/null) || target=""
    if [ -z "$target" ]; then
        log "!! BACKUP_AT 格式无效（$BACKUP_AT），回退 03:40"
        BACKUP_AT=03:40
        target=$(date -d "$(date +%F) $BACKUP_AT" +%s)
    fi
    if [ "$target" -le "$now" ]; then
        target=$(date -d "tomorrow $BACKUP_AT" +%s)
    fi
    log "下次备份：$(date -d "@$target" '+%F %T %Z')"

    while [ "$(date +%s)" -lt "$target" ]; do
        sleep 30
    done

    attempt=0
    while ! backup_once; do
        attempt=$((attempt + 1))
        if [ "$attempt" -ge 3 ]; then
            log "!! 连续失败 3 次，改为等待下一个备份时间"
            break
        fi
        log "!! 备份失败，10 分钟后重试（$attempt/3）"
        sleep 600
    done
    sleep 1
done
