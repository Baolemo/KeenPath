# 小橘练习 · P3-A 方案与验收（商业闭环与用户体系：会员套餐 / 订单支付 / 会员管理 / 用户与反馈 / 系统管理）

> 本文是 P3-A 阶段的实施方案、效果图索引与验收清单，供执行线程在源码路径 `D:\初中` 落地。
> 设计依据：`docs/design/全面优化开发任务.md` 第四阶段 P3（会员套餐、支付及订单、商业资质与隐私要求核验）、第七节 7.2（用户管理 / 商业管理 / 系统管理）、第十节；参考 `docs/design/admin-package/初中后台/01-后台功能与开发任务.md`（会员与订单、系统设置）与 `02-数据库设计与事务.md`（支付幂等、退款独立事件、权益发放）。
> 本轮效果图（1440×900 后台 / 390×844 学生端，HTML + PNG）：`docs/mockups/admin-plans-p3.png`、`admin-orders-p3.png`、`admin-members-p3.png`、`admin-users-p3.png`、`admin-feedback-p3.png`、`admin-admins-p3.png`、`admin-system-p3.png`、`student-membership-p3.png`（同名 `.html` 为可编辑源文件）。

## 0. 交接摘要（先读这一段）

- **源码路径**：`D:\初中`（git 仓库，`origin` = `https://github.com/baolemo/keenpath.git`，分支 `main`）。
- **当前 HEAD**：`c5aa912 feat(p2): 题库导入/知识点管理/免费AI模型/自动审核/异常隔离/版本化与学习分析`，已推送到 `origin/main`，工作区干净。
- **本轮新增（随 P3-A 一起提交）**：`docs/P3-A-商业与用户体系方案与验收.md`、`docs/mockups/admin-*-p3.html/.png`（7 套）、`docs/mockups/student-membership-p3.html/.png`（1 套）。
- **收尾要求**：按第 6 节验证全部通过后，`git add` 相关文件 → `git commit` → `git push origin main`，并汇报（见 6.9）。

## 1. 现状与 P3-A 目标

### 1.1 现状（P2 完成后）

- 后端：FastAPI + SQLite 单进程；已有 `questions`、`question_versions`、`question_validations`、`quarantine_items`、`ai_models`、`ai_call_logs`、`review_jobs`、`app_settings`、`notes`、`attempts`、`mistakes`、`favorites`、`review_log`、`users`、`sessions`、`wechat_*`、`student_prefs`、`practice_sessions`、`practice_session_items`。
- 后台：`后端/admin/index.html` 单文件原生 HTML/JS/CSS，侧栏 5 组 10 视图（工作空间 / 题库管理 / AI 管理 / 学习数据 / 管理），hash 路由 `#/overview`、`#/review`、`#/subjects`、`#/import`、`#/topics`、`#/quarantine`、`#/ai-models`、`#/auto-review`、`#/analytics`、`#/logs`。
- 学生端：Vue 3 + Vite + TS（`web/src`），底部 5 标签（首页 / 练习 / 错题本 / 速记 / 我的），`ProfileView.vue` 只有头像、用户名、注册日期、改名、退出。
- 真实库：`questions 348`、`notes 78`、`attempts 89`、`favorites 10`、`mistakes 6`、`review_log 33`、`users 2`、`sessions 5`、`student_prefs 1`、`practice_sessions 1`、`practice_session_items 5`、`question_versions 348`、`ai_models 2`（停用）、`app_settings 4`。
- 尚未实现：会员套餐、订单与支付、会员管理、用户列表/学习档案、反馈/纠错、管理员账号管理、系统设置与数据备份。

### 1.2 P3-A 目标

