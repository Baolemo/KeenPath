# 后端 · 管理后台 · 数据库

本目录是「小橘练习」的后端管理部分：FastAPI 服务、运营管理后台源码、SQLite 数据库，以及你上传的《初中后台补充开发包》（正式版设计参考）。

```text
D:\初中\后端
├─ admin\index.html            运营管理后台源码（单文件原生 HTML + JS，无构建步骤）
├─ server\                     FastAPI 后端源码
│  ├─ app\config.py            路径、数据目录配置（XIAOJU_DATA_DIR / XIAOJU_DB）、.env 加载与微信参数（WECHAT_APP_ID / WECHAT_APP_SECRET / WECHAT_REDIRECT_URI）
│  ├─ app\db.py                SQLite 表结构、连接与旧库自动迁移
│  ├─ app\auth.py              账号：微信 OAuth2 / 测试模式模拟登录、一次性 state 与 ticket、密码哈希（仅管理员）、会话 token、随机用户名、改名
│  ├─ app\core.py              导入、组卷乱序、判分、错题/收藏、审核上架、日志、首页概览（get_overview）、学习偏好（get_prefs/set_prefs）、练习会话（create_session/get_session/submit_session_answer/get_session_result/get_active_session/abandon_session）、首页摘要（get_home）
│  ├─ app\main.py              路由、鉴权（含只读 /api/overview 与 P0 /api/prefs、/api/home、/api/practice/sessions 系列）、静态托管（/ 学生端、/admin 后台、/wechat/callback 回调落地页）
│  ├─ app\import_bank.py       题库导入命令行
│  ├─ tests\test_api.py        接口测试（30 项，使用临时数据目录，不碰真实库）
│  ├─ seed\                    种子题库 bank.json、notes.json
│  ├─ .env.example             微信登录参数模板（复制为 .env 后填写真实值；.env 不要外发）
│  ├─ requirements.txt
│  └─ .venv\                   虚拟环境（用系统 Python 3.13 创建）
├─ data\                       运行数据（不入库）
│  ├─ xiaoju.db                SQLite 数据库（含账号、微信登录 state/ticket、会话）
│  └─ server.log / server.err.log  服务日志
├─ 初中后台开发包\              从 uploads\初中后台.zip 解压出的原始设计包
│  ├─ README.md                补充包说明
│  ├─ 01-后台功能与开发任务.md
│  ├─ 02-数据库设计与事务.md
│  ├─ 03-用户端联调接口.md
│  ├─ schema.sql               PostgreSQL 16+ 建表脚本（正式版用）
│  └─ admin-preview.html       静态后台布局原型（演示数据，不能直接运行）
└─ uploads\初中后台.zip         你上传的原始压缩包（保留不动）
```

## 启动与测试

```powershell
cd D:\初中\后端\server
$env:PYTHONUTF8 = "1"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 接口测试
.venv\Scripts\python -m unittest discover -s tests

# 重新导入题库（新题待审未上架；内容变化的已上架题自动退回待审并下架）
.venv\Scripts\python -m app.import_bank --dir seed
```

- 学生端页面：<http://127.0.0.1:8000/>（来自 `D:\初中\web\dist`）
- 管理后台：<http://127.0.0.1:8000/admin>（来自 `admin\index.html`）
- 接口文档：<http://127.0.0.1:8000/api/docs>

## 管理后台怎么改

`admin\index.html` 是唯一源码文件，HTML、CSS、JS 都在里面，改完直接刷新浏览器即可，无需构建或重启后端。
页面通过 `/api/admin/*` 接口工作，请求头统一带 `Authorization: Bearer <token>`（登录后 token 保存在当前标签页的 sessionStorage，键名 `xiaoju_admin_token`；任何接口返回 401 就清掉会话回到登录页）。

布局与交互（本轮 UI / 交互优化后）：

