# 小橘练习 · P3-B 方案与验收（合规与正式接入：合规文档与同意 / 数据导出与账号注销 / 登录限流 / 微信小程序登录与骨架 / 正式部署准备 / 合规核验清单）

> 设计依据：`docs/design/全面优化开发任务.md` 第四阶段 P3（正式微信小程序适配、微信正式登录、商业资质与隐私要求核验、正式环境部署准备）；`README.md`「测试版与正式商用的差距」；P3-A 已完成（`ca8d137`，78 项单测 + 632 项 E2E 断言）。
> 本阶段是 P3 的后半段：把「能跑」补成「可合规上线、可部署、可接入小程序」。真实微信支付、真实微信登录/小程序联调、ICP 备案等需要外部资质与人工办理的事项**不在本轮伪造**，只做接口、骨架、配置与清单。

## 0. 交接摘要（先读这一段）

1. **数据库**（幂等迁移，先备份）：新增 3 张表 `user_consents`、`account_deletion_requests`、`auth_rate_limits`；`users` 新增 2 列 `mini_openid`、`deleted_at`（+ 部分唯一索引）；`app_settings` 新增 `consent_enforced`（默认 `0`）、`contact_info`（默认空）。
2. **后端**：合规文档公开接口 + 同意记录；`GET /api/me/export` 数据导出；注销申请（7 天冷静期、可撤销、到期登录自动执行、管理员可立即执行/撤销）；管理端登录失败锁定（账号 5 次/15 分钟、IP 30 次/15 分钟）与学生登录 IP 限流；`POST /api/auth/wechat/mini-login`（配置后走 `jscode2session`，未配置非生产为 mock，生产未配置 503）；`XIAOJU_ENV=production` 守卫（禁用 mock-login / mock-pay）；安全响应头；管理端 `GET /api/admin/compliance`、`POST /api/admin/compliance/unlock`、`GET /api/admin/deletion-requests`、`POST /api/admin/deletion-requests/{id}/execute|cancel`。
3. **后台**：侧栏新增「注销申请」（用户管理组）与「合规与安全」（系统管理组）两个视图；登录页显示锁定提示；系统设置扩展 `consent_enforced`、`contact_info`。
4. **学生端**：登录页协议链接；首次登录合规同意页（不可跳过，可退出登录）；合规文档页（用户协议 / 隐私政策 / 未成年人保护）；「我的 → 账号与数据」（导出、注销申请与撤销、同意记录、文档入口）。
5. **小程序**：`miniprogram/` 原生骨架（8 个页面，复用现有 API，不依赖 npm）；`miniprogram/README.md` 写明未在微信开发者工具/真机验证。
6. **部署与合规文档**：`deploy/`（`README.md`、`xiaoju.service`、`nginx.conf.example`、`xiaoju.env.example`、`backup.sh`）、`docs/PostgreSQL迁移说明.md`、`docs/合规核验清单.md`。
7. **测试**：新增 `tests/test_p3b.py`（约 20–25 项，隔离临时库）；原有 78 项全部保留通过；E2E 新增 P3-B 断言并处理「首次登录同意页」（旧断言全部保留）；截图新增 59–64。
8. **重要兼容点**：`/api/health` 必须仍返回 `{"status":"ok"}`；`/api/meta` 空库仍为 `{"grades":[],"totalPublished":0}`；`/api/auth/wechat/config` 仍为 `{"enabled":false,"mock":true}`（配置后加 `appId`）——**不要往这三个响应里加字段**，新信息放新接口（`/api/auth/wechat/mini/config`、`/api/admin/system`、`/api/admin/compliance`）。

## 1. 现状与 P3-B 目标

### 1.1 现状（P3-A 完成后）

- 学生端：微信网页 OAuth2（未配置时 mock 登录）、学习闭环、会员中心（测试支付）、意见反馈；管理端 8 组 18 视图（含商业管理、用户与反馈、管理员账号、系统设置与备份）。
- 已有配置检测：`config.wechat_config()`、`config.wechat_mini_config()`（仅展示状态）、`config.payment_config()`。
- 缺口：没有隐私政策/用户协议/未成年人保护页面与同意记录；没有数据导出与账号注销；登录无限流；小程序登录未实现、无 `miniprogram/`；无生产环境守卫与部署文件；无合规核验清单。

### 1.2 P3-B 目标