1. **会员套餐**：后台套餐管理（新增/编辑/启用停用/排序），学生端会员中心展示套餐与当前会员状态。
2. **订单与支付**：下单（服务端定价）→ 测试模式支付（mock，明确标注不扣款）→ 幂等发放权益（会员到期时间顺延）→ 取消/退款（退款撤销对应订单权益）；微信支付商户参数配置检测与「未配置/待接入」诚实提示，不伪造真实支付成功。
3. **会员管理**：后台查看有效会员、到期时间、剩余天数、关联订单；订单管理（筛选、汇总、退款）。
4. **用户管理**：用户列表（答题数、正确率、最近活跃、偏好、会员状态）+ 学习档案（只读详情：统计、最近练习、最近答题、会员、反馈数）；反馈/纠错（学生提交 → 后台处理）。
5. **系统管理**：管理员账号（新增管理员、禁用/启用、重置密码；不能禁用自己或最后一个可用管理员）、系统设置（会员功能开关、反馈功能开关、站点公告）、数据备份（SQLite 在线备份到 `后端/data/backups/`，列出备份文件）。

## 2. 数据库增量（幂等迁移，先备份）

> 迁移前先备份：停服后复制 `后端/data/xiaoju.db` 到 `后端/data/backups/xiaoju-p3a-<YYYYMMDD-HHMMSS>.db`（或迁移脚本启动前自动备份）。所有变更只新增表/列 + 种子，不删除/重建现有表，旧代码可继续运行。

### 2.1 新表（写入 `app/db.py` 的 `SCHEMA`，`CREATE TABLE IF NOT EXISTS`）

```sql
-- 会员套餐：价格以「分」存储；测试版价格为演示价，正式商用前需核价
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

-- 订单：金额与套餐信息在下单时快照，不随套餐后续修改变化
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

-- 支付事件：幂等键唯一，重复回调/重复支付不重复发权益
CREATE TABLE IF NOT EXISTS payment_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL,
  event_type TEXT NOT NULL CHECK(event_type IN ('created', 'paid', 'cancelled', 'refunded')),
  provider TEXT NOT NULL DEFAULT 'mock',
  idempotency_key TEXT NOT NULL UNIQUE,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

-- 会员权益：一笔已支付订单对应一条权益；退款时置 revoked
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

-- 用户反馈 / 题目纠错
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
```

### 2.2 增量列（`_migrate` 中幂等 `ALTER TABLE`）

- `users`：`disabled INTEGER NOT NULL DEFAULT 0`（管理员可被禁用；禁用后不能登录且现有会话立即失效；学生账号保持 0）。

### 2.3 种子与默认设置（`_migrate` 内 `INSERT OR IGNORE`）

- 套餐种子（`enabled=1`，测试版价格，`features_json` 为 JSON 数组）：
  - `month`：月卡，30 天，`price_cents=1990`（¥19.9），`original_price_cents=2990`，features `["全部学科题库", "错题本与知识点速记", "学习数据分析"]`，`sort_order=1`。
  - `quarter`：季卡，90 天，`price_cents=4990`（¥49.9），`original_price_cents=8970`，features 同上，`sort_order=2`。
  - `year`：年卡，365 天，`price_cents=16800`（¥168），`original_price_cents=35880`，features 同上，`sort_order=3`。
- `app_settings` 默认项（`INSERT OR IGNORE`）：`membership_enabled='1'`、`feedback_enabled='1'`、`site_notice=''`。

## 3. 后端接口增量

> 学生端接口要求学生学习 token（未登录 401，管理员 token 403）；管理端接口要求管理员 token（学生 token 403）。写操作写 `review_log`（actor 为管理员用户名）。金额一律以「分」为单位的整数，服务端定价，不信任客户端传入金额。

### 3.1 学生端：会员与订单

