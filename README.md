# 小橘练习 · 初中四选一（商用测试版）

面向七至九年级学生的四选一刷题应用：学生端 H5 + FastAPI 后端 + 运营管理后台。
当前为 **测试版**：功能闭环可按商用口径验证，但尚未达到正式商用上线状态（见文末「测试版与正式商用的差距」）。

## 目录结构

```text
D:\初中
├─ 后端\                        后端服务、管理后台与数据库（说明见 后端\README.md）
│  ├─ admin\index.html          运营管理后台源码（单文件原生 HTML，深绿侧栏 + 四视图 + 题目详情抽屉，运行在 /admin）
│  ├─ server\                   FastAPI 后端源码（app / tests / seed / requirements）
│  ├─ data\                     运行数据：xiaoju.db（SQLite）、server*.log
│  ├─ 初中后台开发包\            上传的《初中后台补充开发包》解压内容（正式版设计文档、schema.sql、静态原型）
│  └─ uploads\初中后台.zip       原始上传包
├─ web\                         Vue 3 + Vite + TypeScript 学生端（H5 手机端）
│  ├─ src\                      App.vue、components/*（SetupView、HomeView、PracticeView、FocusQuiz、ResultView、GradeSelect、FavoriteList、MistakeBook、NotesView、LoginView、ProfileView 等）、api.ts、styles.css
│  └─ dist\                     构建产物，由 FastAPI 直接托管（保留入库）
├─ docs\                        UI 优化资料
│  ├─ UI-优化方案.md            本轮 UI / 交互优化方案与验收清单
│  ├─ UI-优化方案-年级下拉.md   年级下拉选择器补充方案（统计口径、交互、验收清单）
│  ├─ design\                   本轮双端优化设计资料（设计稿、原型、开发包与任务说明）
│  ├─ mockups\                  效果图（student-home、admin-dashboard、admin-review、grade-selector 的 HTML 与 PNG）
│  └─ screenshots\              端到端验证截图（01–39）
├─ package.json / index.html / stage.config.json   舞台（Stage）接入用，见下文「舞台（Stage）接入」
├─ README.md
└─ .gitignore
```

## 快速启动（Windows / PowerShell）

### 1. 后端

```powershell
cd D:\初中\后端\server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt      # 直连超时可加 -i https://pypi.tuna.tsinghua.edu.cn/simple
$env:PYTHONUTF8 = "1"
.venv\Scripts\python -m app.import_bank --dir seed          # 导入 348 题 + 78 条速记；新题一律「待审、未上架」
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- 学生端：<http://127.0.0.1:8000/>
- 管理后台：<http://127.0.0.1:8000/admin>
- 接口文档（FastAPI 自动生成）：<http://127.0.0.1:8000/api/docs>
- 健康检查：`GET /api/health`

> 后端只读取 `后端\server` 下的代码和 `后端\data` 下的数据、`后端\admin\index.html` 后台页面、`web\dist` 学生端页面，因此请保持本节的目录相对位置不变。

### 2. 账号与登录（首次使用必看）

学生端只保留「微信登录」，管理后台只保留「用户名或手机号 + 密码」。手机号验证码登录、学生账号密码登录、学生设置密码的入口都已移除；学生端不收集、不展示手机号。

- **微信登录的两种状态**
  - **未配置微信参数（默认，测试模式）**：学生端登录页显示「测试模式·模拟微信登录」。输入或点选一个「模拟微信身份」（预设 `demo_student_a / demo_student_b / demo_student_c`，也可以输入任意 2–64 位字母、数字、下划线、点或短横线）即可登录。每个模拟身份对应一个固定账号：首次登录自动创建学生账号并生成随机用户名（如「小橘123456」），再次登录回到同一账号。页面会明确标注这是测试模式，**不会跳转微信，也不代表已接入微信登录**。
  - **已配置微信参数**：学生端登录页显示「微信扫码登录」，点击后跳转微信开放平台网站应用授权页（`https://open.weixin.qq.com/connect/qrconnect?...`）。扫码确认后微信回调 `WECHAT_REDIRECT_URI`，服务端用 `code` 换取 `openid / unionid / 头像` 并自动注册或登录，再用一次性 ticket 在回调页换取会话 token（token 不出现在网址里）。
