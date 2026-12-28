#!/usr/bin/env bash
# 小橘练习 · SQLite 在线备份脚本（供 cron 每日执行）
#
# - 用 Python 标准库 sqlite3 的 backup API 做在线备份：不锁库、不中断服务、不依赖 sqlite3 CLI；
# - 输出到数据库同目录的 backups/xiaoju-cron-<时间戳>.db，保留最近 14 天；
# - 数据库路径优先读 /etc/xiaoju/xiaoju.env 的 XIAOJU_DB（与 systemd 配置一致），也可用环境变量覆盖。
#
# 安装（详见 deploy/README.md 第 6 节）：
#   sudo chmod 755 /opt/xiaoju/deploy/backup.sh
#   sudo -u xiaoju /opt/xiaoju/deploy/backup.sh        # 先手动执行一次，确认产物可用
#   sudo -u xiaoju crontab -e
#   # cron 示例（每天 03:00）：
#   0 3 * * * /opt/xiaoju/deploy/backup.sh >> /opt/xiaoju/后端/data/backups/backup.log 2>&1
#
# 注意：未在真实服务器验证；首次接入后请做一次「备份 → 恢复」演练确认可用。

set -euo pipefail

ENV_FILE="${XIAOJU_ENV_FILE:-/etc/xiaoju/xiaoju.env}"
DB_FILE="${XIAOJU_DB:-/opt/xiaoju/后端/data/xiaoju.db}"

# 从环境文件读取 XIAOJU_DB（文件内注释行与空值跳过）
if [ -f "$ENV_FILE" ]; then
    loaded="$(grep -E '^XIAOJU_DB=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\"' || true)"
    if [ -n "$loaded" ]; then
        DB_FILE="$loaded"
    fi
fi

if [ ! -f "$DB_FILE" ]; then
    echo "[$(date '+%F %T')] backup failed: database not found: $DB_FILE" >&2
    exit 1
fi

BACKUP_DIR="$(dirname "$DB_FILE")/backups"
KEEP_DAYS=14
STAMP="$(date +%Y%m%d-%H%M%S)"
TARGET="$BACKUP_DIR/xiaoju-cron-$STAMP.db"

mkdir -p "$BACKUP_DIR"

# 只读方式打开源库做在线备份，避免任何写入
python3 - "$DB_FILE" "$TARGET" <<'PY'
import os
import sqlite3
import sys

src, dst = sys.argv[1], sys.argv[2]
src_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
try:
    dst_conn = sqlite3.connect(dst)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
finally:
    src_conn.close()
os.chmod(dst, 0o600)
PY

if [ ! -s "$TARGET" ]; then
    echo "[$(date '+%F %T')] backup failed: empty backup file: $TARGET" >&2
    exit 1
fi

# 保留最近 14 天，删除更早的备份
find "$BACKUP_DIR" -name 'xiaoju-cron-*.db' -mtime "+$KEEP_DAYS" -delete

echo "[$(date '+%F %T')] backup ok: $TARGET"