- **整体框架**：深绿渐变侧栏（230px，品牌 mark +「小橘练习 · 管理后台 · 测试版」、四个导航项与数量徽标、底部管理员账号菜单）+ 白色顶栏（面包屑「管理后台 / 当前视图」、「查看学生端 ↗」、「账号设置」）+ 主区。四个视图用 hash 路由切换，不整页刷新：`#/overview` 概览、`#/review` 题目审核、`#/subjects` 学科与上架、`#/logs` 操作日志；刷新后保留当前视图，未知 hash 由 `hashchange` 统一规范回 `#/overview`。未登录或非管理员仍回到登录 / 创建管理员页。
- **概览**：4 个可点击 KPI 卡（题库总数 / 待审核 / 已上架 / 已驳回）+「各年级学科上架进度」表（年级下拉选择器：全部 / 七 / 八 / 九 4 项始终显示，每项带「学科 · 题数 · 已上架」统计；右对齐、默认前 8 行、行内通过并上架 / 下架、「查看全部 N 个学科」）+「审核待办」卡（待审核数、去审核题目、按学科批量处理、待审核最多的前 3 个学科）+「最近操作」时间线（`/api/admin/logs?limit=5`）。数据取 `/api/admin/summary` 的 `totals` 与 `groups`，不新增后台接口。
- **题目审核**：状态标签（全部 / 待审核 / 已通过 / 已驳回 / 已上架，数量来自 summary）+ 年级 / 学科联动下拉 + 搜索 + 查询 / 重置；批量操作行沿用 `POST /api/admin/batch`（approve_publish / approve / unpublish / reset / reject）；左侧题目列表（每页 20）+ 右侧 440px 题目详情抽屉。
- **题目详情抽屉**：展示年级·学科、审核 / 上架状态、题目 ID、知识点与题型、题干、4 个选项（题库原始顺序，正确选项高亮）、解析、学习提示、审核备注框；底部 4 个等宽按钮「通过并上架 / 仅通过 / 驳回 / 下架」，分别调用 `POST /api/admin/questions/{id}/review`（approve / reject，带备注）与 `POST /api/admin/questions/{id}/publish`；操作后刷新列表、计数与徽标，当前页被清空时回退到上一页并保留当前筛选。
- **学科与上架**：年级下拉选择器（与概览同口径的 4 项统计，左对齐）+ 搜索学科，展示全部学科行（题数、待审核、已通过未上架、已驳回、已上架、上架进度条、行内通过并上架 / 下架）。
- **年级下拉选择器（`#dashGradeTabs` 概览 / `#subjTabs` 学科与上架，见 `docs\UI-优化方案-年级下拉.md`）**：外层 id 保留，内部由 `renderGradeSelect()` 重写为 `.asel`（原生 JS + 内联 SVG，零依赖）；`GRADE_OPTIONS` 固定 all / 7 / 8 / 9 四项始终显示，`gradeStats()` 从 `/api/admin/summary` 计算「学科数 · 题数 · 已上架」（全部 = 汇总 `groups.length` / 各 `g.total` 之和 / `totals.published`；某年级 = 该年级各组之和）。触发器高 38px，只显示「年级 + 学科数 · 题数」；菜单宽 312px，选项才带「· 已上架 K」，概览右对齐、学科页左对齐；同一时刻只开一个下拉，支持 ↑/↓、Home/End、Enter/Space、Esc（在设置 / 账号菜单之后、抽屉之前处理）、Tab 与点击面板外关闭，选中后重绘并聚焦新触发器；继续沿用 `state.dashGrade` / `state.subjGrade` 与原切换逻辑。两个面板不再用内联 `overflow:hidden` 裁剪菜单（改为给 `.panel > .tbl-wrap:last-child` 补底部圆角），避免下拉被面板裁掉；题目审核里的 `#fGrade` / `#bGrade` 原生下拉保持不变。
- **操作日志**：动作筛选 chips（全部 / 上架 / 下架 / 审核通过 / 驳回 / 批量操作 / 其他）+「刷新」，表格显示本地时间（精确到分钟）、操作人、动作标签、题目 ID、备注 / 详情，取 `/api/admin/logs?limit=100`。
- **响应式断点**：1180px（概览两列收窄）、1080px（侧栏收起为顶部横向导航条）、900px（题目详情抽屉改为全屏覆盖层，带关闭按钮）、640px（KPI 与表格的窄屏排布）。