1. 合规文档可公开访问、学生首次登录需同意并留痕（版本化），管理端可查看同意统计与强制开关。
2. 学生可自助导出个人数据（JSON）、申请注销账号（7 天冷静期、可撤销、到期或管理员执行后匿名化并删除学习数据、保留去标识交易记录）。
3. 管理端登录防爆破（失败锁定 + 解锁），学生登录与敏感接口限流。
4. 微信小程序登录接口（`jscode2session`，未配置时 mock，生产禁用 mock）+ `miniprogram/` 骨架。
5. 生产环境守卫（`XIAOJU_ENV=production`）、安全响应头、部署文件与 PostgreSQL 迁移说明。
6. 合规核验清单（已实现 / 待人工办理 / 不适用），供上线前逐项核对。

## 2. 数据库增量（幂等迁移，先备份）

写入 `app/db.py` 的 `SCHEMA`（`CREATE TABLE IF NOT EXISTS`）与 `_migrate`（幂等 `ALTER TABLE` / 索引 / 种子设置）。迁移前先停服备份真实库到 `后端/data/backups/`。

### 2.1 新表

```sql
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
```

### 2.2 增量列与索引（`_migrate` 中幂等）

- `ALTER TABLE users ADD COLUMN mini_openid TEXT`（小程序 openid，与网页 `wechat_openid` 分开存）。
- `ALTER TABLE users ADD COLUMN deleted_at TEXT`（注销完成时间；非空即已注销）。
- `CREATE UNIQUE INDEX IF NOT EXISTS idx_users_mini_openid ON users(mini_openid) WHERE mini_openid IS NOT NULL`。
- 注意：`users.wechat_openid` 是 `UNIQUE` 列，注销时置 `NULL`（SQLite 允许多个 NULL）。

### 2.3 新设置（`INSERT OR IGNORE`）

- `consent_enforced` 默认 `0`（0 = 仅前端拦截并记录同意；1 = 后端强制：未同意当前版本 `terms`+`privacy` 的学生调用写接口返回 403 `consent_required`）。
- `contact_info` 默认 `''`（运营方联系方式，≤200 字；合规文档末尾展示；生产检查项要求非空）。

## 3. 后端接口增量

统一约定：错误用 `ApiError(status, message)`；学生接口 `Depends(require_student)`，管理端 `Depends(require_admin)`；写操作日志用 `_log(tx, ...)`；设置读写用 `_get_setting` / `_set_setting`。

### 3.1 合规文档与同意

- `app/legal.py`（新文件）：`LEGAL_VERSION = "2026-12-28"`；`LEGAL_DOCS = {"terms": {...}, "privacy": {...}, "minor": {...}}`，每篇含 `type / title / version / updated_at / summary / sections: [{heading, body}]`。
  - 正文必须与实际功能一致：收集哪些信息（微信 openid/unionid、头像地址、站内用户名、答题/错题/收藏/笔记/练习记录、订单与权益、反馈内容、IP 与访问日志；**不收集手机号、不收集微信昵称、不获取通讯录/位置**）、用途、存储与期限、共享与委托处理（微信登录/支付、云服务与 AI 解析仅传必要内容）、用户权利（查询/导出/更正/注销/撤回同意）、未成年人保护（不满 14 周岁需监护人同意）、联系方式占位 `{contact}`（由 `contact_info` 替换，为空时显示「待运营方填写」）、版本与生效日期。
  - 不得写入未完成事项（如「已备案」「已通过等保」「已接入微信支付」）。
- `GET /api/legal/docs`（公开）→ `{ version, contact, docs: [{type, title, version, updated_at, summary}] }`。
- `GET /api/legal/docs/{doc_type}`（公开）→ `{ type, title, version, updated_at, sections: [{heading, body}], contact }`；未知类型 404。
- `GET /api/me/account`（学生）→ `{ deletion: {id, status, requestedAt, scheduledAt, reason} | null, consents: [{docType, version, agreedAt}], docs: [{type, title, version, agreed, agreedAt}], allAgreed, enforced }`；`deletion` 返回最近一条 pending（没有则返回最近一条 completed/cancelled，供前端展示状态）。
- `POST /api/legal/consent`（学生）body `{ doc_types: ["terms","privacy","minor"] }`：校验非空、合法、去重；按当前 `LEGAL_VERSION` `INSERT OR IGNORE` 记录；返回与 `/api/me/account` 相同结构。未同意 `minor` 不阻塞（`allAgreed` 只要求 `terms` + `privacy`；`minor` 单独记录）。
- 强制同意（`consent_enforced=1`）：新增依赖/辅助 `require_consent(user_id)`，在以下学生写接口入口调用：`POST /api/practice/sessions`、`POST /api/practice/sessions/{id}/answers`、`POST /api/feedback`、`POST /api/membership/orders`、`GET /api/me/export`、`POST /api/me/deletion-request`；未同意当前版本 `terms`+`privacy` → `ApiError(403, "请先阅读并同意《用户协议》和《隐私政策》")`。默认 `0` 时**不拦截**（保证旧测试与旧客户端兼容）。