- **配置真实微信登录**：在 `D:\初中\.env`（项目根）或 `D:\初中\后端\server\.env` 写入下面三项后重启后端（两处都有时 `server\.env` 优先；模板见 `后端\server\.env.example`）：

  ```text
  WECHAT_APP_ID=你的网站应用 AppID
  WECHAT_APP_SECRET=你的网站应用 AppSecret
  WECHAT_REDIRECT_URI=https://你的域名/api/auth/wechat/callback
  ```

  `WECHAT_APP_ID` 与 `WECHAT_APP_SECRET` 都配置后，学生端自动切换为真实扫码登录，测试模式入口 `POST /api/auth/wechat/mock-login` 返回 404；缺少 `WECHAT_REDIRECT_URI` 时发起授权会报 503。`.env` 只放在本机，不要提交或外发。
- **学生端（`/`）**：未登录只显示登录页；登录后默认进入「首页」，底部 5 个标签：首页 / 练习 / 错题本 / 速记 / 我的。收藏移到首页快捷入口「我的收藏」，打开带返回按钮的独立子视图。「我的」显示微信头像（没有则显示用户名首字）、用户名、注册日期，可修改用户名或退出登录。
- **管理后台（`/admin`）**：首次打开时库里没有管理员，页面引导「创建管理员账号」——管理员用户名 + 密码（+ 可选手机号，用于之后用手机号登录），只能创建一次，创建后自动登录。之后打开 `/admin` 只显示「用户名或手机号 + 密码」登录。登录后是深绿侧栏 + 四个视图（`#/overview` 概览、`#/review` 题目审核、`#/subjects` 学科与上架、`#/logs` 操作日志），刷新后保留当前视图；侧栏底部是当前管理员菜单（账号设置 / 退出登录），顶栏有面包屑、「查看学生端 ↗」与「账号设置」。后台登录态只保存在当前标签页的 sessionStorage，关闭标签页即退出。
- **角色隔离**：学生账号走管理员密码登录返回 403（提示到用户端使用微信登录），学生账号也不能设置或修改密码；管理员账号不能从学生端微信登录。
- 会话 token 有效期 30 天，服务端只保存 token 的哈希；退出登录、修改密码（其他设备）后旧 token 立即失效。
- 其他可选环境变量：`XIAOJU_DATA_DIR`（数据目录，默认 `后端\data`）、`XIAOJU_DB`（数据库文件路径，默认 `后端\data\xiaoju.db`）。

### 3. 数据库

- 数据库文件：`D:\初中\后端\data\xiaoju.db`（SQLite）。可用 Navicat Premium Lite 直接打开：新建连接 → SQLite → 选择该文件；建议只读查看，写入前先停掉服务。
- 主要表：`questions`（题库、审核与上架状态）、`notes`（速记）、`attempts`（答题记录）、`mistakes`（错题本）、`favorites`（收藏）、`review_log`（后台操作日志），以及认证相关的 `users`（账号：用户名、手机号（学生为空）、密码哈希（仅管理员）、角色、`wechat_openid` / `wechat_unionid` / `avatar_url`）、`sessions`（登录会话，只存 token 哈希）、`wechat_states`（微信登录一次性 state，5 分钟有效）、`wechat_tickets`（回调页一次性 ticket，只存哈希，2 分钟有效）。
- 旧版的 `verification_codes`（手机验证码表）已删除；旧数据库在服务启动时自动迁移（`users` 增加微信字段并允许手机号、密码为空），原有题目、速记、答题、收藏、错题、日志数据保持不变。
- **P0 新增表与列**：`student_prefs`（每生一行学习偏好：年级 + 首选学科）、`practice_sessions`（练习会话：只有点「开始练习」才创建，记录年级 / 学科 / 知识点 / 出题顺序 / 题量 / 状态 `active|completed|abandoned` / 累计用时）、`practice_session_items`（会话题序冻结表：`seq`、`question_id`、`content_hash`、`answered_at`、`chosen_id`、`is_correct`、`attempt_id`）；`attempts` 增量增加 `session_id` 列（旧记录保持 NULL）。旧库启动时自动、幂等迁移，旧代码可继续运行。
- **真实库只读快照（2026-12-28 收尾核对，未写入/未修改）**：questions 348（全部 approved 且 published=1）、notes 78、attempts 84（`session_id` 列已存在，84 条全为 NULL）、favorites 10、mistakes 2、review_log 33、users 2（`小橘679980`、`Admin`）、sessions 5、wechat_states 1、wechat_tickets 0、student_prefs 1、practice_sessions 0、practice_session_items 0。其中 student_prefs 1 条为小橘679980 在真实站点保存的七年级 / 生物学偏好（本地 09:18:53），wechat_states 1 条为同一用户本地 09:44 模拟登录的待过期一次性 state（过期后启动时按设计清理）；均为真实用户操作，不是测试污染，未做删除或修改。
- 备份：停服后复制 `后端\data\xiaoju.db` 即可；恢复同理。