学生端首页用的只读接口 `GET /api/overview`（`server\app\main.py` + `core.get_overview`）：

- 只读，不改动任何已有接口与数据结构；学生登录 Bearer 必需（未登录 401，管理员 token 返回 403「请使用学生账号登录」）。
- 返回字段：`today`（`attempts` / `correct` 为本地日期今天的答题数与答对数，`goal` 固定 15 = `DAILY_GOAL`）、`streakDays`（按本地日期去重从今天往前数连续答题天数，今天未练则从昨天开始数）、`totals` / `mistakeCount` / `favoriteCount`（与 `/api/stats` 同口径）、`subjects`（只列已上架题目数 > 0 的年级 + 学科：`total` 已上架题数、`attempted` 该生答过的不同已上架题数）、`recent`（最近 5 条答题记录，含年级 / 学科 / 知识点 / 对错 / 时间，题目已下架也返回）。

## P0 学习偏好、练习会话与首页（学生端）

P0 在学生端新增 9 个接口，全部要求学生学习 token（未登录 401，管理员 token 403），实现在 `app/main.py` 路由 + `app/core.py`：

- `GET /api/prefs`：当前生效的学习偏好，返回状态 `saved`（已保存）/ `derived`（老账号无偏好，沿用上次答题的年级学科）/ `onboarding`（需要首次设置）。
- `PUT /api/prefs`：保存年级 + 首选学科；只接受当前有已上架题目的组合，校验不通过返回 422。
- `GET /api/home`：首页只读汇总（prefs、catalog、hasRecords、overview、suggestion、activeSession 等），不创建会话、不写学习数据。
- `POST /api/practice/sessions`：创建练习会话并冻结题序（`grade` / `subject` / `topics` / `count` / `order`：`random` 或 `order`）；该生之前未完成的会话标记为 `abandoned`。
- `GET /api/practice/sessions/active`：当前未完成会话摘要（只读，可为 null）。
- `GET /api/practice/sessions/{session_id}`：恢复指定会话（只读，不自动提交答案；非本人 404）。
- `POST /api/practice/sessions/{session_id}/answers`：提交会话题目答案；同会话同题只记一次分，重复提交 / 重试返回首次判分结果；写入的 `attempts` 带 `session_id`。
- `POST /api/practice/sessions/{session_id}/abandon`：放弃未完成会话（已作答记录保留）。
- `GET /api/practice/sessions/{session_id}/result`：完成结果（题量、答对 / 答错、正确率、用时、知识点掌握情况、错题列表）。

原 `GET /api/overview` 保留只读；学科数量统计改为按已上架题目去重动态计算。
后端接口测试共 30 项（原有 23 项 + P0 新增 `test_p0_*` 7 项，隔离临时库运行、不碰真实库；未改动测试断言）；隔离临时库 + 8010 的浏览器 E2E PASS 423 项断言（第 0–19 节全部通过）。

## 登录与账号（学生端微信登录，管理后台用户名或手机号 + 密码）

学生端只保留微信登录；手机号验证码登录、学生账号密码登录与「设置密码」入口已移除，相关接口（`/api/auth/code`、`/api/auth/student/login`、`/api/auth/student/code-login`、`/api/auth/admin/code-login`）已下线（404），`verification_codes` 表已删除。

### 学生端：微信登录

