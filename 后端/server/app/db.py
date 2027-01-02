"""SQLite 访问层。所有连接按请求短生命周期打开，写操作用 IMMEDIATE 事务。"""
from __future__ import annotations

import json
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
  term TEXT NOT NULL DEFAULT 'up',
  retired INTEGER NOT NULL DEFAULT 0,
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
  mini_openid TEXT,
  avatar_url TEXT,
  disabled INTEGER NOT NULL DEFAULT 0,
  deleted_at TEXT,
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
-- 学生学习偏好（首次登录的年级 + 首选学科 + 册别）。每个学生一行。
CREATE TABLE IF NOT EXISTS student_prefs (
  student_id TEXT PRIMARY KEY,
  grade INTEGER NOT NULL,
  subject TEXT NOT NULL,
  term TEXT NOT NULL DEFAULT 'up',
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
  term TEXT NOT NULL DEFAULT 'up',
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
-- P2 题目版本：题目、选项、答案、解析、速记按版本集中保存；questions 保存当前版本指针。
CREATE TABLE IF NOT EXISTS question_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  content_hash TEXT NOT NULL,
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
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT 'system',
  change_note TEXT NOT NULL DEFAULT '',
  UNIQUE (question_id, version)
);
CREATE INDEX IF NOT EXISTS idx_qv_question ON question_versions(question_id, version);
CREATE INDEX IF NOT EXISTS idx_qv_hash ON question_versions(content_hash);
-- P2 自动审核验证记录：每次运行绑定题目内容哈希与验证器版本。
CREATE TABLE IF NOT EXISTS question_validations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  validator_version TEXT NOT NULL DEFAULT 'p2.1',
  rules_json TEXT NOT NULL DEFAULT '{}',
  ai_model_id INTEGER,
  ai_result_json TEXT NOT NULL DEFAULT '',
  verdict TEXT NOT NULL CHECK(verdict IN ('passed', 'quarantined', 'pending', 'failed')),
  reason_code TEXT NOT NULL DEFAULT '',
  reason_text TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_qval_question ON question_validations(question_id, created_at);
-- P2 异常隔离库：隔离题不会下发给学生；status: open / released / rejected。
CREATE TABLE IF NOT EXISTS quarantine_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  reason_code TEXT NOT NULL,
  reason_text TEXT NOT NULL DEFAULT '',
  detail_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'released', 'rejected')),
  created_at TEXT NOT NULL,
  resolved_at TEXT,
  resolved_by TEXT,
  resolution_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_quarantine_status ON quarantine_items(status, created_at);
CREATE INDEX IF NOT EXISTS idx_quarantine_question ON quarantine_items(question_id);
-- P2 免费 AI 模型配置：只存环境变量名，不存 API Key 明文。
CREATE TABLE IF NOT EXISTS ai_models (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT NOT NULL,
  model_id TEXT NOT NULL,
  purpose TEXT NOT NULL DEFAULT 'review' CHECK(purpose IN ('review', 'explain', 'both')),
  base_url TEXT NOT NULL,
  api_key_env TEXT NOT NULL,
  free_status TEXT NOT NULL DEFAULT 'pending' CHECK(free_status IN ('free', 'pending', 'unknown')),
  license_basis TEXT NOT NULL DEFAULT '',
  verified_at TEXT,
  daily_limit INTEGER NOT NULL DEFAULT 50,
  enabled INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (provider, model_id, purpose)
);
-- P2 AI 调用日志：不记录密钥与学生个人信息；按 expires_at 清理。
CREATE TABLE IF NOT EXISTS ai_call_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  model_row_id INTEGER,
  provider TEXT NOT NULL DEFAULT '',
  model_id TEXT NOT NULL DEFAULT '',
  purpose TEXT NOT NULL DEFAULT '',
  question_id TEXT,
  status TEXT NOT NULL CHECK(status IN ('ok', 'error', 'rate_limited', 'timeout', 'skipped', 'paused')),
  http_status INTEGER,
  tokens_in INTEGER NOT NULL DEFAULT 0,
  tokens_out INTEGER NOT NULL DEFAULT 0,
  latency_ms INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_logs_created ON ai_call_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_ai_logs_question ON ai_call_logs(question_id);