### 3.2 数据导出与账号注销（学生）

- `GET /api/me/export`：返回 JSON 附件，`Content-Disposition: attachment; filename="xiaoju-export-<user_id>-<YYYYMMDD>.json"`，`media_type="application/json"`。内容：
  ```json
  {
    "exportedAt": "...",
    "user": {"id": 1, "username": "...", "role": "student", "createdAt": "...", "avatarUrl": "..."},
    "prefs": {...} | null,
    "attempts": [...], "mistakes": [...], "favorites": [...], "notes": [...],
    "practiceSessions": [{"...": "...", "items": [...]}],
    "membership": {"entitlements": [...], "orders": [...]},
    "feedback": [...], "consents": [...]
  }
  ```
  **不得包含** `password_hash`、`wechat_openid`、`wechat_unionid`、`mini_openid`、session token。限流：`user:<id>:export` 10 分钟 3 次 → 429。
- `POST /api/me/deletion-request` body `{ confirm: "注销账号", reason?: str ≤200 }`：仅学生（管理员 403）；`confirm` 必须精确等于「注销账号」否则 422；已有 pending → 409「已有注销申请在处理中」；创建 pending，`scheduled_at = now + 7 天`；写日志 `account_deletion_request`；返回 `{ request }`。限流：`user:<id>:deletion` 10 分钟 5 次 → 429。
- `POST /api/me/deletion-request/cancel`：把 pending 置 `cancelled`（无 pending → 409「没有待处理的注销申请」）；写日志 `account_deletion_cancel`；返回 `{ request }`。
- 登录时检查（`wechat_exchange_ticket`、`wechat_mock_login`、`mini_login`）：用户 `deleted_at` 非空 → 403「账号已注销」；存在 pending 且 `scheduled_at <= now` → 先执行注销再返回 403「账号已注销」。
- 执行注销 `_finalize_deletion(tx, request_id, actor)`（事务内）：
  - 删除：`student_prefs`、`notes`、`favorites`、`mistakes`、`practice_session_items`（按该用户 session）、`practice_sessions`、`attempts`、`feedback`、`user_consents`、`sessions`、`user_entitlements`。
  - 保留（交易记录，去标识）：`orders`、`payment_events`（`user_id` 保留，用户行已匿名化）。
  - `users`：`username = '已注销用户_' || id`、`username_key = 'deleted:' || id`、`wechat_openid = NULL`、`wechat_unionid = NULL`、`mini_openid = NULL`、`avatar_url = NULL`、`phone = NULL`、`password_hash = NULL`、`disabled = 1`、`deleted_at = now`、`updated_at = now`。
  - `account_deletion_requests`：`status='completed'`、`completed_at=now`、`handled_by=actor`。
  - 写日志 `account_deleted`（actor = 管理员用户名或 `system`）。

### 3.3 登录限流与安全

- 限流辅助（`app/auth.py` 或 `app/core.py`，常量可被测试 `mock.patch.object` 覆盖）：
  - `LOGIN_FAIL_LIMIT = 5`、`LOGIN_FAIL_WINDOW = 900`、`LOGIN_LOCK_SECONDS = 900`（管理端账号维度）。
  - `LOGIN_IP_FAIL_LIMIT = 30`、`LOGIN_IP_WINDOW = 900`（管理端 IP 维度）。
  - `STUDENT_LOGIN_IP_LIMIT = 120`、`STUDENT_LOGIN_IP_WINDOW = 60`（学生登录 IP 维度）。
  - `EXPORT_LIMIT = 3`、`EXPORT_WINDOW = 600`；`DELETION_LIMIT = 5`、`DELETION_WINDOW = 600`。
  - `_rate_locked(tx, key)` → 剩余秒数或 0；`_rate_hit(tx, key, limit, window, lock)`；`_rate_clear(tx, key)`；每次写入顺手删除 24 小时前的过期记录。
- 管理端登录 `POST /api/auth/admin/login`（`password_login(identifier, password, ip)`）：
  - 先查 `admin:<sha256(identifier.strip().lower())>` 与 `ip:<ip>` 是否锁定 → 429，文案「登录失败次数过多，请 X 分钟后再试」（含剩余分钟，向上取整）。
  - 失败（账号不存在或密码错）：两个 key 各 `_rate_hit`；若本次触发锁定 → 429 同上文案；否则 401「用户名或密码错误」。
  - 成功：清除 `admin:` key；返回结构不变。
  - IP 取值：`config.trust_proxy()` 为真（`XIAOJU_TRUST_PROXY=1`）时取 `X-Forwarded-For` 第一段，否则 `request.client.host`。