### 4. 首次使用：上架题目

导入后的题目全部是「待审、未上架」，学生端看不到任何题。两种方式上架：

1. **后台人工审核**：`/admin` → 首次先创建管理员账号并登录 → 逐题或按范围「批量通过并上架」。
2. **当前测试库的做法**：已通过管理 API 执行一次「全部年级 · 全部学科 · 批量通过并上架」，348 题全部上架，审核备注为
   `测试版批量上架（未逐题人工审核，正式商用前需逐题复核）`。
   也就是说，**这批题并未逐题人工核对**，正式使用前需要在后台逐题复核或下架重审。

### 5. 前端开发与重新构建

只有修改 `web\src` 后才需要：

```powershell
cd D:\初中\web
npm install
npm run build        # vue-tsc 类型检查 + vite build，产物输出到 web\dist
npm run dev          # 可选：本地热更新开发，/api 代理到 127.0.0.1:8000
```

> 如果 PowerShell 提示「无法加载文件 npm.ps1，因为在此系统上禁止运行脚本」，改用 `npm.cmd run build` 或 `cmd /c npm run build`。

FastAPI 直接托管 `web\dist` 和 `后端\admin\index.html`，改完前端重新 build（或直接改 admin\index.html）后刷新浏览器即可，无需重启后端。

## 功能说明

### 学生端（H5）

- **登录与首次设置**：未登录只显示登录页（微信扫码或「测试模式·模拟微信登录」）。登录后若没有保存过学习偏好、也没有历史答题记录，先进入全屏 `SetupView.vue`「从哪儿开始学？」——只列有已上架题目的年级（「N 科 · M 题」）与学科（「M 题」），点「保存并进入首页 →」写入 `student_prefs` 后才进入首页；保存偏好本身不创建练习会话或答题记录。已有偏好的老用户可在首页点「换一科」进入编辑态（标题「换一科，接着学」、按钮「保存修改 / 先不改了」）。
- **底部导航**：首页 / 练习 / 错题本 / 速记 / 我的；「收藏」移到首页快捷入口「我的收藏」（`FavoriteList.vue` 独立子视图，带返回按钮）。首次设置、专注答题与结果页为全屏，不显示底部导航。
- **首页**（`HomeView.vue`，数据来自只读 `GET /api/home`，不创建会话、不写学习数据）：
  - 问候栏（按小时问候 + 用户名 +「测试版」）+ 偏好标签「我的起点 年级 · 学科」（有学习记录后变为「当前偏好」）+「换一科」。
  - **新用户首页**（尚无真实答题记录）：首次推荐卡（「首次推荐 · 七年级」、数学入门练习、「N 题可练」、说明与「5 道基础题体验 · 去设置 →」/「自选知识点和题量 →」，点击只预填练习设置页，不直接创建会话）；知识点速记卡（同科速记 +「查看全部 N 条速记 →」）；学习引导 3 步；不显示今日卡 / 快捷入口 / 续练卡。
  - **老用户首页**（已有学习记录）：
    - 有未完成练习会话时优先显示深绿**续练卡**：年级学科、出题顺序（随机出题 / 按顺序出题）、已完成 x / 总数、还剩 z 题 · 下一题第 N 题、进度条与「继续练习 →」（恢复原会话题序，已提交题不重复计分）；无未完成会话时显示**今日学习卡**（今日目标 15 题、日期、今日已练 X / 15 题、今日正确率、答对题数、进度环、「上次：年级学科 · 知识点 · 连续学习天数」、「开始练习 →」仅预填练习设置页）。
    - **快速复习**三卡：错题重练（X 道待巩固 → 错题本）、我的收藏（X 道题目 → 收藏子视图）、知识速记（N 条速记 → 速记标签）。
  - **选科练习**：年级下拉选择器 `GradeSelect.vue`（只列有已上架题目的年级；触发器显示年级徽章 +「N 个学科 · M 题」；展开菜单头「选择年级 共 N 个年级」，每项「N 个学科 · M 题 · 已练 X 题 / 未开始」；支持 ↑/↓、Home/End、Enter/Space、Esc、Tab 与点击外部关闭，`role="listbox" / role="option"` + `aria-selected`）+ 学科行列表（显示学科、题数、知识点数、已练题数、错题数与进度条）；点学科行切到「练习」并预选该年级 + 学科、知识点为「全部」。
  - 题库没有已上架题目时显示空状态卡与「刷新看看」；首页数据加载失败时显示错误条并可重试。