- **两种状态由环境变量决定**：`config.wechat_config()` 每次请求动态读取 `WECHAT_APP_ID` / `WECHAT_APP_SECRET` / `WECHAT_REDIRECT_URI`（读取 `D:\初中\.env` 与 `server\.env`，后者优先，只补充尚未存在的环境变量）。`WECHAT_APP_ID` 与 `WECHAT_APP_SECRET` 都非空即视为「已配置」。
  - **未配置（默认）**：`GET /api/auth/wechat/config` 返回 `{"enabled":false,"mock":true}`，学生端显示「测试模式·模拟微信登录」。前端先 `POST /api/auth/wechat/authorize` 拿一次性 state，再 `POST /api/auth/wechat/mock-login {state, wxid}` 登录；`wxid` 为 2–64 位字母、数字、下划线、点或短横线，服务端映射为 `mock:<wxid>` 作为 openid，同一 `wxid` 始终对应同一学生账号。
  - **已配置**：`config` 返回 `{"enabled":true,"mock":false,"appId":"..."}`，`authorize` 返回微信扫码授权 URL（`https://open.weixin.qq.com/connect/qrconnect?appid=...&redirect_uri=...&response_type=code&scope=snsapi_login&state=...#wechat_redirect`）；此时 `mock-login` 一律 404（且不消耗 state）；缺少 `WECHAT_REDIRECT_URI` 时 `authorize` 返回 503「配置不完整」。
- **真实回调链路**：微信回调 `GET /api/auth/wechat/callback?code=&state=` → 校验并消费 state（5 分钟有效、一次性、`mock` / `oauth` 模式隔离）→ 用 `code` 调 `sns/oauth2/access_token` 与 `sns/userinfo` 换 `openid / unionid / headimgurl` → 按 `openid` 自动注册或登录（新学生随机用户名「小橘」+6 位数字，无手机号、无密码）→ 生成一次性 ticket（2 分钟有效，库里只存 SHA-256 哈希）→ 302 到 `/wechat/callback?ticket=...`；前端回调页再 `POST /api/auth/wechat/exchange {ticket}` 换取会话 token，并立即用 `history.replaceState` 清掉地址栏参数，**token 不进入 URL**。任何环节失败都 302 到 `/wechat/callback?error=<提示>`，由前端以提示条展示。
- **配置真实微信登录**：把 `server\.env.example` 复制为 `server\.env`（或项目根 `.env`），填写 `WECHAT_APP_ID`、`WECHAT_APP_SECRET`、`WECHAT_REDIRECT_URI=https://你的域名/api/auth/wechat/callback`，重启服务。微信开放平台该「网站应用」里配置的「授权回调域」须与 `WECHAT_REDIRECT_URI` 的域名一致。

### 管理后台：用户名或手机号 + 密码

- **首次使用**：库里没有管理员时，打开 `/admin` 引导「创建管理员账号」——管理员用户名（2–16 位中文、字母、数字或下划线，不能纯数字）+ 密码（8–64 位，含字母和数字）+ 可选手机号（填了之后可用手机号登录）。只允许创建一次，创建即登录；再次调用 `POST /api/auth/admin/setup` 返回 409。
- **之后登录**：`/admin` 只保留「用户名或手机号 + 密码」表单（`POST /api/auth/admin/login {identifier, password}`）。
- **账号设置**：顶栏「账号设置」可改用户名（`PUT /api/me/username`）、改密码（`PUT /api/me/password`，需原密码；改后该账号其他会话被注销，当前标签页保持登录）；「退出」调用 `POST /api/auth/logout` 注销服务端会话。
- **密码与会话**：密码用 PBKDF2-HMAC-SHA256（12 万次迭代、随机盐）哈希后保存，仅管理员有密码；会话 token 是 32 字节随机串，服务端只存 SHA-256 哈希，30 天过期。
- **角色隔离**：学生账号走管理员密码登录返回 403「这是学生账号，请到用户端使用微信登录」；学生账号调用 `PUT /api/me/password` 返回 403「学生账号使用微信登录，无需设置密码」；管理员账号不能从学生端微信登录（`mock-login` / `ticket` 兑换均限定 `role='student'`）。
- 登录相关接口：`GET /api/auth/wechat/config`、`POST /api/auth/wechat/authorize`、`GET /api/auth/wechat/callback`、`POST /api/auth/wechat/exchange`、`POST /api/auth/wechat/mock-login`（仅测试模式）、`POST /api/auth/admin/login`、`POST /api/auth/admin/setup`、`GET /api/auth/admin-setup-status`、`POST /api/auth/logout`、`GET /api/auth/me`、`PUT /api/me/username`、`PUT /api/me/password`（详见 `/api/docs`）。