- 学生登录（`mock-login`、`mini-login`、`exchange`）：按 `ip:<ip>` 计数，超过 `STUDENT_LOGIN_IP_LIMIT` → 429「操作过于频繁，请稍后再试」。
- 安全响应头中间件（所有响应）：`X-Content-Type-Options: nosniff`、`Referrer-Policy: strict-origin-when-cross-origin`、`X-Frame-Options: SAMEORIGIN`、`Permissions-Policy: camera=(), microphone=(), geolocation=()`。

### 3.4 微信小程序登录

- `config.py`：新增 `env()`（读 `XIAOJU_ENV`，默认 `development`；`production` 为生产）、`is_production()`、`trust_proxy()`；`APP_VERSION` 更新为 `"0.2.0"`。
- `GET /api/auth/wechat/mini/config`（公开）→ `{ enabled: bool, mock: bool }`（不返回 appId/secret）。
- `POST /api/auth/wechat/mini-login` body `{ code: str, mockWxid?: str }`：
  - 已配置 `WECHAT_MINI_APP_ID` / `WECHAT_MINI_APP_SECRET`：调用 `_mini_code2session(code)`（`urllib.request`，`https://api.weixin.qq.com/sns/jscode2session?appid=...&secret=...&js_code=...&grant_type=authorization_code`，超时 5 秒）→ `openid`、`unionid`（**不保存 session_key**）。errcode 40029/40163 → 401「微信登录凭证无效或已过期，请重试」；其他 errcode → 401「微信登录失败」；网络/超时 → 502「微信登录服务暂不可用，请稍后重试」。成功返回 `{ token, expiresAt, user, isNew, mode: "wechat", mini: true }`。
  - 未配置：`is_production()` → 503「微信小程序登录未配置」；否则 mock 模式：`mockWxid` 必填（`validate_wxid`），`mini_openid = "mockmini:" + wxid`，返回 `{ token, expiresAt, user, isNew, mode: "mock", mini: true }`。
  - 建号/登录复用 `_upsert_wechat_student(tx, openid, unionid=None, avatar_url=None, source="web")`：`source="mini"` 用 `mini_openid` 列，`source="web"` 用 `wechat_openid` 列；`unionid` 非空且已有用户绑定该 `wechat_unionid` 时复用该用户（网页与小程序同一开放平台账号下打通）；否则按对应 openid 查找/新建。`public_user` 不返回任何 openid。
- 生产守卫：`is_production()` 时 `POST /api/auth/wechat/mock-login` → 403「生产环境已禁用模拟登录」；`POST /api/membership/orders/{id}/mock-pay` → 403「生产环境已禁用测试支付」；`/api/admin/system` 的 `config` 中 `wechatWeb.mock` / `wechatMini.mock` / `payment.mode` 如实反映。

### 3.5 管理端：合规与安全 / 注销申请

- `GET /api/admin/compliance` →
  ```json
  {
    "environment": {"env": "development", "version": "0.2.0", "production": false,
      "checks": [{"key": "env", "label": "运行环境", "ok": false, "hint": "生产环境需设置 XIAOJU_ENV=production"}, ...]},
    "docs": [{"type": "terms", "title": "用户协议", "version": "2026-12-28", "updatedAt": "...", "agreedUsers": 2}],
    "consent": {"students": 2, "allAgreed": 2, "enforced": false},
    "deletion": {"pending": 1, "completed": 0, "cancelled": 0},
    "locks": [{"key": "admin:ab12…", "kind": "admin", "label": "管理员登录 · 账号尾号 ab12cd", "count": 5, "lockedUntil": "...", "remainingSeconds": 840}],
    "settings": {"consent_enforced": false, "contact_info": ""}
  }
  ```
  `checks` 至少包含：运行环境（production）、微信网页登录、微信小程序登录、微信支付、联系信息（`contact_info` 非空）、强制同意（`consent_enforced=1`）、HTTPS 回调域名（`WECHAT_REDIRECT_URI` 以 `https://` 开头）、数据目录可写、备份目录存在。