- **练习设置页**（`PracticeView.vue`，原练习页重做）：
  - 标题「练习设置」+ 副标题「选好学科、知识点和题量，再开始计时」+「测试版」徽标。
  - **年级**为分段按钮（年级名 + N 科），**学科**为卡片（超过 4 个可「共 N 科」展开 / 收起），**知识点**为 chips 多选（默认「全部 N」；选多个取并集，「全部」清空其他选择；题量与「全部 N」随所选知识点同步）。
  - **本次练习卡**：题量 5 题 / 10 题（默认）/ 20 题 / 全部 N 题 / 自定义（题目不足时禁用并自动收敛）；出题顺序 随机打乱（默认，Fisher–Yates）/ 按顺序；下方摘要显示「年级学科 · 知识点 / 已选…」、题量、预计用时与配置提示（点下方「开始练习」才会创建本次练习并冻结题序）。浅橙提示卡显示今日进度 x / 15 题（达标后切换鼓励文案），底部吸底按钮「开始练习 · N 题 →」。未点开始前不显示题目、不创建会话。
  - 只有 `published = 1 且 review_status = 'approved'` 的题会被下发和参与判分；所有统计只算已上架题目（修复原学科数量统计）。
- **专注答题页**（`FocusQuiz.vue`，全屏）：顶部返回（含「数学练习」）、题号「01 / 10 题」、「答题卡」抽屉（题号网格，已提交题禁用并标 `done`，当前题高亮 `cur`）、进度文本「已提交 x / N 题 · 还剩 y 题未答」；题目卡显示题型、年级学科 · 知识点、收藏按钮。选项顺序按「学生 + 内容版本」固定；提交前可改选，提交后锁定；服务端按 `optionId` 判分（不依赖显示位置），展示解析、知识点速记、正确答案（`.opt.right`）与我的错误选择（`.opt.wrong`）；答错自动进错题本、重练答对即移出；重复提交幂等。底部按钮：提交答案 → / 下一题 → / 查看本次结果 →。中途点返回保存真实进度回首页，首页显示续练卡；题目下架或改版时阻止提交并保留已答记录。
- **答题结果页**（`ResultView.vue`，全屏）：标题「完成得不错，继续保持」、副标题「年级学科 · 知识点」、正确率环、本次题量 / 答对 / 答错 / 实际用时、各知识点掌握情况、错题列表（第 N 题、题干、选项标出正确答案与你的答案、解析与速记）；按钮「错题重练 · N 题」「再练一组 · 年级学科」「返回首页」。数据来自 `GET /api/practice/sessions/{id}/result`。
- **错题本 / 速记 / 我的**保持原有功能与风格（速记按年级 / 学科筛选；「我的」只有头像、用户名、注册日期、改名、退出）；收藏子视图可取消收藏或进入收藏练习，收藏变化同步到首页「我的收藏」数字。
- 登录方式只保留微信登录（未配置参数时为测试模式·模拟微信登录）；所有学习数据按账号保存在服务端数据库，换设备登录同一账号记录仍在。
- **P0 新增接口**（均要求学生学习 token：未登录 401，管理员 token 403）：
  - `GET /api/prefs` / `PUT /api/prefs`：读取 / 保存学习偏好（已保存 > 老账号沿用上次学科 derived > 需要首次设置 onboarding；只接受有已上架题目的组合）。
  - `GET /api/home`：首页只读汇总（prefs、catalog、hasRecords、overview、suggestion、activeSession 等），不创建会话、不写学习数据。
  - `POST /api/practice/sessions`：点击「开始练习」创建会话并冻结题序；该生之前未完成的会话自动标记为 `abandoned`。
  - `GET /api/practice/sessions/active`、`GET /api/practice/sessions/{id}`：只读查询当前未完成会话 / 恢复指定会话（恢复不自动提交答案）。
  - `POST /api/practice/sessions/{id}/answers`：会话内提交一题，同会话同题只记一次分，重复提交 / 重试返回首次判分结果；写入的 `attempts` 带 `session_id`。
  - `POST /api/practice/sessions/{id}/abandon`：放弃未完成会话（已作答记录保留）。
  - `GET /api/practice/sessions/{id}/result`：完成结果（题量、答对 / 答错、正确率、用时、知识点掌握情况、错题列表）。
  - 原 `GET /api/overview` 保留只读（today / streakDays / totals / mistakeCount / favoriteCount / subjects / recent 最近 5 条）。
### 管理后台（/admin，源码 `后端\admin\index.html`）