## 数据库（Navicat 可直接打开）

- 文件：`D:\初中\后端\data\xiaoju.db`（SQLite 3）。
- Navicat Premium Lite 18：新建连接 → SQLite → 选择该文件 → 打开 `main`。服务运行时可只读查看；如需手工改数据，建议先停服务，改完再启动。
- 也可用命令行查看：在 `server` 目录下执行 `.venv\Scripts\python -m sqlite3 ..\data\xiaoju.db "select name from sqlite_master where type='table' order by name;"`（列出所有表）。
- 表：

| 表 | 用途 |
|---|---|
| `questions` | 题目：题干、选项（`choices_json`）、答案（选项 id）、解析、速记、`content_hash`、`review_status`（pending/approved/rejected）、`published`、审核备注、时间 |
| `notes` | 知识点速记 |
| `attempts` | 答题记录：学生、题目、当次选项顺序、所选选项、是否正确、`client_attempt_id`、`session_id`（P0 练习会话关联，旧记录为 NULL） |
| `mistakes` | 错题本（学生 + 题目，答错次数） |
| `favorites` | 收藏（学生 + 题目） |
| `review_log` | 后台操作日志：审核 / 上下架 / 批量动作、操作人（`actor`，管理员用户名）、备注、时间 |
| `users` | 账号：随机或自定义用户名（`username_key` 唯一、大小写不敏感）、手机号（唯一，可空；学生为空）、密码哈希（可空；仅管理员有）、角色 `student` / `admin`、`wechat_openid`（唯一；测试模式为 `mock:<wxid>`）、`wechat_unionid`、`avatar_url` |
| `sessions` | 登录会话：token 的 SHA-256 哈希（主键）、所属账号、创建 / 过期 / 最后活跃时间 |
| `wechat_states` | 微信登录一次性 state：`state`（主键）、`mode`（`mock` / `oauth`）、过期 / 消费 / 创建时间；5 分钟有效 |
| `wechat_tickets` | 回调落地页一次性 ticket：`ticket_hash`（主键，SHA-256）、所属账号、是否新账号、过期 / 消费 / 创建时间；2 分钟有效 |
| `student_prefs` | 学生学习偏好（每生一行）：`student_id`（主键）、`grade`、`subject`、`created_at` / `updated_at`；P0 新增 |
| `practice_sessions` | 练习会话：`id`、学生、年级 / 学科、`topics_json`、`order_mode`（random/order）、`total`、`status`（active/completed/abandoned）、`active_ms`、起止时间；仅点击开始练习时创建；P0 新增 |
| `practice_session_items` | 会话题序冻结表：`session_id + seq`（主键）、`question_id`（同会话唯一）、`content_hash`、`answered_at`、`chosen_id`、`is_correct`、`attempt_id`；每题只记一次分；P0 新增 |

> 旧的 `verification_codes` 表已删除。`init_db()` 启动时自动迁移旧库：旧 `users` 表缺少 `wechat_openid` 时在事务内重建（保留原有账号数据，放开手机号、密码非空限制），并清理过期的 state / ticket；迁移幂等。