- `GET /api/membership/plans`：`{ enabled: bool, paymentMode: 'mock'|'wechat', plans: [{ id, code, name, description, durationDays, priceCents, originalPriceCents, features, sortOrder }] }`（只返回 `enabled=1` 的套餐；`membership_enabled=0` 时 `enabled=false, plans=[]`）。
- `GET /api/membership/me`：`{ active: bool, planName, startsAt, expiresAt, daysLeft, history: [{ planName, startsAt, expiresAt, status, orderNo }] }`（`active` = 存在 `status='active'` 且 `expires_at > now` 的权益；`daysLeft` 向上取整）。
- `POST /api/membership/orders`：body `{ planId }` → 校验 `membership_enabled=1`、套餐存在且启用；生成 `order_no`（如 `XJ` + 时间戳 + 4 位随机，唯一）；写入 `orders`（`pending`，`amount_cents` 取套餐价格）与 `payment_events`（`created`，幂等键 `create:<order_no>`）；返回 `{ order: { id, orderNo, planName, durationDays, amountCents, status, paymentMethod, createdAt }, paymentMode }`。
- `GET /api/membership/orders`：当前学生订单列表（新→旧，最多 50 条）。
- `POST /api/membership/orders/{id}/mock-pay`：仅当 `paymentMode == 'mock'`（未配置 `WECHAT_PAY_MCH_ID`）可用；订单必须属于当前学生：
  - `pending` → 置 `paid`、`paid_at=now`、`transaction_id='mock-'+order_no`；写 `payment_events`（`paid`，幂等键 `mock-pay:<order_id>`）；发放权益：`starts_at = max(now, 当前有效权益的最晚 expires_at)`，`expires_at = starts_at + duration_days`，`status='active'`；返回 `{ order, entitlement }`。
  - 已 `paid` → 幂等返回同一订单与对应权益（不重复发放、不重复写事件）。
  - `cancelled` / `refunded` → 409。
  - 非 mock 模式 → 409「当前为微信支付模式，请使用微信支付」。
- `POST /api/membership/orders/{id}/cancel`：仅 `pending` 且属于当前学生 → `cancelled`，写 `payment_events`（`cancelled`，幂等键 `cancel:<order_id>`）；其他状态 409。
- `POST /api/membership/orders/{id}/prepay`：若 `paymentMode == 'wechat'` 返回 501「微信支付接入待完成（需商户号、API v3 密钥与证书，当前测试版未启用真实扣款）」；mock 模式返回 409「当前为测试模式，请使用测试支付」。

### 3.2 管理端：套餐 / 订单 / 会员

- `GET /api/admin/plans`：全部套餐（含停用）+ 每个套餐的订单数/已支付数。
- `POST /api/admin/plans`：body `{ code, name, description, durationDays, priceCents, originalPriceCents, features, enabled, sortOrder }`；校验 `code` 匹配 `^[a-z0-9_]{2,20}$` 且唯一、`name` 1–20 字、`durationDays` 1–3650、`priceCents` 0–10000000、`originalPriceCents` ≥ 0、`features` 为 ≤ 10 条字符串；写 `review_log`（`plan_create`）。
- `PUT /api/admin/plans/{id}`：同上字段校验（`code` 不可改或改后唯一）；写 `plan_update`。
- `POST /api/admin/plans/{id}/toggle`：body `{ enabled: bool }`（停用/启用；停用不影响已购权益）；写 `plan_toggle`。
- `GET /api/admin/orders?status=&q=&page=&pageSize=`：返回 `{ total, page, pageSize, items: [{ id, orderNo, userId, username, planName, amountCents, status, paymentMethod, createdAt, paidAt, cancelledAt, refundedAt }], summary: { todayOrders, todayPaidCents, totalPaidCents, paidCount, refundedCount, pendingCount } }`（`q` 匹配订单号/用户名）。
- `POST /api/admin/orders/{id}/refund`：body `{ note }`；仅 `paid` → `refunded`、`refunded_at=now`；对应权益置 `revoked`、`revoked_at=now`；写 `payment_events`（`refunded`，幂等键 `refund:<order_id>`）与 `review_log`（`order_refund`）；已 `refunded` 幂等返回；其他状态 409。
- `GET /api/admin/members?status=active&q=`：`{ total, items: [{ userId, username, planName, startsAt, expiresAt, daysLeft, orderNo, status }] }`（`active` = 权益 `status='active'` 且 `expires_at > now`；`status` 可为 `active` / `expired` / `revoked` / `all`）。

### 3.3 管理端：用户 / 学习档案 / 反馈