- 仍是单文件原生 HTML（零依赖、无需构建），改为 **深绿侧栏 + 白色顶栏 + 四个视图**：切换视图不整页刷新（hash 路由 `#/overview`、`#/review`、`#/subjects`、`#/logs`，刷新后保留当前视图，未知 hash 回落到 `#/overview`）。侧栏导航带数量徽标（题目审核 = 待审核数、学科与上架 = 学科数、操作日志 = 日志数）；顶栏为面包屑「管理后台 / 当前视图」+「查看学生端 ↗」+「账号设置」。
  - **概览**（`#/overview`）：4 个可点击 KPI 卡（题库总数 / 待审核「去审核 →」/ 已上架 / 已驳回，数据取 `/api/admin/summary` 的 `totals` 与 `groups`）；「各年级学科上架进度」表（年级下拉选择器：全部 / 七 / 八 / 九 4 项始终显示，每项带「学科 · 题数 · 已上架」统计，统计来自 `summary`；触发器高 38px、菜单宽 312px 且右对齐，面板不再用 `overflow:hidden` 裁剪菜单；默认只显示前 8 行，行内有「通过并上架 / 下架」，「查看全部 N 个学科」跳到学科与上架）；「审核待办」卡（待审核大数字、去审核题目、按学科批量处理、待审核最多的前 3 个学科）；「最近操作」时间线（取 `/api/admin/logs?limit=5`，底部「查看全部日志」）。KPI、待办学科与「查看全部」均可跳转并预选对应筛选。
  - **题目审核**（`#/review`）：工具条第一行是 **全部 / 待审核 / 已通过 / 已驳回 / 已上架** 状态标签（各带数量）+ 年级 / 学科联动下拉 + 搜索（题目 ID / 题干 / 知识点）+ 查询 / 重置；第二行是 **批量操作**（年级 / 学科范围 + 通过并上架 / 仅通过 / 下架 / 重置审核 / 批量驳回，沿用 `/api/admin/batch` 与确认提示）。主体左侧为题目列表（每页 20，紧凑卡片：年级·学科、知识点、题目 ID、题干、状态标签、快捷「通过并上架」「查看」），右侧为 440px **题目详情抽屉**：年级·学科、审核 / 上架状态、题目 ID、知识点与题型、题干、4 个选项 2 列排列（正确选项绿色高亮并标注「正确答案」，学生端选项顺序会随机打乱）、解析、学习提示、审核备注框、底部 4 个等宽按钮（通过并上架 / 仅通过 / 驳回 / 下架）。当前页被操作清空时自动回退到上一页；关掉抽屉后列表保留占位并显示空态引导；空列表、加载中、加载失败（可重试）都有对应状态。
  - **学科与上架**（`#/subjects`）：年级下拉选择器（与概览同口径的 4 项统计，左对齐，菜单不被面板裁剪）+ 搜索学科，表格列出全部学科（种子库 22 行）：题数、待审核、已通过未上架、已驳回、已上架、上架进度条、快捷操作（通过并上架 / 下架）。
  - **操作日志**（`#/logs`）：动作筛选 chips（全部 / 上架 / 下架 / 审核通过 / 驳回 / 批量操作 / 其他）+「刷新」，表格显示时间（本地时间，精确到分钟）、操作人、动作标签、题目 ID、备注 / 详情（取 `/api/admin/logs?limit=100`）。
- 登录与账号：首次无管理员时引导创建管理员（用户名 + 密码 + 可选手机号，只能创建一次，创建即登录）；之后用「用户名或手机号 + 密码」登录。侧栏底部显示当前管理员（用户名首字头像 + 用户名 + 管理员），点开可「账号设置 / 退出登录」；「账号设置」里可改用户名、改密码（需原密码，改后其他设备上的登录被注销，当前标签页保持登录）。请求头统一 `Authorization: Bearer <token>`，会话存 sessionStorage。
- **响应式**：窗口 < 1080px 时侧栏收起为顶部横向导航条；题目详情抽屉 < 900px 时改为全屏覆盖层（带关闭按钮）；另有 1180px / 640px 断点用于 KPI 与表格的窄屏排布。
- 重新导入题库（`python -m app.import_bank`）时：按题号 + 内容哈希比对，内容变化的已上架题会自动退回待审并下架。

## 自动化验证

```powershell
# 后端接口测试（30 项，每次在临时数据目录建库，不影响真实库）
cd D:\初中\后端\server
.venv\Scripts\python -m unittest discover -s tests
```

端到端验证使用 Playwright（`playwright-core` + 本机 ms-playwright Chromium），脚本自带隔离的数据目录和临时端口（临时库 + 8010），**不会往真实库写测试数据**，结束后删除临时库并释放端口。最近一次全量结果：