> 表结构以 `server\app\db.py` 的 `SCHEMA` 为准（测试版 SQLite）；`初中后台开发包\schema.sql` 是正式版 PostgreSQL 设计，两者字段并不完全相同。

## 测试版现状说明

- 本目录是**测试版实现**：SQLite 单库、FastAPI 单体、原生 HTML 后台；`初中后台开发包\` 里的 PostgreSQL 双端 + worker + AI 审题方案**尚未实现**，仅作为正式版参考保留。
- 当前库中 348 题是批量上架的，**没有逐题人工审核**（审核备注已写明），正式使用前请在后台逐题复核。
- 学生端微信登录已按微信开放平台「网站应用」OAuth2 流程实现，但**尚未用真实微信参数联调**（单元测试里用 mock 替换了换码函数，E2E 里只验证了授权 URL 与测试模式；未实际访问微信服务器）。未配置 `WECHAT_APP_ID / WECHAT_APP_SECRET` 时运行在「测试模式·模拟微信登录」，只适合本地演示与内部测试；正式对外前需配置真实参数、部署到已备案的 HTTPS 公网域名（`127.0.0.1` 收不到微信回调）并完成联调。
- 真实库 `data\xiaoju.db` 现状（2026-12-28 收尾时只读核对，未写入/未删除/未修改）：questions 348（全部 `approved` 且 `published = 1`）、notes 78、attempts 84（`session_id` 列已存在，84 条全为 NULL）、favorites 10、mistakes 2、review_log 33、users 2（学生 `小橘679980` 与管理员 `Admin`）、sessions 5、wechat_states 1、wechat_tickets 0、student_prefs 1、practice_sessions 0、practice_session_items 0。其中 `student_prefs` 1 条为小橘679980 在真实站点保存的七年级 / 生物学偏好（`created_at` 2026-12-28T01:18:53+00:00，本地 09:18:53）；`wechat_states` 1 条为同一用户本地 09:44 在真实站点模拟微信登录产生的待过期一次性 state（`mode=mock`，5 分钟有效，启动时 `init_db()` 按设计清理过期记录，见 `server\app\db.py`），不是测试数据。sessions 5 为旧会话过期清理一条 + 新登录一条的结果。接口测试与端到端测试都使用隔离的临时数据目录，不会写入真实库。
- 旧的匿名学生记录（`attempts` 等表里 `student_id` 为旧设备 ID 的数据）仍保留在库中，但不会归到新注册的账号名下。

## 重启与回滚

- **重启后端**（Windows / PowerShell）：先停占用 8000 的进程，再以隐藏窗口后台启动并重定向日志：

  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
  cd D:\初中\后端\server
  $env:PYTHONUTF8 = "1"
  Start-Process -FilePath ".venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000" -WorkingDirectory "D:\初中\后端\server" -RedirectStandardOutput "..\data\server.log" -RedirectStandardError "..\data\server.err.log" -WindowStyle Hidden
  ```

  只读自检：`GET /api/health` 200；无 token 访问 `/api/home`、`/api/overview` 返回 401；`/api/auth/wechat/config` 返回 `{"enabled":false,"mock":true}`；`/` 与 `/admin` 返回 200。
- **源码回滚**：`git revert <commit>` 或切回上一提交后重新构建 `web\dist`。P0 数据库迁移是增量且幂等的（只新增 `student_prefs` / `practice_sessions` / `practice_session_items` 与 `attempts.session_id`），旧代码可继续运行，旧记录 `session_id` 保持 NULL。`init_db()` 启动时会按设计清理过期 `wechat_states` / `wechat_tickets`。
- **数据库回滚 / 恢复**：停服后复制 `后端\data\xiaoju.db` 备份；恢复时停服，用备份文件覆盖 `data\xiaoju.db` 后重新启动。回滚会丢失备份之后的真实学习记录（如 P0 后新增的偏好、会话与答题），操作前先另存当前库。