- `POST /api/admin/compliance/unlock` body `{ key }`：删除该限流记录；写日志 `rate_limit_unlock`；返回 `{ ok: true }`。
- `GET /api/admin/deletion-requests?status=pending|completed|cancelled|all`（默认 `all`）→ `{ items: [{id, userId, username, requestedAt, scheduledAt, status, reason, handledBy, completedAt, cancelledAt}], counts: {pending, completed, cancelled} }`。
- `POST /api/admin/deletion-requests/{id}/execute`：仅 pending（否则 409）；调用 `_finalize_deletion`；写日志 `account_deleted`；返回 `{ request }`。
- `POST /api/admin/deletion-requests/{id}/cancel`：仅 pending（否则 409）；置 `cancelled`、`cancelled_at`、`handled_by`；写日志 `account_deletion_cancel`；返回 `{ request }`。
- `GET /api/admin/system` 扩展：`settings` 增加 `consent_enforced`、`contact_info`；`environment` 增加 `env`、`production`、`checks`（与 `/api/admin/compliance` 同源）。
- `PUT /api/admin/system/settings` 扩展：支持 `consent_enforced`（bool）、`contact_info`（str ≤200 字）；返回包含 5 项设置。

## 4. 后台页面方案（对齐效果图）

### 4.1 侧栏导航（新增 2 项）

- 用户管理组：用户列表 / 反馈管理 / **注销申请**（待处理数徽标）。
- 系统管理组：管理员账号 / 系统设置 / **合规与安全**。
- 路由：`#/deletion-requests`、`#/compliance`（沿用现有 hash 路由与刷新保留）。

### 4.2 注销申请（`admin-deletion-p3b.png`）

- 页头「注销申请」+ 副标题「学生提交的账号注销申请；7 天冷静期内可撤销，到期或管理员可立即执行」。
- KPI：待处理 / 已完成 / 已撤销 / 冷静期（7 天）。
- 筛选：全部 / 待处理 / 已完成 / 已撤销；表格列：用户（用户名 + ID）、申请时间、计划执行时间、原因、状态 chip、操作（待处理：「立即执行」「撤销申请」；其他：—）。
- 提示条：执行注销将删除学习数据与同意记录、匿名化账号（`已注销用户_<id>`），订单与支付记录按法规保留（去标识）。
- 操作前二次确认（立即执行需确认文案）。

### 4.3 合规与安全（`admin-compliance-p3b.png`）

- 页头「合规与安全」+ 副标题「合规文档版本、用户同意统计、登录限流与部署环境检查」。
- KPI：合规文档（3 篇 · 版本 2026-12-28）、已同意用户（x / y）、待处理注销申请、当前登录锁定数。
- 部署环境检查面板：每项一行（状态 ✓ / 待办 chip + 说明）；非生产环境顶部提示「当前为测试/开发环境，生产部署请设置 XIAOJU_ENV=production」。
- 合规文档与同意面板：表格（文档、版本、更新时间、已同意人数、操作「查看」→ 打开文档预览/新窗口 `/api/legal/docs/{type}`）；强制同意开关与联系信息输入（保存调用 `PUT /api/admin/system/settings`）。
- 登录限流面板：表格（类型、标识、失败次数、锁定至、剩余、操作「解锁」→ `POST /api/admin/compliance/unlock`）；无锁定时显示「当前没有登录锁定」。

### 4.4 登录页锁定提示（`admin-login-lock-p3b.png`）

- 登录失败达到阈值后，错误条显示「登录失败次数过多，请 14 分钟后再试」；登录按钮禁用并倒计时（或提示稍后重试）；不显示账号是否存在。
- 未锁定时连续失败 1–4 次仍显示「用户名或密码错误」，可在错误条下方提示「连续失败 5 次将锁定 15 分钟」。

## 5. 学生端页面方案（对齐效果图）

### 5.1 首次登录合规同意（`student-consent-p3b.png`）

- 登录成功后调用 `GET /api/me/account`；`allAgreed=false` 时显示全屏同意页（不可跳过）：
  - 顶部品牌 mark + 「欢迎使用小橘练习」；说明「为了提供练习与学习记录服务，请先阅读并同意以下文档」。
  - 文档列表：用户协议 / 隐私政策 / 未成年人保护与监护人须知（标题、版本、摘要、「查看」→ 打开文档页）。
  - 勾选行「我已阅读并同意上述文档」（默认不勾选；点击「同意并继续」时未勾选则提示并抖动/高亮）。
  - 主按钮「同意并继续」→ `POST /api/legal/consent {doc_types:["terms","privacy","minor"]}` → 进入首页；次按钮「暂不同意，退出登录」→ 调 `/api/auth/logout` 回到登录页。
  - 底部小字：不收集手机号与微信昵称；可在「我的 → 账号与数据」导出或注销账号。
- 登录页（`LoginView`）底部增加「登录即表示同意《用户协议》和《隐私政策》」，可点击查看文档。

### 5.2 合规文档页（`student-legal-p3b.png`）