- **P0 学生端 E2E（本轮，全量通过）：423 项断言，第 0–19 节全部通过，无控制台 / 页面报错**。覆盖：初始化隔离库并导入种子题库 → 创建管理员后落入概览 → 后台批量「通过并上架」→ 学生端微信测试模式登录进入全屏「从哪儿开始学？」→ 保存偏好（7|数学）后新用户首页（我的起点、首次推荐、速记卡、学习引导 3 步、无今日卡 / 快捷入口 / 续练卡）→ 速记入口与「换一科」编辑态「先不改了」→ 练习设置页（年级分段、学科卡、知识点 6 个多选、题量 5 / 10 / 20 / 全部 N / 自定义、随机打乱 / 按顺序、摘要与提示卡）→ 随机打乱 6 次首题不全同且旧会话自动 `abandoned` → 按顺序答 3 题（对 / 错 / 对，含收藏、解析、速记、选项锁定）→ 中途退出回首页续练卡（已完成 3 / 10 题，下一题第 4 题）→ 续练定位第 4 题、答题卡前 3 题 `done` 且禁用 → 答完 10 题进入结果页（10 题 / 对 9 / 错 1 / 90%，错题第 2 题、3 个操作按钮）→ 返回首页今日 10 / 15、正确率 90%、连续 1 天、已练 10 题、下拉「已练 10 题」→ `/api/overview` 与数据库核对（sessions 7：abandoned 6 + completed 1，items 70，attempts 10 且全部关联 `session_id`）→ 错题本 1 题 / 收藏 1 题 / 全部 60 题 → 后台原有第 8–18 节断言全部保留通过（题目审核、抽屉逐题操作、筛选搜索、学科与上架、操作日志、概览、hash 路由、响应式、账号设置、批量操作、权限隔离）→ 第 19 节上架八年级数学后学生端首页下拉七 / 八两个年级与键盘切换、练习页年级分段切八年级后学科卡（1 科）、知识点与摘要同步。
- 微信登录与账号 E2E（上一轮，**本轮未重跑**，111 项断言）：学生端未登录只见登录页，且没有手机号 / 验证码 / 密码 / 账号密码登录输入框 → 显示「测试模式·模拟微信登录」→ 点选或输入模拟微信身份登录 → 自动注册并提示随机用户名（小橘 + 6 位）→ 「我的」无手机号、无密码卡片 → 改名 → 退出（清除本地 token、旧 token 立即失效）→ 同一模拟身份再次登录回到同一账号、用户名保留、不再提示创建 → 另一模拟身份生成新账号 → 回调落地页（无效 ticket / `?error=`）提示错误并清理地址栏。管理后台：首次创建管理员（用户名 + 密码 + 可选手机号，无验证码控件、含前端校验）→ 审核通过（操作日志记录操作人）→ 改用户名、改密码 → 退出 → 新用户名 + 密码登录、手机号 + 密码登录 → 批量操作 → 伪造 token 被退回登录页并提示；学生 token 访问后台接口 403、学生账号走后台登录或改密 403、旧验证码与账号密码接口全部 404、管理员不能重复初始化。另起一个带假微信参数的临时实例验证：`config` 返回 `enabled:true`、`authorize` 返回符合规范的微信扫码 URL、`mock-login` 返回 404 且不消耗 state、学生端只显示「微信扫码登录」且点击后跳转微信授权页（请求被拦截，**未访问真实微信**）。该轮里的练习主流程 E2E 已被本轮新版 UI 的 E2E 取代。
- 真实微信换码流程**未联网验证**：`code` 换 `openid` 只用 mock 替换 `wechat_exchange_code` 在接口测试中验证（含 state 一次性 / 过期 / 模式隔离、ticket 一次性 / 过期、未配置或配置不全时的拒绝）。
- 接口层（30 项自动化测试）覆盖：题库元数据、旧 `X-Admin-Token` 失效、发布流程不泄露解析、选项乱序、判分与错题 / 收藏 / 统计按用户隔离、幂等、参数校验、驳回下架、重导重置、批量、列表筛选与日志操作人、速记（test_1–13）；微信登录配置、测试模式自动注册与随机用户名、不收集手机号与密码、会话只存哈希、同一模拟身份复用账号、state 一次性 / 过期 / 模式隔离 / 非法身份不消耗、真实 OAuth URL 与回调换码（mock 替换）、ticket 一次性与过期、未配置或部分配置拒绝、改名校验、管理员登录（用户名或手机号）/ 改密 / 首次初始化仅一次、角色隔离与旧接口 404、表结构与旧库迁移（test_14–22）；`GET /api/overview` 只读汇总（未登录 401、初始为空、上架并答题后 today / streakDays / totals / subjects.attempted / recent / mistakeCount / favoriteCount 正确、只统计已上架题目、换另一个学生互不影响）（test_23）；P0 新增 7 项（`test_p0_*`）：动态学科统计按已上架去重、首次偏好设置与校验、老账号无偏好沿用上次学科、会话创建参数校验、冻结题序 / 幂等提交 / 结果统计、续练 / 放弃 / 权限 / 错题移出、旧库增量迁移幂等（新表与 attempts.session_id 幂等创建）。