- `GET /api/admin/users?page=&pageSize=&q=`：学生列表：`{ total, page, pageSize, items: [{ id, username, createdAt, attempts, accuracy, lastActiveAt, prefGrade, prefSubject, membership: 'active'|'expired'|'none' }] }`（不返回 openid / 手机号 / 密码哈希）。
- `GET /api/admin/users/{id}`：学习档案（只读）：`{ user: { id, username, createdAt }, prefs: { grade, subject } | null, stats: { attempts, correct, accuracy, streakDays, mistakes, favorites, sessions }, recentSessions: [{ id, grade, subject, total, status, createdAt }], recentAttempts: [{ questionId, subject, topic, isCorrect, createdAt }], membership: { active, planName, expiresAt, orders: [...] }, feedbackCount }`。
- `GET /api/admin/feedback?status=&type=&page=&pageSize=`：`{ total, page, pageSize, items: [{ id, userId, username, questionId, type, content, status, createdAt, resolvedAt, resolvedBy, resolutionNote }] }`。
- `POST /api/admin/feedback/{id}/resolve`：body `{ action: 'resolve'|'reject', note }` → 更新 `status`、`resolved_at`、`resolved_by`、`resolution_note`；写 `review_log`（`feedback_resolve`）。

### 3.4 学生端：反馈

- `POST /api/feedback`：body `{ type: 'question_error'|'suggestion'|'other', questionId?, content }`；`feedback_enabled=0` 时 409；`content` 5–500 字；`questionId` 若提供必须存在；写 `feedback`（`open`）；返回记录。
- `GET /api/feedback/mine`：当前学生反馈列表（新→旧，最多 50 条）。

### 3.5 管理端：管理员账号 / 系统设置 / 数据备份

- `GET /api/admin/admins`：管理员列表：`[{ id, username, phoneMasked, createdAt, disabled, isSelf }]`（手机号脱敏如 `138****1234`）。
- `POST /api/admin/admins`：body `{ username, password, phone? }`；校验同首次创建管理员（用户名 2–16 位中文/字母/数字/下划线且不能纯数字；密码 8–64 位含字母和数字；手机号可选且唯一）；写 `review_log`（`admin_create`）。
- `POST /api/admin/admins/{id}/disable` / `enable`：不能禁用自己；不能禁用最后一个未禁用的管理员；禁用时删除该管理员所有会话；写 `admin_disable` / `admin_enable`。
- `POST /api/admin/admins/{id}/reset-password`：body `{ password }`；更新密码哈希并注销该管理员其他会话；写 `admin_reset_password`。
- `GET /api/admin/system`：`{ version, dbSizeBytes, counts: { questions, users, attempts, orders, activeMembers }, config: { wechatWeb: { enabled, mock }, wechatMini: { enabled, mock }, payment: { mode: 'mock'|'wechat', configured: bool }, backupDir }, settings: { membership_enabled, feedback_enabled, site_notice }, backups: [{ name, sizeBytes, createdAt }] }`。
- `PUT /api/admin/system/settings`：body `{ membership_enabled?, feedback_enabled?, site_notice? }`（`site_notice` ≤ 200 字）；写 `settings_update`。
- `POST /api/admin/system/backup`：使用 `sqlite3.Connection.backup()` 在线备份到 `DATA_DIR/backups/xiaoju-manual-<YYYYMMDD-HHMMSS>.db`；返回 `{ name, sizeBytes, createdAt }`；写 `system_backup`。
- `GET /api/admin/system/backups`：列出 `DATA_DIR/backups/` 下 `*.db` 文件（`name, sizeBytes, createdAt`，新→旧）。

### 3.6 支付配置检测（`config.py`）

- `payment_config()`：读取 `WECHAT_PAY_MCH_ID`、`WECHAT_PAY_APP_ID`、`WECHAT_PAY_API_V3_KEY`、`WECHAT_PAY_CERT_SERIAL`、`WECHAT_PAY_PRIVATE_KEY_PATH`、`WECHAT_PAY_NOTIFY_URL`；全部非空视为 `wechat` 模式，否则 `mock` 模式（测试模式，不发起真实扣款）。
- 真实微信支付：**本轮不实现真实扣款**（需要商户号、API v3 密钥、商户证书与回调验签，且无法在本机联网验证）；`prepay` 在 wechat 模式下返回 501 并说明原因，前端在 wechat 模式下禁用「立即开通」并提示「微信支付待接入」。不得伪造支付成功。

## 4. 后台页面方案（对齐效果图）

### 4.1 侧栏导航（新增 3 组）