- 全屏子视图（带返回按钮，不显示底部导航）：标题、版本与生效日期、章节（小标题 + 正文段落）、底部按钮「我已知晓」。
- 从同意页、「我的 → 账号与数据」、登录页链接进入；支持 `terms / privacy / minor` 三篇。

### 5.3 账号与数据（`student-account-p3b.png`）

- 从「我的」进入的全屏子视图：
  - 数据导出卡：说明「导出你的账号资料、学习记录、订单与同意记录（JSON，不含密码与微信标识）」+ 按钮「导出我的数据」→ 调 `GET /api/me/export` 触发浏览器下载（或新窗口打开）。
  - 注销账号卡：说明「提交后 7 天内可撤销；到期或管理员执行后，学习数据与同意记录将被删除，账号匿名化，订单与支付记录按法规保留」；无申请时红色按钮「申请注销账号」→ 确认弹窗（输入「注销账号」+ 可选原因）→ 提交；有 pending 时显示状态条「注销申请已提交，将于 YYYY-MM-DD 执行」+「撤销注销申请」按钮；已注销/已撤销显示对应状态。
  - 同意记录卡：三篇文档的版本、同意状态与时间。
  - 合规文档卡：三篇文档入口（用户协议 / 隐私政策 / 未成年人保护）。
- 「我的」页新增「账号与数据」入口；若存在 pending 注销申请，在「我的」顶部显示提示条「账号注销申请处理中，点击查看」。

## 6. 微信小程序骨架（`miniprogram/`）

原生微信小程序（WXML/WXSS/JS/JSON，不依赖 npm），复用同一套后端 API；`miniprogram/README.md` 写明：**未在微信开发者工具/真机验证**，需人工导入并配置服务器域名后联调；不包含小程序支付（`wx.requestPayment` 需商户资质，未接入）。

- `project.config.json`（`appid: "touristappid"` 占位、`compileType: "miniprogram"`）、`sitemap.json`、`app.js`（`globalData.baseUrl`、token 读写）、`app.json`（页面注册 + 窗口配置）、`app.wxss`（品牌色与 H5 一致：`#00795f` / `#ff9d2e` / `#f7faf8`）。
- `utils/api.js`：`wx.request` 封装（baseUrl、`Authorization: Bearer`、401 清 token 回登录页、错误 toast）。
- 页面（8 个）：
  1. `pages/login/login`：`wx.login` 取 code → `POST /api/auth/wechat/mini-login`；未配置时显示测试模式输入模拟身份（`mockWxid`）；勾选同意（链接到 legal 页）；登录成功存 token。
  2. `pages/home/home`：`GET /api/home` 欢迎语与继续练习；学科/知识点入口（简化：按 `/api/meta` 展示年级学科，点击创建练习会话）。
  3. `pages/practice/practice`：`POST /api/practice/sessions` → 展示题目与选项 → `POST /api/practice/sessions/{id}/answers` → 下一题/结束。
  4. `pages/result/result`：`GET /api/practice/sessions/{id}/result` 展示正确数/总题数/正确率。
  5. `pages/profile/profile`：用户信息、会员卡（进 membership）、意见反馈（文本提交 `POST /api/feedback`）、账号与数据（进 account）、退出登录。
  6. `pages/membership/membership`：`GET /api/membership/plans`、下单、mock 模式测试支付（标注「测试模式 · 不会真实扣款」）、订单列表。
  7. `pages/legal/legal`：`GET /api/legal/docs` 列表 + `GET /api/legal/docs/{type}` 正文 + 同意按钮（`POST /api/legal/consent`）。
  8. `pages/account/account`：同意记录、数据导出（`GET /api/me/export` → 写入 `wx.env.USER_DATA_PATH/xiaoju-export.json` 并提示路径）、注销申请/撤销（`POST /api/me/deletion-request`、`/cancel`）。

## 7. 正式部署准备（`deploy/` 与文档）

