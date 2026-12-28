"""SQLite 访问层。所有连接按请求短生命周期打开，写操作用 IMMEDIATE 事务。"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY,
  grade INTEGER NOT NULL,
  subject TEXT NOT NULL,
  topic TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'single',
  prompt TEXT NOT NULL,
  choices_json TEXT NOT NULL,
  answer TEXT NOT NULL,
  explanation TEXT NOT NULL,
  study_note TEXT NOT NULL,
  template TEXT,
  variant INTEGER,
  source TEXT NOT NULL DEFAULT 'original_draft',
  content_hash TEXT NOT NULL,
  review_status TEXT NOT NULL DEFAULT 'pending',
  review_note TEXT NOT NULL DEFAULT '',
  reviewed_at TEXT,
  published INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_questions_pub ON questions(published, review_status, grade, subject, topic);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  grade INTEGER NOT NULL,
  subject TEXT NOT NULL,
  topic TEXT NOT NULL,
  note TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  UNIQUE(grade, subject, topic, note)
);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  presented_ids TEXT NOT NULL,
  chosen_id TEXT NOT NULL,
  is_correct INTEGER NOT NULL,
  client_attempt_id TEXT,
  session_id TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_student ON attempts(student_id, question_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_attempts_client ON attempts(student_id, client_attempt_id) WHERE client_attempt_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS mistakes (
  student_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  wrong_count INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (student_id, question_id)
);
CREATE TABLE IF NOT EXISTS favorites (
  student_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (student_id, question_id)
);
CREATE TABLE IF NOT EXISTS review_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT,
  action TEXT NOT NULL,
  actor TEXT NOT NULL DEFAULT 'admin',
  note TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL,
  username_key TEXT NOT NULL UNIQUE,
  phone TEXT UNIQUE,
  password_hash TEXT,
  role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student', 'admin')),
  wechat_openid TEXT UNIQUE,
  wechat_unionid TEXT,
  avatar_url TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
-- 微信登录一次性 state：mode = 'oauth'（真实扫码）或 'mock'（测试模式模拟身份），两种互不通用。
CREATE TABLE IF NOT EXISTS wechat_states (
  state TEXT PRIMARY KEY,
  mode TEXT NOT NULL CHECK(mode IN ('oauth', 'mock')),
  expires_at TEXT NOT NULL,
  consumed_at TEXT,
  created_at TEXT NOT NULL
);
-- 微信回调换取的一次性登录凭据（只存 SHA-256 哈希）。浏览器回调页用它换会话 token，token 不进 URL。
CREATE TABLE IF NOT EXISTS wechat_tickets (
  ticket_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  is_new INTEGER NOT NULL DEFAULT 0,
  expires_at TEXT NOT NULL,
  consumed_at TEXT,
  created_at TEXT NOT NULL
);
-- 学生学习偏好（首次登录的年级 + 首选学科）。每个学生一行。
CREATE TABLE IF NOT EXISTS student_prefs (
  student_id TEXT PRIMARY KEY,
  grade INTEGER NOT NULL,
  subject TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- 练习会话：只有学生点击「开始练习」才创建。题序在创建时冻结到 practice_session_items，后续上下架不影响本次题序。
CREATE TABLE IF NOT EXISTS practice_sessions (
  id TEXT PRIMARY KEY,
  student_id TEXT NOT NULL,
  grade INTEGER NOT NULL,
  subject TEXT NOT NULL,
  topics_json TEXT NOT NULL DEFAULT '[]',
  order_mode TEXT NOT NULL DEFAULT 'random' CHECK(order_mode IN ('random', 'order')),
  total INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'completed', 'abandoned')),
  active_ms INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  last_activity_at TEXT NOT NULL,
  completed_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_practice_sessions_student ON practice_sessions(student_id, status, created_at);
-- 会话题目冻结表：seq 从 1 开始；answered_at 非空表示该题已提交（每题只记一次分）。
CREATE TABLE IF NOT EXISTS practice_session_items (
  session_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  question_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  answered_at TEXT,
  chosen_id TEXT,
  is_correct INTEGER,
  attempt_id INTEGER,
  PRIMARY KEY (session_id, seq),
  UNIQUE (session_id, question_id)
);
"""

# 旧版（手机号验证码）users 表重建时拷贝的公共列
_LEGACY_USER_COLUMNS = ("id", "username", "username_key", "phone", "password_hash", "role", "created_at", "updated_at")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI 的同步依赖可能在线程池的不同线程里创建与关闭连接，因此关闭同线程校验；
    # 每个请求独占一个连接，不存在跨线程共享使用。
    conn = sqlite3.connect(config.DB_PATH, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """兼容旧库：users 表升级为微信登录结构、删除旧验证码表。全部幂等。"""
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if cols and "wechat_openid" not in cols:
        # 旧表 phone NOT NULL 且无微信列：SQLite 不能改列约束，只能重建表再拷贝数据。
        # 重建期间关闭外键（sessions 引用 users），避免 DROP TABLE 级联删除会话。
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE users_new (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  username TEXT NOT NULL,
                  username_key TEXT NOT NULL UNIQUE,
                  phone TEXT UNIQUE,
                  password_hash TEXT,
                  role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student', 'admin')),
                  wechat_openid TEXT UNIQUE,
                  wechat_unionid TEXT,
                  avatar_url TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                )
                """
            )
            common = [c for c in _LEGACY_USER_COLUMNS if c in cols]
            names = ", ".join(common)
            conn.execute(f"INSERT INTO users_new ({names}) SELECT {names} FROM users")
            conn.execute("DROP TABLE users")
            conn.execute("ALTER TABLE users_new RENAME TO users")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
    # 验证码登录已下线：删除旧表及其索引
    conn.execute("DROP TABLE IF EXISTS verification_codes")
    # 增量迁移：attempts 记录所属练习会话（只加列，不重建表；旧记录保持 NULL）
    attempt_cols = {row["name"] for row in conn.execute("PRAGMA table_info(attempts)").fetchall()}
    if attempt_cols and "session_id" not in attempt_cols:
        conn.execute("ALTER TABLE attempts ADD COLUMN session_id TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_session ON attempts(session_id)")
    # 清理过期的微信 state / ticket（已消费的保留到过期，便于排查）
    now = now_iso()
    conn.execute("DELETE FROM wechat_states WHERE expires_at <= ?", (now,))
    conn.execute("DELETE FROM wechat_tickets WHERE expires_at <= ?", (now,))


def init_db() -> None:
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _migrate(conn)
    finally:
        conn.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