- 工作空间：运营概览 / 题目审核 / 学科与上架
- 题库管理：题库导入 / 知识点管理 / 异常隔离
- AI 管理：AI 模型 / 自动审核
- 学习数据：学习分析
- **用户管理**：用户列表 / 反馈管理（待处理数徽标）
- **商业管理**：套餐管理 / 订单管理 / 会员管理
- **系统管理**：管理员账号 / 系统设置
- 管理：操作日志 / 账号设置
- 新增 hash 路由：`#/users`、`#/feedback`、`#/plans`、`#/orders`、`#/members`、`#/admins`、`#/system`；保留原有路由与未知 hash 回落 `#/overview`。
- 侧栏项较多：导航项高度可压缩为 30–32px、分组标题间距收紧，保证 900px 高度内完整显示；窄屏仍按现有断点收起为横向导航。
- 未实现模块（商业资质、系统日志导出等）不做假入口/假按钮。

### 4.2 套餐管理（`admin-plans-p3.png`）

- 页头「套餐管理」+ 副标题「会员套餐与价格（测试版价格为演示价，正式商用前需核价）；停用不影响已购权益」+「+ 新增套餐」。
- 顶部 4 卡：启用套餐数 / 累计已支付订单 / 累计收入 / 有效会员数（真实查询）。
- 套餐表格：名称（+ code）、时长、现价（¥）、原价、权益（chips）、排序、启用开关、操作（编辑 / 停用）。
- 新增/编辑弹窗：code、name、description、durationDays、priceCents（元输入换算分）、originalPriceCents、features（每行一条）、sortOrder、enabled。

### 4.3 订单管理（`admin-orders-p3.png`）

- 页头「订单管理」+ 副标题「订单金额与套餐信息在下单时快照；测试模式支付不产生真实扣款」+ 筛选（状态：全部/待支付/已支付/已取消/已退款；搜索订单号或用户名）。
- 顶部 4 卡：今日订单 / 今日收入 / 累计收入 / 退款订单。
- 订单表格：订单号、用户、套餐、金额、状态 chip、支付方式（测试模式/微信支付）、下单时间、支付时间、操作（退款 / 查看）。
- 退款需二次确认并填写备注；退款后对应权益撤销；操作写日志。

### 4.4 会员管理（`admin-members-p3.png`）

- 页头「会员管理」+ 副标题「有效会员 = 权益生效中且未到期；退款会撤销对应订单权益」+ 筛选（状态：有效/已过期/已撤销；搜索用户名）。
- 顶部 4 卡：有效会员 / 今日新增会员 / 7 天内到期 / 累计会员。
- 表格：用户、当前套餐、生效时间、到期时间、剩余天数、关联订单、操作（查看学习档案 → 跳 `#/users` 并打开该用户档案）。

### 4.5 用户列表 + 学习档案（`admin-users-p3.png`）

- 页头「用户列表」+ 副标题「只读最小化字段，不返回 openid / 手机号 / 密码哈希」+ 搜索用户名。
- 左侧用户表格：用户名、注册时间、答题数、正确率、最近活跃、偏好、会员状态、操作（查看档案）。
- 右侧学习档案抽屉/面板：基本信息（用户名、注册时间、偏好）、学习统计（答题数、正确率、连续天数、错题数、收藏数、练习会话数）、最近练习（5 条）、最近答题（10 条）、会员信息（状态、套餐、到期时间、订单）、反馈数。

### 4.6 反馈管理（`admin-feedback-p3.png`）

- 页头「反馈管理」+ 副标题「学生提交的题目纠错与建议；处理结果写操作日志」+ 筛选（状态：待处理/已处理/已驳回；类型：题目纠错/功能建议/其他）。
- 顶部 4 卡：待处理 / 已处理 / 题目纠错 / 功能建议。
- 左右分栏：左侧反馈列表（类型 chip、用户名、内容截断、时间、状态）；右侧详情面板（反馈内容、关联题目（可跳题目审核）、用户、时间、处理备注输入、按钮「标记已处理」「驳回」）。

### 4.7 管理员账号（`admin-admins-p3.png`）