- `deploy/README.md`：Linux 部署步骤（Python 3.12 venv、`pip install -r requirements.txt`、`XIAOJU_ENV=production`、systemd、Nginx + HTTPS 证书、备份 cron、日志、健康检查、升级与回滚、常见问题）。
- `deploy/xiaoju.service`：systemd unit（`User=xiaoju`、`WorkingDirectory=/opt/xiaoju/后端/server`、`EnvironmentFile=/etc/xiaoju/xiaoju.env`、`ExecStart=.../uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`、`Restart=always`）。
- `deploy/nginx.conf.example`：80→443 跳转、443 TLS、反代 `127.0.0.1:8000`（含 `X-Forwarded-For`/`X-Forwarded-Proto`）、`client_max_body_size 2m`、gzip、静态资源缓存、安全头。
- `deploy/xiaoju.env.example`：全部环境变量与注释（`XIAOJU_ENV`、`XIAOJU_DATA_DIR`、`XIAOJU_DB`、`XIAOJU_TRUST_PROXY`、`WECHAT_APP_ID/SECRET/REDIRECT_URI`、`WECHAT_MINI_APP_ID/SECRET`、`WECHAT_PAY_*`、`ZHIPU_API_KEY`），标注哪些生产必填。
- `deploy/backup.sh`：Linux 在线备份（`python3` 调 `sqlite3` 备份 API 到 `backups/xiaoju-cron-<ts>.db`，保留 14 天），附 cron 示例 `0 3 * * *`。
- `docs/PostgreSQL迁移说明.md`：SQLite 适用边界（单机、小流量）、迁移到 PostgreSQL 的步骤与差异点（类型映射、`AUTOINCREMENT`→`IDENTITY/SERIAL`、`INSERT OR IGNORE`→`ON CONFLICT DO NOTHING`、时间字段 TEXT ISO、布尔 0/1、`PRAGMA`/`sqlite_master` 替换、连接池、并发写入、压测）、明确「本轮未实现 PG 驱动与迁移脚本，正式上线前完成并压测」。

## 8. 合规核验清单（`docs/合规核验清单.md`）

按类别逐项列出：事项 | 现状（已实现 / 待人工办理 / 不适用）| 说明与所需材料 | 备注。至少覆盖：

- 主体与备案：ICP 备案、公安联网备案、微信小程序备案与主体认证、微信开放平台网站应用审核、小程序类目（教育）资质。
- 协议与隐私：隐私政策、用户协议、未成年人保护规则、同意记录与版本化、数据导出、账号注销、最小化收集说明。
- 支付与商业：微信支付商户号与签约、费率与结算、退款与对账、明码标价、发票、测试模式与真实支付切换条件。
- AI 与内容：生成式 AI 相关合规与内容标识（AI 解析需标注）、免费模型商用许可与额度核实、内容审核与纠错机制。
- 数据安全：HTTPS、密码哈希（PBKDF2）、最小权限、日志留存（≥6 个月）、备份与恢复演练、访问控制、等保（如需）。
- 运营：客服与投诉渠道、公告、价格公示、上线前 Go/No-Go 检查表（`XIAOJU_ENV=production`、真实微信参数、HTTPS 域名、`contact_info` 已填写、`consent_enforced=1`、备份 cron、真实支付接入或关闭会员功能、监控告警）。

每项标注「需运营方/法务人工确认，以平台与监管最新要求为准」；不得把未办理事项写成已完成。

## 9. 验证与验收清单