截图见 `docs\screenshots\`（共 39 张）：

- `01–15`：微信登录改造前的练习端与后台业务画面（历史参考）。
- `16–23`：微信登录与账号改造后的画面——`16-student-login.png` 学生端测试模式登录页、`17-student-login-wechat.png` 已配置参数后的「微信扫码登录」页（假参数演示）、`18-student-profile.png` 我的、`19-admin-setup.png` 后台创建管理员、`20-admin-home.png` 后台概览（侧栏 + 四视图，管理员「王老师」，KPI 348 / 287 / 60 / 0 为演示快照）、`21-admin-settings.png` 账号设置弹窗、`22-admin-login.png` 后台登录页、`23-student-welcome.png` 首次模拟微信登录后的首页（题库尚无已上架题目时的空态与创建账号提示）。
- `24–39`：P0 学生端与 UI / 交互优化后的画面——`24-student-home.png` 老用户首页（今日学习卡 10 / 15、正确率 90%、连续 1 天、快速复习三卡、学科选择与年级下拉）、`25-student-practice-config.png` 练习设置页（年级分段、学科卡、知识点 chips 多选、题量 / 出题顺序、本次练习摘要与今日进度提示）、`26-admin-overview.png` 后台概览、`27-admin-review-drawer.png` 题目审核 + 题目详情抽屉、`28-admin-subjects.png` 学科与上架、`29-admin-logs.png` 操作日志、`30-admin-review-mobile.png` 窄屏抽屉、`31-student-grade-dropdown.png` 老用户首页年级下拉展开（七年级「已练 10 题」、八年级「未开始」）、`32-admin-grade-dropdown.png` 后台概览年级下拉、`33-student-setup.png` 首次设置「从哪儿开始学？」、`34-student-home-new.png` 新用户首页（首次推荐、知识点速记、学习引导）、`35-student-focus-quiz.png` 专注答题第 1 题、`36-student-focus-analysis.png` 答对后的解析与知识点速记、`37-student-result.png` 答题结果页（90%、错题第 2 题与操作按钮）、`38-student-home-resume.png` 中途退出后的首页续练卡、`39-student-resume-quiz.png` 续练第 4 题与答题卡（前 3 题已完成）。
## 舞台（Stage）接入

根目录的 `package.json`、`index.html`、`stage.config.json` **只用于舞台（Stage）以 `D:\初中` 为项目根启动 Vite 预览**；学生端正式工程仍在 `web\`，构建仍在 `web` 下执行（`npm run build` 输出到 `web\dist`，由 FastAPI 托管）。

- 舞台项目名为「小橘练习」，在舞台里点「打开」即可。
- 根 `index.html` 与 `web\index.html` 内容相同，只把入口脚本指向 `/web/src/main.ts`；`stage.config.json` 指定 `srcDir: web/src`、别名 `@`、事件日志 `.stage/events.jsonl`。
- 根目录的 `node_modules` 是指向 `web\node_modules` 的目录联接（junction），仅供舞台解析依赖，**不入库**（`.gitignore` 已忽略 `node_modules/` 与 `.stage/`）；换机器后如舞台提示缺依赖，可在根目录执行 `cmd /c mklink /J node_modules web\node_modules` 重新建立，或直接跳过舞台。
- 舞台预览没有 `/api` 代理，页面只能看到登录页；完整交互请用 `http://127.0.0.1:8000`（后端托管的学生端）与 `http://127.0.0.1:8000/admin`。

## 测试版与正式商用的差距（务必阅读）

以下内容**尚未实现或尚未核验**，正式商用前需要补齐：