- 页头「管理员账号」+ 副标题「管理员与学生账号互不通用；不能禁用自己或最后一个可用管理员」+「+ 新增管理员」。
- 表格：用户名、手机号（脱敏）、创建时间、状态（正常/已禁用）、操作（重置密码 / 禁用或启用；自己或最后一个可用管理员禁用按钮禁用并提示原因）。
- 新增管理员弹窗：用户名、密码、确认密码、手机号（可选）；重置密码弹窗：新密码 + 确认。

### 4.8 系统设置（`admin-system-p3.png`）

- 页头「系统设置」+ 副标题「运行配置状态、功能开关与数据备份；密钥类配置只显示已配置/未配置」。
- 配置状态卡：微信网页登录（测试模式/已配置）、微信小程序登录（未配置/已配置）、支付模式（测试模式/微信支付已配置）、数据库（SQLite 路径与大小）。
- 功能开关：会员功能开关、反馈功能开关、站点公告（≤200 字，保存按钮）。
- 数据备份卡：备份目录、保留说明、「立即备份」按钮、备份列表（文件名、大小、时间）；提示恢复需停服后手工覆盖（不提供在线恢复按钮）。

## 5. 学生端页面方案（对齐效果图）

### 5.1 会员中心（`student-membership-p3.png`）

- 从「我的」进入的全屏子视图（带返回按钮，不显示底部导航）：
  - 顶部会员状态卡：未开通（「开通会员，解锁全部学科题库与学习分析」）或生效中（套餐名、到期日期、剩余天数）。
  - 套餐列表：卡片展示名称、时长、现价、原价划线、权益列表、「立即开通」按钮；测试模式标注「测试模式支付 · 不会真实扣款」；微信支付模式下按钮禁用并提示「微信支付待接入」。
  - 下单流程：点「立即开通」→ 创建订单 → 确认弹窗（套餐、金额、测试模式说明）→ 测试支付 → 成功提示 + 刷新会员状态与订单。
  - 我的订单列表：订单号、套餐、金额、状态 chip（待支付/已支付/已取消/已退款）、时间；待支付订单可「取消」。
- 会员功能关闭（`membership_enabled=0`）时显示「会员功能暂未开放」。

### 5.2 我的（`student-profile-p3.png`）

- 在现有头像/用户名/注册日期/改名/退出基础上新增：
  - 会员卡：会员状态（未开通 / 套餐名 + 到期日）+「会员中心 →」按钮。
  - 意见反馈卡：类型选择（题目纠错 / 功能建议 / 其他）、关联题号（可选）、内容输入（5–500 字）、提交按钮；下方「我的反馈」列表（类型、内容截断、状态、时间）。
  - 保留修改用户名与退出登录。
- 专注答题解析区可增加「题目纠错」入口（预填题号打开反馈表单，可选实现）。

## 6. 验证与验收清单