1. **备份与迁移**：迁移前备份真实库到 `后端/data/backups/`；迁移只在隔离库测试；重启 8000 时 `init_db()` 幂等执行（新增 3 表 + `users.mini_openid` / `users.deleted_at` 列 + 索引 + 2 项设置），不得删除/修改现有题目、用户、答题记录。
2. **后端单测**（新增 `tests/test_p3b.py`，隔离临时库）：迁移幂等；合规文档公开访问与 404；同意记录幂等与版本升级；强制同意开关（0 不拦截 / 1 拦截 403）；数据导出内容与脱敏（不含 openid/密码/token）与限流；注销申请校验/重复/撤销/到期登录自动执行/管理员执行与撤销/数据删除与匿名化/订单保留；管理端登录失败锁定（账号 5 次、IP 30 次、正确密码在锁定期也 429、其他账号不受影响、成功清零、解锁接口）；学生登录 IP 限流；小程序登录 mock 模式/复用/unionid 打通/真实模式（patch `_mini_code2session`）/错误码/网络错误/生产 503；生产守卫（mock-login 403、mock-pay 403）；安全响应头；`/api/admin/compliance` 与系统设置扩展；原有 78 项全部保留通过。
3. **E2E**（隔离临时库 + 8010，更新 `ui.mjs`）：登录 helper 处理首次登录同意页（勾选并继续），原有 P0–P3-A 断言全部保留通过；新增 P3-B 断言：同意页与三篇文档页、同意记录、账号与数据页导出（接口 200 + 附件头）、注销申请→状态条→撤销、后台「注销申请」与「合规与安全」视图、强制同意开关、管理端登录失败锁定提示（用独立测试管理员账号，测试后解锁）、小程序 mini-login mock 接口；跑完释放 8010，日志写 `e2e-run.log`。
4. **前端构建**：`cd D:\初中\web; npm run build`（`vue-tsc` + `vite build`）通过，产物更新到 `web/dist`。
5. **截图**：新增 59 起（59-student-consent-p3b、60-student-legal-p3b、61-student-account-p3b、62-admin-deletion-p3b、63-admin-compliance-p3b、64-admin-login-lock-p3b），重拍受影响的侧栏/我的页截图；逐张查看确认正常。
6. **文档**：`README.md`、`后端/README.md`、`docs/UI-优化方案.md`、`docs/开发进度.md` 更新 P3-B 内容（新表、新接口、新视图、测试、截图、真实库快照、回滚、部署与合规清单入口）。
7. **重启 8000 并只读验证**：`/api/health` 200 且仍为 `{"status":"ok"}`、`/api/home` 401、`/api/overview` 401、`/api/auth/wechat/config` → `{"enabled":false,"mock":true}`、`/api/legal/docs` 200、`/api/auth/wechat/mini/config` → `{"enabled":false,"mock":true}`、`/` 与 `/admin` 200、新接口无 token 401（`/api/me/account`、`/api/me/export`、`/api/me/deletion-request`、`/api/admin/compliance`、`/api/admin/deletion-requests`）。
8. **真实库只读核对**：原有计数不变（questions 348、notes 78、attempts 89、favorites 10、mistakes 6、review_log 33、users 2、sessions 5、question_versions 348、ai_models 2、membership_plans 3、orders 0、payment_events 0、user_entitlements 0、feedback 0）；新增 `user_consents 0`、`account_deletion_requests 0`、`auth_rate_limits 0`；`users.mini_openid` / `users.deleted_at` 全为 NULL；`app_settings` 7→9（新增 `consent_enforced=0`、`contact_info=''`）。
9. **git**：只 `git add` 相关文件（排除 `后端/data`、`.env`、`.venv`、`node_modules`、`.stage`、`后端/uploads`）→ `git commit`（如 `feat(p3b): 合规文档与同意/数据导出与注销/登录限流/小程序登录与骨架/部署与合规清单`）→ `git push origin main`；确认 `git status` 干净、`git log origin/main..HEAD` 为空。
10. **汇报**：完成项、改动文件、数据库变更、单测与 E2E PASS 数、截图清单、8000 验证、真实库计数、commit hash 与推送状态、遗留问题（真实微信登录/小程序/支付未联网验证、备案与资质待人工办理）。

## 10. 硬约束

- **合规诚实**：合规文档内容必须与实际功能一致，不得写「已备案」「已通过等保」「已接入微信支付」等未完成事项；`contact_info` 为空时显示「待运营方填写」，生产检查项标红；合规核验清单逐项标注状态，不把待办写成已完成。
- **注销与数据**：注销必须真正删除学习数据与同意记录并匿名化账号；订单与支付记录保留但去标识；7 天冷静期内可撤销；到期登录自动执行；管理员可立即执行/撤销；不得物理删除 `users` 行（订单外键）。
- **限流**：管理端登录失败锁定按账号 + IP 双维度；锁定期内即使密码正确也返回 429；成功登录清零；不得泄露账号是否存在；测试用独立账号，避免锁住主管理员。
- **生产守卫**：`XIAOJU_ENV=production` 时禁用 mock-login 与 mock-pay；小程序登录未配置时生产返回 503；不得伪造真实微信登录/支付成功。
- **兼容**：`/api/health`、`/api/meta`、`/api/auth/wechat/config` 响应结构不变；`consent_enforced` 默认 0，不拦截旧测试；原有 78 项单测与 P0–P3-A E2E 断言全部保留通过。
- 真实库只读（测试用隔离临时库 + 8010）；不新增第三方依赖（Python 标准库；admin 单文件原生 JS/CSS；学生端沿用 Vue 3 + Vite；小程序原生）；不造假按钮/假数据/假统计；不改项目名/品牌色/定位；不提交 `后端/data`、`.env`、`.venv`、`node_modules`、`.stage`、`后端/uploads`；不 force push。

## 11. 效果图索引

| 页面 | 效果图 |
|---|---|
| 后台 · 合规与安全 | `docs/mockups/admin-compliance-p3b.png` |
| 后台 · 注销申请 | `docs/mockups/admin-deletion-p3b.png` |
| 后台 · 登录锁定提示 | `docs/mockups/admin-login-lock-p3b.png` |
| 学生端 · 首次登录合规同意 | `docs/mockups/student-consent-p3b.png` |
| 学生端 · 合规文档页 | `docs/mockups/student-legal-p3b.png` |
| 学生端 · 账号与数据 | `docs/mockups/student-account-p3b.png` |
| 微信小程序骨架（登录 / 首页 / 我的） | `docs/mockups/miniprogram-p3b.png` |