-- P2 自动审核任务队列（同步执行也落记录，便于排查与恢复）。
CREATE TABLE IF NOT EXISTS review_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  stage TEXT NOT NULL DEFAULT 'rules' CHECK(stage IN ('rules', 'ai_review', 'ai_explain')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued', 'running', 'done', 'failed', 'paused')),
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  model_row_id INTEGER,
  error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  lease_until TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON review_jobs(status, created_at);
-- P2 应用设置：自动审核暂停 / 自动上架 / 日志保留天数 / 自编题来源确认。
CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- P3-A 会员套餐：价格以「分」存储；测试版价格为演示价，正式商用前需核价。
CREATE TABLE IF NOT EXISTS membership_plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  duration_days INTEGER NOT NULL,
  price_cents INTEGER NOT NULL,
  original_price_cents INTEGER NOT NULL DEFAULT 0,
  features_json TEXT NOT NULL DEFAULT '[]',
  enabled INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- P3-A 订单：金额与套餐信息在下单时快照，不随套餐后续修改变化。
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_no TEXT NOT NULL UNIQUE,
  user_id INTEGER NOT NULL,
  plan_id INTEGER NOT NULL,
  plan_code TEXT NOT NULL,
  plan_name TEXT NOT NULL,
  duration_days INTEGER NOT NULL,
  amount_cents INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'paid', 'cancelled', 'refunded')),
  payment_method TEXT NOT NULL DEFAULT 'mock' CHECK(payment_method IN ('mock', 'wechat')),
  transaction_id TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  paid_at TEXT,
  cancelled_at TEXT,
  refunded_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status, created_at);
-- P3-A 支付事件：幂等键唯一，重复回调/重复支付不重复发权益。
CREATE TABLE IF NOT EXISTS payment_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL,
  event_type TEXT NOT NULL CHECK(event_type IN ('created', 'paid', 'cancelled', 'refunded')),
  provider TEXT NOT NULL DEFAULT 'mock',
  idempotency_key TEXT NOT NULL UNIQUE,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
-- P3-A 会员权益：一笔已支付订单对应一条权益；退款时置 revoked。
CREATE TABLE IF NOT EXISTS user_entitlements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  plan_id INTEGER NOT NULL,
  order_id INTEGER NOT NULL,
  starts_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'expired', 'revoked')),
  created_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_ent_user ON user_entitlements(user_id, status, expires_at);
CREATE INDEX IF NOT EXISTS idx_ent_order ON user_entitlements(order_id);
-- P3-A 用户反馈 / 题目纠错。
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  question_id TEXT,
  type TEXT NOT NULL DEFAULT 'other' CHECK(type IN ('question_error', 'suggestion', 'other')),
  content TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'resolved', 'rejected')),
  created_at TEXT NOT NULL,
  resolved_at TEXT,
  resolved_by TEXT,
  resolution_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_feedback_status ON feedback(status, created_at);
CREATE INDEX IF NOT EXISTS idx_feedback_user ON feedback(user_id, created_at);
-- P3-B 合规同意记录：同一用户对同一文档同一版本只记一次；文档版本升级后需重新同意。
CREATE TABLE IF NOT EXISTS user_consents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  doc_type TEXT NOT NULL CHECK(doc_type IN ('terms', 'privacy', 'minor')),
  doc_version TEXT NOT NULL,
  agreed_at TEXT NOT NULL,
  UNIQUE(user_id, doc_type, doc_version)
);
CREATE INDEX IF NOT EXISTS idx_user_consents_user ON user_consents(user_id);
-- P3-B 账号注销申请：7 天冷静期；pending → cancelled / completed。
CREATE TABLE IF NOT EXISTS account_deletion_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  reason TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'cancelled', 'completed')),
  requested_at TEXT NOT NULL,
  scheduled_at TEXT NOT NULL,
  cancelled_at TEXT,
  completed_at TEXT,
  handled_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_deletion_user ON account_deletion_requests(user_id, status);