1. **备份与迁移**：迁移前备份真实库到 `后端/data/backups/`；迁移只在隔离库测试；重启 8000 时 `init_db()` 幂等执行（新增 5 张表 + `users.disabled` 列 + 3 个种子套餐 + 2 项默认设置），不得删除/修改现有题目、用户、答题记录。
2. **后端单测**（新增 `tests/test_p3.py`，隔离临时库）：套餐 CRUD 与校验、下单服务端定价、mock 支付幂等与权益顺延（连续购买叠加到期时间）、取消订单、退款撤销权益、重复退款幂等、权限（学生 token 访问管理端 403、管理员 token 访问学生端 403）、反馈提交/校验/处理、用户列表与学习档案、管理员新增/禁用（不能禁用自己/最后一个管理员）/重置密码、系统设置与备份文件生成、迁移幂等（新表/列/种子）；原有 58 项测试全部保留通过。
3. **E2E**（隔离临时库 + 8010，更新 `C:\Users\35911\.freecode\scratch\2026-12-27-d-d-36bad201\e2e\ui.mjs`）：新增 P3-A 断言（侧栏 3 个新分组与 7 个新路由、套餐管理新增/编辑/停用、学生端会员中心下单→测试支付→会员生效→订单记录→取消待支付订单、后台订单列表与退款、会员管理、用户列表与学习档案、反馈提交与后台处理、管理员账号新增/禁用/重置密码、系统设置开关与立即备份、备份文件出现）；原有 P0/P1/P2 断言全部保留通过；跑完释放 8010，日志写 `e2e-run.log`。
4. **前端构建**：`cd D:\初中\web; npm run build`（`vue-tsc` + `vite build`）通过，产物更新到 `web/dist`。
5. **截图**：新增 50 起（套餐管理、订单管理、会员管理、用户列表+学习档案、反馈管理、管理员账号、系统设置、学生端会员中心、学生端我的），重拍受影响的 26/41 概览（侧栏新增分组）等；逐张查看确认正常。
6. **文档**：`README.md`、`后端/README.md`、`docs/UI-优化方案.md` 更新 P3-A 内容（新表、新接口、新视图、测试、截图、真实库快照、回滚）。
7. **重启 8000 并只读验证**：`/api/health` 200、`/api/home` 401、`/api/overview` 401、`/api/auth/wechat/config` → `{"enabled":false,"mock":true}`、`/` 与 `/admin` 200、新接口无 token 401（`GET /api/membership/plans`、`GET /api/admin/plans`、`GET /api/admin/orders`、`GET /api/admin/users`、`GET /api/admin/feedback`、`GET /api/admin/admins`、`GET /api/admin/system`）。
8. **真实库只读核对**：原有计数不变（questions 348、notes 78、attempts 89、favorites 10、mistakes 6、review_log 33、users 2、sessions 5、student_prefs 1、practice_sessions 1、practice_session_items 5、question_versions 348、ai_models 2、app_settings 4）；新增 `membership_plans 3`、`orders 0`、`payment_events 0`、`user_entitlements 0`、`feedback 0`；`users.disabled` 全为 0；`app_settings` 增加 `membership_enabled`、`feedback_enabled`、`site_notice`；不得删除/修改用户数据。
9. **git**：只 `git add` 相关文件（排除 `后端/data`、`.env`、`.venv`、`node_modules`、`.stage`、`后端/uploads`）→ `git commit`（如 `feat(p3a): 会员套餐/订单与测试支付/会员管理/用户与反馈/管理员与系统设置备份`）→ `git push origin main`；确认 `git status` 干净、`git log origin/main..HEAD` 为空。
10. **汇报**：完成项、改动文件、数据库变更（新表/列/种子）、单测与 E2E PASS 数、截图清单、8000 验证、真实库计数、commit hash 与推送状态、遗留问题。

## 7. 硬约束

- **支付诚实**：测试模式支付（mock）必须在界面明确标注「测试模式 · 不会真实扣款」；不得伪造真实支付成功；微信支付真实扣款本轮不实现（`prepay` 返回 501 并说明原因），不得把测试支付写成已接入微信支付。
- **金额与权益**：金额一律服务端按套餐价格计算（分），不信任客户端金额；支付/退款幂等（`payment_events.idempotency_key` 唯一）；退款必须撤销对应订单权益；权益顺延不覆盖未到期时间。
- **隐私**：管理端用户列表/档案/会员/订单只返回最小化字段，不返回 openid、手机号（管理员列表手机号脱敏）、密码哈希；学生端只能访问自己的订单/权益/反馈。
- 真实库只读（测试用隔离临时库 + 8010）；不新增第三方依赖（Python 标准库；admin 单文件原生 JS/CSS；学生端沿用 Vue 3 + Vite）；不造假按钮/假数据/假统计；不改项目名/品牌色/定位；不提交 `后端/data`、`.env`、`.venv`、`node_modules`、`.stage`、`后端/uploads`；不 force push。
- 保留现有 P0/P1/P2 功能与接口；旧库迁移幂等、只增量；迁移前备份。

## 8. 效果图索引

| 页面 | 效果图 |
|---|---|
| 套餐管理 | `docs/mockups/admin-plans-p3.png` |
| 订单管理 | `docs/mockups/admin-orders-p3.png` |
| 会员管理 | `docs/mockups/admin-members-p3.png` |
| 用户列表 + 学习档案 | `docs/mockups/admin-users-p3.png` |
| 反馈管理 | `docs/mockups/admin-feedback-p3.png` |
| 管理员账号 | `docs/mockups/admin-admins-p3.png` |
| 系统设置 | `docs/mockups/admin-system-p3.png` |
| 学生端会员中心 | `docs/mockups/student-membership-p3.png` |