| 项目 | 现状 | 正式版要求（参考 `后端\初中后台开发包\README.md`） |
|---|---|---|
| 题目人工审核 | 348 题由测试脚本批量上架，**未逐题人工审核** | 逐题人工复核；或接入云端 AI 审题 + 抽查 |
| 登录与账号 | 学生端已改为微信开放平台网站应用 OAuth2 扫码登录，但**尚未用真实微信参数联调**，未配置时运行在「测试模式·模拟微信登录」；管理后台为用户名或手机号 + 密码 | 申请已认证的微信开放平台网站应用并配置真实 AppID / AppSecret、HTTPS 回调域名后联调通过；登录风控与限流；如需小程序登录另接 `jscode2session` |
| 用户端形态 | 仅 H5 手机网页 | 微信小程序（可复用同一套后端 API） |
| 数据库 | SQLite 单文件，单机 | PostgreSQL + 迁移脚本（`schema.sql`），备份与并发写入 |
| 后端架构 | FastAPI 单体，单进程 | 按补充包拆分 admin-web / learning-api / worker |
| 云端 AI 审题 | 未接入 | 免费模型辅助审题、失败降级、审核留痕 |
| 管理后台 | 单文件原生 HTML 简化版 | Vue 3 + TypeScript + Element Plus 完整后台（原型见 `admin-preview.html`，仅静态演示） |
| 支付 / 会员 | 无 | 按实际商业模式接入并完成资质核验 |
| 合规 | 未做 | 备案、教育类目、未成年人隐私、隐私政策与用户信息（头像）收集说明、收费与模型商用范围核验 |
| 测试覆盖 | 后端 30 项接口测试 + 单机 Chromium 端到端（P0 学生端与 UI / 交互优化 E2E 423 项断言全部通过；上一轮微信登录与账号 E2E 111 项断言本轮未重跑）；真实微信扫码回调未联网验证 | 真机（iOS / Android / 微信内）、真实微信扫码联调、多浏览器、压力与安全测试 |

## 重启与回滚

- **重启后端**（Windows / PowerShell）：

  ```powershell
  # 停掉占用 8000 的旧进程
  Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
  cd D:\初中\后端\server
  $env:PYTHONUTF8 = "1"
  Start-Process -FilePath ".venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000" -WorkingDirectory "D:\初中\后端\server" -RedirectStandardOutput "..\data\server.log" -RedirectStandardError "..\data\server.err.log" -WindowStyle Hidden
  ```

  只读自检：`GET /api/health` 200、`/api/home` 与 `/api/overview` 无 token 401、`/api/auth/wechat/config` 返回 `{"enabled":false,"mock":true}`、`/` 与 `/admin` 200。日志看 `后端\data\server.log` 与 `server.err.log`。
- **源码回滚**：前端与后端改动已入库，`git revert <commit>`（或回退到上一提交后重新构建 `web\dist`）即可恢复上一版；数据库 P0 迁移只新增 `student_prefs` / `practice_sessions` / `practice_session_items` 三张表与 `attempts.session_id` 列，旧代码可继续运行（旧记录 `session_id` 为 NULL，新表不被旧代码读取）。
- **数据库回滚 / 恢复**：停止服务后，用备份的 `后端\data\xiaoju.db` 覆盖当前文件再启动即可（备份方式见「数据库」一节）。回滚会丢失备份之后产生的真实学习数据，操作前请先另存当前库。
## 已知限制与运维提示

- `后端\data\` 下的数据库和日志是运行数据，**不要提交到代码仓库或发给他人**；数据库里存有管理员手机号、密码哈希与学生的微信 `openid`，外发前请先清理或脱敏；`.env` 里的微信 AppSecret 同样不要外发。
- 后端目前以单进程 `uvicorn` 运行，SQLite 适合测试与小流量；多进程部署前请改用 PostgreSQL 并做压测。
- 管理员目前只有一个角色，所有管理员权限相同；日志里的操作人是操作时的管理员用户名。测试版没有「新增管理员 / 停用账号」界面，需要时可直接在 `users` 表调整角色。
- 未配置 `WECHAT_APP_ID / WECHAT_APP_SECRET` 时，学生端处于「测试模式·模拟微信登录」：输入任意模拟身份就能登录对应账号，**只适合本地演示与内部测试**。正式对外前必须配置真实微信开放平台网站应用参数，把服务部署到已备案的 HTTPS 公网域名（`127.0.0.1` 收不到微信回调），并在微信开放平台该网站应用里配置「授权回调域」；`WECHAT_REDIRECT_URI` 填 `https://你的域名/api/auth/wechat/callback`。
- 微信登录目前只保存 `openid / unionid` 与头像地址用于展示，不获取手机号，也不保存、不展示微信昵称；用户名是站内展示名，可在「我的」里修改。
- 若 pip 直连 pypi.org 超时，加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。