CREATE INDEX IF NOT EXISTS idx_deletion_status ON account_deletion_requests(status, scheduled_at);
-- P3-B 限流计数：key 形如 admin:<sha256(identifier)> / ip:<ip> / user:<id>:export / user:<id>:deletion。
CREATE TABLE IF NOT EXISTS auth_rate_limits (
  key TEXT PRIMARY KEY,
  count INTEGER NOT NULL DEFAULT 0,
  window_start TEXT NOT NULL,
  locked_until TEXT,
  updated_at TEXT NOT NULL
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
                  mini_openid TEXT,
                  avatar_url TEXT,
                  disabled INTEGER NOT NULL DEFAULT 0,
                  deleted_at TEXT,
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
    # P2 增量列（只加列 + 加索引，不重建表；旧记录保持默认值）
    question_cols = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
    if question_cols and "current_version" not in question_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN current_version INTEGER NOT NULL DEFAULT 1")
    if question_cols and "validation_status" not in question_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN validation_status TEXT NOT NULL DEFAULT ''")
    if question_cols and "quarantined" not in question_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN quarantined INTEGER NOT NULL DEFAULT 0")
    if attempt_cols and "question_version_id" not in attempt_cols:
        conn.execute("ALTER TABLE attempts ADD COLUMN question_version_id INTEGER")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_created ON attempts(created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_question ON attempts(question_id, created_at)")
    # P3-A 增量列：管理员可禁用（禁用后不能登录、现有会话立即失效；学生账号保持 0）
    user_cols_now = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if user_cols_now and "disabled" not in user_cols_now:
        conn.execute("ALTER TABLE users ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0")
    # P3-B 增量列：小程序 openid（与网页 wechat_openid 分开存）与注销完成时间（非空即已注销）
    if user_cols_now and "mini_openid" not in user_cols_now:
        conn.execute("ALTER TABLE users ADD COLUMN mini_openid TEXT")
    if user_cols_now and "deleted_at" not in user_cols_now:
        conn.execute("ALTER TABLE users ADD COLUMN deleted_at TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_mini_openid ON users(mini_openid) WHERE mini_openid IS NOT NULL")
    # P4-A 增量列：册别维度（up/down，旧数据默认上册）与下线标记（1 = 语数英已下线）
    question_cols_now = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
    if question_cols_now and "term" not in question_cols_now:
        conn.execute("ALTER TABLE questions ADD COLUMN term TEXT NOT NULL DEFAULT 'up'")
    if question_cols_now and "retired" not in question_cols_now:
        conn.execute("ALTER TABLE questions ADD COLUMN retired INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_term ON questions(grade, subject, term, published, retired)")
    prefs_cols = {row["name"] for row in conn.execute("PRAGMA table_info(student_prefs)").fetchall()}
    if prefs_cols and "term" not in prefs_cols:
        conn.execute("ALTER TABLE student_prefs ADD COLUMN term TEXT NOT NULL DEFAULT 'up'")
    session_cols = {row["name"] for row in conn.execute("PRAGMA table_info(practice_sessions)").fetchall()}
    if session_cols and "term" not in session_cols:
        conn.execute("ALTER TABLE practice_sessions ADD COLUMN term TEXT NOT NULL DEFAULT 'up'")
    # P4-A 幂等处置：语数英题目统一下线（init_db 时测试临时库还没有数据，不受影响；真实库迁移时执行一次）
    conn.execute("UPDATE questions SET retired = 1 WHERE subject IN ('语文','数学','英语') AND retired = 0")
    # P2 回填：为没有 v1 版本行的存量题插入 question_versions(version=1)（重复启动不重复插入）
    conn.execute(
        """INSERT INTO question_versions
             (question_id, version, content_hash, grade, subject, topic, kind, prompt, choices_json, answer,
              explanation, study_note, template, variant, source, created_at, created_by, change_note)
           SELECT q.id, 1, q.content_hash, q.grade, q.subject, q.topic, q.kind, q.prompt, q.choices_json, q.answer,
                  q.explanation, q.study_note, q.template, q.variant, q.source, q.created_at, 'migration', 'P2 迁移回填 v1'
           FROM questions q
           WHERE NOT EXISTS (SELECT 1 FROM question_versions v WHERE v.question_id = q.id AND v.version = 1)"""
    )
    # P2 默认设置（重复启动不覆盖已修改的值）
    settings_now = now_iso()
    for key, value in (
        ("auto_review_paused", "0"),
        ("auto_publish_enabled", "1"),
        ("ai_log_retention_days", "30"),
        ("source_original_confirmed", "1"),
    ):
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO NOTHING",
            (key, value, settings_now),
        )
    # P2 种子模型（默认停用；只写环境变量名，不写密钥明文）
    for model_id in ("glm-4.5-flash", "glm-4.7-flash"):
        conn.execute(
            """INSERT INTO ai_models
                 (provider, model_id, purpose, base_url, api_key_env, free_status, license_basis,
                  daily_limit, enabled, created_at, updated_at)
               SELECT '智谱 AI', ?, 'both', 'https://open.bigmodel.cn/api/paas/v4/chat/completions',
                      'ZHIPU_API_KEY', 'free', '待核实商用范围', 50, 0, ?, ?
               WHERE NOT EXISTS (
                 SELECT 1 FROM ai_models WHERE provider = '智谱 AI' AND model_id = ? AND purpose = 'both'
               )""",
            (model_id, settings_now, settings_now, model_id),
        )
    # P3-A 默认设置（重复启动不覆盖已修改的值）
    for key, value in (
        ("membership_enabled", "1"),
        ("feedback_enabled", "1"),
        ("site_notice", ""),
        # P3-B：强制同意默认关闭（0 = 前端拦截并记录；1 = 后端写接口强制 403）；运营方联系方式默认空
        ("consent_enforced", "0"),
        ("contact_info", ""),
    ):
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO NOTHING",
            (key, value, settings_now),
        )
    # P3-A 套餐种子（enabled=1，测试版价格为演示价；重复启动不重复插入）
    plan_features = json.dumps(["道法 · 历史 · 地理 · 生物 · 物理 · 化学全科题库", "错题本与知识点速记", "学习数据分析"], ensure_ascii=False)
    for code, name, desc, days, price, orig, sort in (
        ("month", "月卡", "适合短期冲刺，按月灵活续费", 30, 1990, 2990, 1),
        ("quarter", "季卡", "覆盖一个学期，灵活备考", 90, 4990, 8970, 2),
        ("year", "年卡", "全年畅学，超值一年装", 365, 16800, 35880, 3),
    ):
        conn.execute(
            """INSERT INTO membership_plans
                 (code, name, description, duration_days, price_cents, original_price_cents,
                  features_json, enabled, sort_order, created_at, updated_at)
               SELECT ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?
               WHERE NOT EXISTS (SELECT 1 FROM membership_plans WHERE code = ?)""",
            (code, name, desc, days, price, orig, plan_features, sort, settings_now, settings_now, code),
        )
    # 清理过期的微信 state / ticket（已消费的保留到过期，便于排查）
    now = now_iso()
    conn.execute("DELETE FROM wechat_states WHERE expires_at <= ?", (now,))
    conn.execute("DELETE FROM wechat_tickets WHERE expires_at <= ?", (now,))
    # P2 清理过期的 AI 调用日志（保留天数由 app_settings.ai_log_retention_days 控制）
    conn.execute(
        "DELETE FROM ai_call_logs WHERE expires_at <= ?",
        (now,),
    )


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
