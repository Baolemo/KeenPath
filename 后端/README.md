# 后端 · 管理后台 · 数据库

本目录是「小橘练习」的后端管理部分：FastAPI 服务、运营管理后台源码、SQLite 数据库，以及你上传的《初中后台补充开发包》（正式版设计参考）。

```text
D:\初中\后端
├─ admin\index.html            运营管理后台源码（单文件原生 HTML + JS，无构建步骤）
├─ server\                     FastAPI 后端源码
│  ├─ app\config.py            路径、数据目录配置（XIAOJU_DATA_DIR / XIAOJU_DB）、.env 加载与微信参数（WECHAT_APP_ID / WECHAT_APP_SECRET / WECHAT_REDIRECT_URI）、小程序参数（WECHAT_MINI_*）与支付配置（WECHAT_PAY_*，未配置即测试模式）、APP_VERSION、运行环境（XIAOJU_ENV / is_production / trust_proxy）
│  ├─ app\db.py                SQLite 表结构、连接与旧库自动迁移（P2 题库生产五表、P3-A 会员/订单/权益/反馈五表与 users.disabled、P3-B 合规同意/注销申请/限流三表与 users.mini_openid/deleted_at）
│  ├─ app\auth.py              账号：微信 OAuth2 / 测试模式模拟登录、一次性 state 与 ticket、密码哈希（仅管理员）、会话 token、随机用户名、改名、禁用账号登录拦截（P3-A）
│  ├─ app\legal.py             P3-B 合规文档：用户协议 / 隐私政策 / 未成年人保护（版本 2026-12-28，联系方式占位 {contact}）
│  ├─ app\core.py              导入、组卷乱序、判分、错题/收藏、审核上架、日志、首页概览（get_overview）、学习偏好（get_prefs/set_prefs）、练习会话、首页摘要（get_home）、后台汇总（admin_summary 含 learning 学习统计与 pendingNote 带备注待审）、批量预检（admin_batch_preview）、P2 题库导入预检/确认、知识点与速记管理、免费 AI 模型管理（密钥只读环境变量）、自动审核规则校验与 verdict（validate_* / evaluate_question / TEMPLATE_RULES）、异常隔离处理、学习分析与容量统计、P3-A 会员套餐/订单/测试支付/退款（幂等）/会员权益/反馈处理/管理员账号/系统设置与备份、P3-B 合规文档与同意/数据导出/注销申请与执行/合规与安全
│  ├─ app\main.py              路由、鉴权（含只读 /api/overview 与 P0 /api/prefs、/api/home、/api/practice/sessions 系列、P1 /api/admin/batch/preview、P2 题库导入/知识点/AI 模型/自动审核/隔离/学习分析/容量共 26 个新端点、P3-A 会员/订单/反馈/管理员/系统设置与备份共 26 个新端点、P3-B 合规/导出/注销/小程序登录/合规与安全共 13 个新端点 + 安全响应头中间件）、静态托管（/ 学生端、/admin 后台、/wechat/callback 回调落地页）
│  ├─ app\import_bank.py       题库导入命令行
│  ├─ tests\test_api.py        接口测试（30 项，使用临时数据目录，不碰真实库）
│  ├─ tests\test_p2.py         P2 接口测试（28 项：迁移幂等与回填、导入预检/提交、知识点/速记、AI 模型 CRUD 与密钥不回显、规则校验纯函数、自动审核 verdict 与自动上架、隔离处理、学习分析、容量清理、权限 401/403；隔离临时库运行）
│  ├─ tests\test_p3.py         P3-A 接口测试（20 项：套餐 CRUD 与校验、服务端定价、测试支付幂等与顺延、取消、退款撤销权益与幂等、权限 401/403、反馈提交/校验/处理/驳回、用户列表与档案、管理员创建/禁用（不能禁自己）/重置密码、系统设置与备份文件、迁移幂等；隔离临时库运行）
│  ├─ tests\test_p3b.py        P3-B 接口测试（21 项：合规文档公开与 404、同意幂等与版本升级、强制同意开关、导出脱敏与限流、注销校验/撤销/到期登录自动执行/管理员执行与撤销/匿名化与订单保留、管理端登录锁定（账号/IP/正确密码也 429/不泄露账号/解锁）、学生 IP 限流、小程序登录 mock/真实（patch）/错误码/unionid 打通、生产守卫（mock-login 与 mock-pay 403）、安全响应头、系统设置扩展、迁移幂等；隔离临时库运行）
│  ├─ seed\                    种子题库 bank.json、notes.json
│  ├─ .env.example             微信登录参数模板（复制为 .env 后填写真实值；.env 不要外发）
│  ├─ requirements.txt
│  └─ .venv\                   虚拟环境（用系统 Python 3.13 创建）
├─ data\                       运行数据（不入库）
│  ├─ xiaoju.db                SQLite 数据库（含账号、微信登录 state/ticket、会话）
│  ├─ backups\                 迁移前自动备份（P2 起迁移真实库前先复制一份；P3-A 起后台「系统设置」也可一键备份 xiaoju-manual-<时间戳>.db）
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

布局与交互（P3-B 合规与正式接入后，方案与验收见 `docs\P2-题库生产与自动审核方案与验收.md`、`docs\P3-A-商业与用户体系方案与验收.md` 与 `docs\P3-B-合规与正式接入方案与验收.md`，效果图 `docs\mockups\admin-*-p2`、`admin-*-p3`、`admin-*-p3b`；P1 登录与工作台见 `docs\P1-管理后台优化方案与验收.md`）：

- **登录页（整屏左右分栏）**：桌面 ≥1000px 左右各半——左侧深绿渐变品牌区（品牌 mark +「小橘练习 · 测试版」、小字「初中题库 / 管理后台」、大标题「小橘练习工作台」、副标题、小橘读书吉祥物插画与「把关每一道题」说明）；右侧浅色表单区（「管理员登录」+ 登录状态说明 + 用户名/密码输入（带图标）+ 密码显示/隐藏切换 + 红色错误提示条 + 主按钮「登录管理后台」+「学生请前往 用户端微信登录 ↗」+ 底部「小橘练习 · 管理后台 / 管理员与学生账号互不通用」）。<1000px 品牌区折叠为顶部条。首次部署无管理员时在同一表单区显示「创建管理员账号」流程；登录、setup、sessionStorage、角色隔离（学生账号 403）逻辑保持不变。
- **整体框架**：深绿渐变侧栏（230px，品牌区 + P3-B 起八个分组「工作空间（运营概览 / 题目审核（待审核数徽标）/ 学科与上架（学科数））/ 题库管理（题库导入 / 知识点管理 / 异常隔离（待处理数徽标））/ AI 管理（AI 模型 / 自动审核）/ 学习数据（学习分析）/ 用户管理（用户列表 / 反馈管理（待处理数徽标）/ 注销申请（待处理数徽标））/ 商业管理（套餐管理 / 订单管理 / 会员管理）/ 系统管理（管理员账号 / 系统设置 / 合规与安全）/ 管理（操作日志（日志数）/ 账号设置）」；底部管理员账号菜单与「初中版 · 内容管理」）+ 白色顶栏（60px，面包屑「管理后台 / 当前视图」+「查看学生端 ↗」「刷新」「进入审核 →」「账号设置」）+ 主区。19 个视图用 hash 路由切换，不整页刷新：`#/overview` 概览、`#/review` 题目审核、`#/subjects` 学科与上架、`#/import` 题库导入、`#/topics` 知识点管理、`#/quarantine` 异常隔离、`#/ai-models` AI 模型、`#/auto-review` 自动审核、`#/analytics` 学习分析、`#/users` 用户列表、`#/feedback` 反馈管理、`#/deletion-requests` 注销申请、`#/plans` 套餐管理、`#/orders` 订单管理、`#/members` 会员管理、`#/admins` 管理员账号、`#/system` 系统设置、`#/compliance` 合规与安全、`#/logs` 操作日志；刷新后保留当前视图，未知 hash 由 `hashchange` 统一规范回 `#/overview`。仍未实现的模块（自动出题等）不做假入口。未登录或非管理员仍回到登录 / 创建管理员页。
- **概览（运营概览）**：首行 4 张可点击题库 KPI（已上架「占全部题目的 N%」/ 待审核「其中 N 道需要优先复核，无带备注待审时显示待逐题复核」/ 已通过未上架「可按学科集中处理」/ 已驳回「查看驳回原因」，数据取 `/api/admin/summary` 的 `totals`，点击跳 `#/review` 并带对应状态筛选，已通过未上架 = approved + published=false 精确筛选）；第二行 4 张学习数据 KPI（注册用户 / 今日活跃 / 总答题 / 今日答题，全部来自 `summary.learning` 真实查询）+「AI 审核与程序验证已接入；未配置免费模型密钥时自动审核仅运行规则校验」说明行；「各年级上架进度」卡（七 / 八 / 九 三行进度条 + 已上架/总数 + 百分比 + 学科数，行可点击跳审核并预选年级；页脚「去重后共 N 个学科 · M 题」+「查看全部学科 →」）；「审核待办」卡三行（优先复核（带审核备注）= `totals.pendingNote` 真实计数 / 其余待审 / 批量上架确认 = 已通过未上架，点击跳对应筛选）；「最近操作」表（操作时间 / 操作对象 / 动作 / 结果标签 / 操作人，取 `/api/admin/logs?limit=5`，底部「查看全部日志」）。
- **题目审核（审核工作台，左右分栏）**：顶部筛选 = 状态标签（全部 / 待审核 / 已通过 / 已驳回 / 已上架，带数量）+ 年级 / 学科联动下拉 + 重置；批量操作行沿用 `POST /api/admin/batch`（approve_publish / approve / unpublish / reset / reject），**确认前先调 `POST /api/admin/batch/preview` 在确认框显示真实影响数量**。主体左侧约 420px「审核队列」（计数「1 – 20 / 348」、搜索框（题号/题干/知识点，回车搜索）、题目卡片（年级·学科 + 知识点 + 题号 + 题干 + 状态标签，每页 20 + 分页）；右侧详情面板常驻（桌面端默认选中第一题，点击队列行切换；<900px 改全屏抽屉带关闭按钮）。详情面板含：题型 chip + 年级学科/知识点 chip + 题号、元信息行（知识点/题型/审核状态/上架状态）、题干、4 个选项（题库原始顺序，正确项高亮「✓ 标准答案」，小字说明学生端会打乱）、答案解析、学习提示、**自动审核**（P2 起真实数据：自动审核结论 = 未运行 / 待 AI 盲审 / 已通过 / 已隔离 / 校验失败 + 结论说明；选项唯一性与数值复算 = 前端真实检查）、元信息表（标准答案 / 题目编号 / 学科·年级 / 知识点 / 题目来源 / 来源授权（自编已确认 / 自编未确认 / 来源未核实）/ 版本记录 v{current_version}（内容哈希·模板·变式）/ 最近更新）、审核备注框；底部状态提示 + 「驳回并备注 / 仅通过 / 通过并上架 / 下架」（已上架时主按钮为下架）。操作后保持筛选、分页与备注滚动位置；当前页被清空时回退上一页。
- **学科与上架**：年级下拉选择器（与原同口径的 4 项统计，左对齐，菜单不被面板裁剪）+ 搜索学科，表格列出全部学科（种子库 22 行）：题数、待审核、已通过未上架、已驳回、已上架、上架进度条、快捷操作（通过并上架 / 下架）。
- **操作日志**：动作筛选 chips（全部 / 上架 / 下架 / 审核通过 / 驳回 / 批量操作 / 其他）+「刷新」，表格显示时间（本地时间，精确到分钟）、操作人、动作标签、题目 ID、备注 / 详情（取 `/api/admin/logs?limit=100`）；P2 起还包含题库导入（`import_bank`）、内容变更退回待审（`auto_reset_on_change`）、速记更新（`note_update`）、AI 模型配置（`ai_model_save`）、自动审核通过并上架（`auto_approve_publish`）、暂停 / 恢复自动审核、设置更新、隔离处理（`quarantine_*`）、解析生成应用（`ai_explain_apply`）、清理 AI 日志（`capacity_cleanup`）等新动作。
- **题库导入（`#/import`，P2）**：左侧「导入内容」（粘贴 JSON 或「选择文件」读入 bank.json，≤2MB / 1000 题）+「预检 / 确认导入」；右侧「预检报告」（总行数 / 有效 / 重复 / 冲突 / 失败 + 明细表：行号、题号、结果标签与说明）+「导入说明」。预检只读不写库；确认导入前会再次显示预检统计。新题一律待审未上架；同题号内容一致跳过；内容变化生成新版本并重置待审，已上架题自动下架并记日志；外部文件的 published / review / status 字段一律忽略。
- **知识点管理（`#/topics`，P2）**：年级 / 学科 / 搜索筛选 +「导出速记」；表格按「年级 + 学科 + 知识点」聚合题数、已上架、待审、速记条数与速记预览（60 字）；「编辑速记」弹窗 upsert 速记（可替换原文本），写 `note_update` 日志。
- **异常隔离（`#/quarantine`，P2）**：状态（待处理 / 已移出 / 已驳回 / 全部）/ 年级 / 学科筛选 + 4 张 KPI（待处理 / 答案冲突 / 题意不明确 / 来源未核实）；左右分栏（左隔离列表、右详情：题目、四选项与标准答案高亮、解析、学习提示、AI 审核结果、规则校验逐项结果、隔离原因红框）；操作「重新验证 / 移出隔离 / 驳回 / 仅通过 / 人工通过并上架」（人工通过并上架必须填备注并二次确认），处理结果全部写操作日志；隔离题不会下发给学生。
- **AI 模型（`#/ai-models`，P2）**：4 张 KPI（已启用模型 / 今日调用 / 今日失败 / 服务端密钥）；未配置密钥或未启用模型时显示橙色提示条；模型配置表（供应商 / 模型 ID / 用途 / 免费状态 / 许可依据 / 核验时间 / 每日限额 / 今日调用 / 启用开关 / 测试连接 / 编辑）+「+ 新增模型 / 编辑」弹窗（api_key_env 只填环境变量名，base_url 必须 https，每日限额 1–1000）+ 调用统计表（最近 50 条）与「清理过期日志」+「调用规则」卡（盲审只发题干与选项、失败暂停队列、不切换付费模型等硬性约束）。
- **自动审核（`#/auto-review`，P2）**：4 张 KPI（待验证 / 已通过 / 隔离中 / 今日 AI 调用）+「暂停自动审核 / 恢复」；8 步流程条；运行区（范围类型 + 年级 / 学科筛选、「使用 AI 盲审」勾选（未配置密钥禁用并说明）、「规则通过后自动上架」开关（即 `auto_publish_enabled`）、「开始自动审核 · 预计 N 题」，确认后同步执行、并发 1、每次最多 50 题）；任务队列表 + 最近结果表。
- **学习分析（`#/analytics`，P2）**：近 14 天 / 近 30 天切换；4 张 KPI（今日答题 / 今日正确率 / 今日活跃学生 / 累计答题）；近 N 天答题趋势柱状图（SVG，无记录日期显示 0）；学科分布、错题 Top 5、知识点掌握（≥80% 掌握 / 60–80% 巩固 / <60% 薄弱）、学生列表（只读最小化字段，不返回 openid / 手机号）、数据库容量卡（数据库大小 / 题目版本 / AI 日志 / 保留天数 +「清理过期日志」）。
- **用户列表（`#/users`，P3-A）**：搜索用户名；学生账号表（用户名 / 注册时间 / 答题数 / 正确率 / 最近活跃 / 偏好 / 会员徽标，按最近活跃排序），「查看档案」右侧只读面板（基本信息、学习统计、会员信息、最近练习、最近答题与错题 Top，全部真实查询、最小化字段）。
- **反馈管理（`#/feedback`，P3-A）**：状态与类型筛选 + 4 张 KPI；左右分栏（左列表最新在前，右详情）；「标记已处理 / 驳回」备注必填、写操作日志；题目纠错可「查看原题」跳审核工作台；侧栏徽标 = 待处理数。
- **套餐管理（`#/plans`，P3-A）**：4 张 KPI（启用套餐 / 累计已支付订单 / 累计收入 / 有效会员）；套餐表（现价元展示、分存储）；「新增 / 编辑」弹窗校验 code 格式、时长 1–3650 天、现价 0–100000 元、权益 ≤10 项；启用开关停用套餐不影响已购权益。
- **订单管理（`#/orders`，P3-A）**：状态筛选 + 单号 / 用户名搜索 + 4 张 KPI（今日订单 / 今日收入 / 累计收入 / 退款订单）；订单表 +「查看」详情（金额分转元、支付事件流水）与「退款」（二次确认，撤销对应权益，写 `refund` 幂等事件）。
- **会员管理（`#/members`，P3-A）**：状态筛选（有效 / 已过期 / 已撤销 / 全部）+ 搜索 + 4 张 KPI；会员列表（套餐 / 生效与到期 / 剩余天数 / 关联订单 / 状态）+「查看学习档案」；页脚说明权益顺延与退款撤销口径。
- **管理员账号（`#/admins`，P3-A）**：4 张 KPI（总数 / 当前登录 / 已禁用 / 最近新增）；管理员表（当前账号徽标、手机号脱敏、状态）；「新增管理员」（用户名 / 密码强度 / 可选手机号）、「重置密码」、「禁用 / 启用」（不能禁用自己、不能禁用最后一个可用管理员；禁用立即注销其会话，登录 403）。
- **系统设置（`#/system`，P3-A）**：运行配置状态（微信网页登录 / 小程序登录 / 支付模式，只显示「已配置 / 测试模式 / 未配置」，不显示密钥；数据库路径 / 运行版本 / 数据规模）；功能开关（会员 / 反馈，关闭立即生效并写 `system_settings` 日志）；站点公告（≤200 字，展示在学生端首页顶部）；数据备份（「立即备份」SQLite 在线 backup 到 `data\backups\xiaoju-manual-<时间戳>.db` 并列出备份；不提供在线恢复）。
- **账号设置**：顶栏「账号设置」或侧栏入口打开弹窗，改用户名（`PUT /api/me/username`）、改密码（`PUT /api/me/password`，需原密码；改后其他设备会话注销）；侧栏底部管理员菜单含「账号设置 / 退出登录」。
- **年级下拉选择器（`#subjTabs` 学科与上架，见 `docs\UI-优化方案-年级下拉.md`）**：外层 id 保留，内部由 `renderGradeSelect()` 重写为 `.asel`（原生 JS + 内联 SVG，零依赖）；`GRADE_OPTIONS` 固定 all / 7 / 8 / 9 四项始终显示，`gradeStats()` 从 `/api/admin/summary` 计算「学科数 · 题数 · 已上架」。触发器高 38px，菜单宽 312px 左对齐，支持 ↑/↓、Home/End、Enter/Space、Esc、Tab 与点击面板外关闭；P1 起概览页不再使用年级下拉（改为三行年级进度）。
- **响应式断点**：1180px（两列收窄）、1080px（侧栏收起为顶部横向导航条，分组标题隐藏）、900px（详情面板改为全屏抽屉，带关闭按钮；窄屏不自动默认选中）、640px（KPI 与表格的窄屏排布；登录页品牌区在 1000px 以下折叠为顶部条）。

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
后端接口测试共 99 项（原有 23 项 + P0 `test_p0_*` 7 项 + P1 增强 + P2 `tests/test_p2.py` 28 项 + P3-A `tests/test_p3.py` 20 项 + P3-B `tests/test_p3b.py` 21 项；隔离临时库运行、不碰真实库）；隔离临时库 + 8010 的浏览器 E2E PASS 706 项断言（第 0–39 节全部通过，含 P1 管理后台、P2 题库生产 / 自动审核、P3-A 商业闭环与 P3-B 合规接入断言）。

## P2 题库生产、免费 AI 模型、自动审核、异常隔离与学习分析

P2 在 `app/core.py` 尾部新增约 900 行核心逻辑 + `app/main.py` 26 个后台端点（全部 `require_admin`，学生 token 403；方案与验收见 `docs\P2-题库生产与自动审核方案与验收.md`）：

- **题库导入**：`POST /api/admin/import/preview`（只读预检，2MB / 1000 题限制，逐行返回 `new / unchanged / update / reset_published / invalid / duplicate / conflict` 动作与统计）与 `POST /api/admin/import/commit`（事务导入：新题待审未上架并写 v1 版本行；内容变化生成新版本并重置待审，已上架题自动下架并记 `auto_reset_on_change`；返回 `inserted / updated / unchanged / resetPublished / skipped / versionsCreated`）。
- **知识点与速记**：`GET /api/admin/topics`（按年级+学科+知识点聚合题数 / 已上架 / 待审 / 驳回，关联速记条数与 60 字预览）、`GET /api/admin/notes`、`PUT /api/admin/notes`（upsert 速记，`previousNote` 可替换原文本，写 `note_update` 日志）。
- **免费 AI 模型**：`GET/POST /api/admin/ai/models`、`PUT /api/admin/ai/models/{id}`（校验 `base_url` 必须 https、`api_key_env` 大写环境变量名、`daily_limit` 1–1000；`keyConfigured` 只返回布尔，绝不回显密钥）、`POST /api/admin/ai/models/{id}/test`（最小连通性测试：15s 超时、不重试、不跟随重定向；未启用或未配置密钥返回 409）、`GET /api/admin/ai/calls`、`POST /api/admin/ai/calls/cleanup`。模型调用只用标准库 `urllib`（`core._ai_request`），429/401/403/超时/网络错误 → 写 `ai_call_logs` 并置 `auto_review_paused=1`，不重试、不切换模型。
- **自动审核 / 自动解析**（`core.py` 纯函数 + 端点）：
  - 规则校验：`validate_structure`（4 选项 id 0–3、非空、answer 合法、年级 7/8/9）、`validate_unique`（选项文本数值归一化后互不相同，如 `3` 与 `3.0`、`−2` 与 `-2`）、`validate_program`（对 `m01–m18 / p01–p08 / c01–c04` 模板从题干提取数字独立复算，规则与 `docs/design/grok-package/junior/review.py` 的 `solve()` 一致，恰有一个选项匹配且等于 answer）、`validate_explanation`（1–360 字、无「略/同上/见答案」占位、模板题须含答案数值或选项文本）、`validate_source`（`original_draft` 且 `source_original_confirmed=1` 才自动发布）。
  - AI 盲审 `ai_blind_review`：只发送 `{grade, subject, prompt, choices}`，系统提示要求只返回 `{optionId, unique, suitable, explanation}`；与 answer 比对，`unique=false` / `suitable=false` / 选项不一致 / 返回格式不合格 → 隔离（`answer_conflict` / `ambiguous`）。
  - `POST /api/admin/auto-review/run`：同步执行、并发 1（模块级锁），范围 `ids / grade+subject（默认全部待审）/ all`，默认 50 上限 100；受 `auto_review_paused`（409）与模型 `daily_limit` 约束；写 `question_validations` + `review_jobs`，更新 `questions.validation_status / quarantined`；passed 且自动上架开启 → approved+published（写 `auto_approve_publish` 日志）；quarantined → 写 `quarantine_items`（open，同题去重更新）并确保下架。
  - `POST /api/admin/auto-review/explain`：模板题用确定性模板规则（`TEMPLATE_EXPLAIN`，30 类公式文案 + 程序复算值）生成解析；非模板题走 AI（未配置 409）；`apply=true` 生成新版本（v+1、重算 content_hash、重置待审并下架）。
  - `GET /api/admin/auto-review/summary|jobs`、`POST /api/admin/auto-review/pause`、`PUT /api/admin/auto-review/settings`。
- **异常隔离**：`GET /api/admin/quarantine`（题目信息 + 最新验证摘要 + 原因计数）、`POST /api/admin/quarantine/{id}/revalidate`（重跑校验，通过则 released）、`POST /api/admin/quarantine/{id}/resolve`（`approve_publish` 必须填备注 / `approve` / `reject` 下架 / `release` 回待审），全部写 `quarantine_*` 日志。
- **学习分析与容量**：`GET /api/admin/analytics/overview?days=14|30`（today / totals / daily 按本地日期补零 / byGrade / bySubject）、`GET /api/admin/analytics/questions`（错题 Top）、`GET /api/admin/analytics/topics`（≥80% 掌握 / 60–80% 巩固 / <60% 薄弱）、`GET /api/admin/users`（只读最小化字段：id / username / createdAt / attempts / accuracy / lastActiveAt / 偏好，不含 openid、手机号、密码哈希）、`GET /api/admin/capacity`（库文件大小、20 张表计数、版本数、AI 日志数与最早时间、保留天数）、`POST /api/admin/capacity/cleanup`。

## P3-A 会员套餐、订单与测试支付、会员管理、用户与反馈、管理员账号、系统设置与备份

P3-A 在 `app/core.py` 新增约 900 行核心逻辑 + `app/main.py` 26 个端点（学生端 8 个 + 管理端 18 个，管理端全部 `require_admin`；方案与验收见 `docs\P3-A-商业与用户体系方案与验收.md`）：

- **会员套餐与订单（学生端）**：`GET /api/membership/plans`（启用中的套餐列表，`membership_enabled=0` 时 `enabled=false`）、`GET /api/membership/me`（当前权益：状态 / 套餐 / 生效与到期）、`POST /api/membership/orders`（下单：金额与套餐名称按服务端当前套餐定格，客户端传价无效）、`GET /api/membership/orders`（我的订单最近 50 条）、`POST /api/membership/orders/{id}/mock-pay`（测试支付：幂等，重复支付返回首次结果；写入 `create:<order_no>` / `mock-pay:<id>` 幂等事件；新权益从 max(现在, 当前最晚未过期权益到期) 起算、到期 = 起点 + 套餐天数，即**续费顺延不覆盖**）、`POST /api/membership/orders/{id}/cancel`（取消待支付）、`POST /api/membership/orders/{id}/prepay`（微信支付：未配置 `WECHAT_PAY_*` 商户参数返回 501 并说明「未接入」，**不做假成功**）。支付模式由 `config.payment_config()` 决定：6 个 `WECHAT_PAY_*` 环境变量全部非空才进入 wechat 模式，否则 mock。
- **反馈（学生端）**：`POST /api/feedback`（类型 `question_error|suggestion|other`、内容 5–500 字、可选关联题号须存在；`feedback_enabled=0` 时 409）、`GET /api/feedback/mine`。
- **商业管理（管理端）**：`GET|POST /api/admin/plans`、`PUT /api/admin/plans/{id}`（code 2–20 位 `^[a-z0-9_]{2,20}$`、名称 1–20 字、时长 1–3650 天、现价 0–10000000 分、权益 ≤10 项；种子三档 月卡 30 天 ¥19.9（原价 ¥29.9）/ 季卡 90 天 ¥49.9（原价 ¥89.7）/ 年卡 365 天 ¥168（原价 ¥358.8））、`POST /api/admin/plans/{id}/toggle`（停用不影响已购权益）、`GET /api/admin/orders`（状态 / 单号 / 用户名筛选 + 今日与累计收入汇总）、`POST /api/admin/orders/{id}/refund`（撤销对应权益为 `revoked`、订单置 `refunded`、写 `refund:<id>` 幂等事件，重复退款被拒）、`GET /api/admin/members`（权益状态筛选 active/expired/revoked/all + 汇总）。
- **用户与反馈（管理端）**：`GET /api/admin/users`（P3-A 起行内含会员状态徽标 active/expired/none，按最近活跃排序）、`GET /api/admin/users/{id}`（只读学习档案：基本信息、答题 / 正确率 / 错题 / 收藏、会员信息、最近练习与最近答题；复用 `_streak_days` 等真实统计，最小化字段）、`GET /api/admin/feedback`、`POST /api/admin/feedback/{id}/resolve`（`action=resolve|reject` + 必填备注，写 `feedback_resolve` / `feedback_reject` 日志；`admin_summary.feedbackOpen` 驱动侧栏徽标）。
- **管理员账号（管理端）**：`GET|POST /api/admin/admins`（创建：用户名 2–16 位、密码 ≥8 位且含字母数字、手机号可选唯一；PBKDF2 哈希存储）、`POST /api/admin/admins/{id}/disable|enable`（不能禁用自己、不能禁用最后一个可用管理员，违规 409；禁用删除其全部会话，登录 403）、`POST /api/admin/admins/{id}/reset-password`（写日志；保留操作人自身会话，注销目标管理员现有会话）。手机号一律脱敏返回（`138****1234`），不回显 openid / 哈希。
- **系统设置与备份（管理端）**：`GET /api/admin/system`（运行版本 `APP_VERSION=0.1.0-test`、库文件大小与路径、各表计数、微信 / 小程序 / 支付配置状态（只显示「已配置 / 测试模式 / 未配置」）、功能设置、备份列表）、`PUT /api/admin/system/settings`（`membership_enabled` / `feedback_enabled` / `site_notice` ≤200 字，写 `system_settings` 日志）、`POST /api/admin/system/backup`（`sqlite3` 在线 `backup()` 到 `data\backups\xiaoju-manual-<时间戳>.db`）、`GET /api/admin/system/backups`；`GET /api/admin/users` / `GET /api/admin/system` 不做在线恢复（恢复需停服手动覆盖库文件）。`users` 表新增 `disabled` 列：禁用管理员在密码登录与会话校验两处都返回 403 / 拒绝。
- **测试**：`tests/test_p3.py` 20 项覆盖上述全部校验、幂等、权限（学生 token 403、未登录 401）与迁移幂等；全部通过后端单测共 78 项。

## P3-B 合规文档与同意、数据导出与注销、登录限流、小程序登录与部署准备

P3-B 在 `app/legal.py`（新文件）+ `app/core.py` + `app/main.py` 新增 13 个端点（学生 7 + 管理端 4 + 小程序 2；方案与验收见 `docs\P3-B-合规与正式接入方案与验收.md`）：

- **合规文档与同意**：`GET /api/legal/docs`、`GET /api/legal/docs/{type}`（公开，terms/privacy/minor，未知 404）、`POST /api/legal/consent`（学生，幂等 `INSERT OR IGNORE`，返回与 `/api/me/account` 同构）；`GET /api/me/account`（注销申请状态 + 同意记录 + 文档同意状态）。`require_consent` 辅助在 `consent_enforced=1` 时对练习创建 / 答题提交 / 反馈 / 下单 / 导出 / 注销申请返回 403「请先阅读并同意《用户协议》和《隐私政策》」（默认 0 不拦截）。文档正文与实际功能一致：只收集微信 openid/unionid、头像、站内用户名、学习记录、订单、反馈与安全日志，不收集手机号与微信昵称；联系方式 `{contact}` 占位由 `contact_info` 替换。
- **数据导出与注销**：`GET /api/me/export`（JSON 附件，不含 `password_hash` / openid / unionid / mini_openid / token；`user:<id>:export` 10 分钟 3 次限流）；`POST /api/me/deletion-request`（`confirm` 必须为「注销账号」，reason ≤200 字；`user:<id>:deletion` 限流；pending 去重 409；7 天冷静期）、`POST /api/me/deletion-request/cancel`。登录路径（`wechat_exchange_ticket` / `wechat_mock_login` / `wechat_mini_login`）统一 `check_login_allowed`：`deleted_at` 非空或 pending 到期 → 先在事务内执行注销再 403「账号已注销」。`_finalize_deletion`（事务内）：删除 `student_prefs` / `favorites` / `mistakes` / `attempts` / 练习会话与题序 / `feedback` / `user_consents` / `sessions` / `user_entitlements`，账号匿名化（`已注销用户_<id>`、`deleted:<id>`、微信标识与密码置 NULL、`disabled=1`、`deleted_at`），订单与支付事件去标识保留，写 `account_deleted` 日志。管理端：`GET /api/admin/deletion-requests`（筛选 + 计数）、`POST /api/admin/deletion-requests/{id}/execute|cancel`。
- **登录限流与安全**：`auth_rate_limits` 表 + `auth.py` 常量（可被测试 `mock.patch.object` 覆盖）：管理端登录失败锁定（`admin:<sha256(identifier)>` 5 次 / 15 分钟 + `adminip:<ip>` 30 次 / 15 分钟，锁定 900 秒，锁定期内正确密码也 429「登录失败次数过多，请 N 分钟后再试」，成功清零，文案不泄露账号是否存在）；学生登录 IP 限流（`studentip:<ip>` 120 次 / 分钟，超限 429）；`POST /api/admin/compliance/unlock` 解锁并写 `rate_limit_unlock` 日志。安全响应头中间件：`X-Content-Type-Options: nosniff`、`Referrer-Policy: strict-origin-when-cross-origin`、`X-Frame-Options: SAMEORIGIN`、`Permissions-Policy: camera=(), microphone=(), geolocation=()`。
- **小程序登录与生产守卫**：`config.env()/is_production()/trust_proxy()`（`APP_VERSION=0.2.0`）；`GET /api/auth/wechat/mini/config`（公开，不返回 appId）；`POST /api/auth/wechat/mini-login`（配置 `WECHAT_MINI_APP_ID/SECRET` 后 `_mini_code2session` 调 `jscode2session`（超时 5 秒；errcode 40029/40163 → 401，网络错误 → 502），不保存 session_key；`unionid` 非空时与网页账号打通（`_upsert_wechat_student(source="mini")` 用 `mini_openid` 列）；未配置时非生产 mock（`mockmini:<wxid>`），生产 503）。生产守卫：`XIAOJU_ENV=production` 时 `mock-login` → 403「生产环境已禁用模拟登录」、`mock-pay` → 403「生产环境已禁用测试支付」。
- **管理端合规与安全**：`GET /api/admin/compliance`（环境 `env/version/production/checks`（运行环境、微信网页 / 小程序登录、微信支付、联系信息、强制同意、HTTPS 回调域名、数据目录可写、备份目录 9 项）、文档与同意统计、注销计数、当前锁定列表）、`GET /api/admin/system` 扩展 `environment.checks` 与 `consent_enforced` / `contact_info` 设置、`PUT /api/admin/system/settings` 扩展两项；`admin_summary` 新增 `deletionOpen`（侧栏徽标）。后台新增「注销申请」「合规与安全」两个视图（侧栏 8 组 19 视图）；登录页锁定提示与按钮倒计时。
- **测试**：`tests/test_p3b.py` 21 项（清单见文件树注释）；后端单测共 99 项，E2E 706 项断言（第 0–39 节）。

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
| `question_versions` | 题目版本表（P2）：题干、选项、答案、解析、速记按版本集中保存，`question_id + version` 唯一，`content_hash` 内容哈希，`created_by` / `change_note` 记录来源（migration 回填 / import 导入 / 模板或 AI 解析生成） |
| `question_validations` | 自动审核验证记录（P2）：每次运行绑定题目内容哈希与验证器版本，`rules_json` 规则逐项结果、`ai_result_json` AI 结论、`verdict`（passed/quarantined/pending/failed）与原因码 |
| `quarantine_items` | 异常隔离库（P2）：`reason_code`（answer_conflict/ambiguous/source_unverified/format_error/explanation_invalid/ai_unavailable）、`detail_json`、`status`（open/released/rejected）与处理人 / 备注；隔离题不下发给学生 |
| `ai_models` | 免费 AI 模型配置（P2）：供应商、模型 ID、用途、`base_url`、`api_key_env`（只存环境变量名，绝不存密钥明文）、免费状态、许可依据、每日限额、启用开关 |
| `ai_call_logs` | AI 调用日志（P2）：模型、用途、题目、状态（ok/error/rate_limited/timeout/skipped）、HTTP 码、Token、耗时、错误；不含密钥与学生个人信息，`expires_at` 到期由启动与清理接口删除 |
| `review_jobs` | 自动审核任务队列（P2）：题目、阶段（rules/ai_review/ai_explain）、状态、模型、尝试次数与错误 |
| `membership_plans` | 会员套餐（P3-A）：`code` 唯一（小写字母数字下划线）、名称、描述、时长天数、现价 / 原价（分）、权益 JSON、排序、启用开关；启动时种入月卡 / 季卡 / 年卡三档 |
| `orders` | 会员订单（P3-A）：单号 `XJ<时间戳+随机>`、用户、套餐快照（名称 / 金额下单时定格）、金额（分）、状态 `pending/paid/cancelled/refunded`、支付方式 `mock/wechat`、下单 / 支付 / 退款时间 |
| `payment_events` | 支付事件幂等表（P3-A）：订单、事件类型、`idempotency_key` 唯一（`create:<单号>` / `mock-pay:<id>` / `cancel:<id>` / `refund:<id>`），防重复扣款与重复退款 |
| `user_entitlements` | 会员权益（P3-A）：用户、来源订单、生效 / 到期时间、状态 `active/expired/revoked`；续费顺延（新权益从当前最晚到期起算），退款撤销 |
| `feedback` | 学生反馈（P3-A）：类型 `question_error/suggestion/other`、内容 5–500 字、可选关联题号、状态 `open/resolved/rejected`、处理备注 / 处理人 / 处理时间 |
| `user_consents` | 合规同意记录（P3-B）：用户 × 文档（terms/privacy/minor）× 版本唯一，`agreed_at`；版本升级后需重新同意 |
| `account_deletion_requests` | 账号注销申请（P3-B）：原因、状态 `pending/cancelled/completed`、申请 / 计划执行（7 天冷静期）/ 撤销 / 完成时间与处理人 |
| `auth_rate_limits` | 登录限流与锁定（P3-B）：key（`admin:<哈希>` / `adminip:<ip>` / `studentip:<ip>` / `user:<id>:export|deletion`）、计数、窗口起点、锁定截止时间 |
| `app_settings` | 应用设置（P2，键值表）：`auto_review_paused`、`auto_publish_enabled`、`ai_log_retention_days`、`source_original_confirmed`；P3-A 新增 `membership_enabled`、`feedback_enabled`、`site_notice`；P3-B 新增 `consent_enforced`（默认 0）、`contact_info`（默认空） |

> 旧的 `verification_codes` 表已删除。`init_db()` 启动时自动迁移旧库：旧 `users` 表缺少 `wechat_openid` 时在事务内重建（保留原有账号数据，放开手机号、密码非空限制），并清理过期的 state / ticket；P2 起还会幂等补齐 `questions` / `attempts` 的增量列、为没有 v1 版本行的存量题回填 `question_versions`（`created_by='migration'`）、写入 `app_settings` 默认项、种入 2 个默认停用的智谱模型并清理过期 AI 调用日志；P3-A 起还会幂等建 5 张商业与用户表、为旧 `users` 补 `disabled` 列（默认 0）、写入 `membership_enabled` / `feedback_enabled` / `site_notice` 默认设置并在套餐表为空时种入三档套餐；迁移只新增、不删除，重复启动不重复插入。`users` 表 P3-A 起含 `disabled` 列（禁用管理员，默认 0），P3-B 起含 `mini_openid`（部分唯一索引）与 `deleted_at` 列。

> 表结构以 `server\app\db.py` 的 `SCHEMA` 为准（测试版 SQLite）；`初中后台开发包\schema.sql` 是正式版 PostgreSQL 设计，两者字段并不完全相同。

## 测试版现状说明

- 本目录是**测试版实现**：SQLite 单库、FastAPI 单体、原生 HTML 后台；`初中后台开发包\` 里的 PostgreSQL 双端 + worker 方案**尚未实现**，仅作为正式版参考保留。P2 已在测试版口径内落地：题库导入 / 知识点管理、免费 AI 模型配置（线上免费模型 + 环境变量密钥）、自动审核（规则校验 + 可选 AI 盲审）、异常隔离、题目版本化与学习分析（详见上文 P2 章节）；未做 worker 异步队列与多端部署。AI 盲审与解析生成的真实模型调用未联网验证（本机未配置 `ZHIPU_API_KEY`；接口层用 mock 验证了成功 / 限流 / 超时 / 格式不合格与「未配置 → 409 + 仅规则校验」的降级路径）。
- 当前库中 348 题是批量上架的，**没有逐题人工审核**（审核备注已写明），正式使用前请在后台逐题复核。
- 学生端微信登录已按微信开放平台「网站应用」OAuth2 流程实现，但**尚未用真实微信参数联调**（单元测试里用 mock 替换了换码函数，E2E 里只验证了授权 URL 与测试模式；未实际访问微信服务器）。未配置 `WECHAT_APP_ID / WECHAT_APP_SECRET` 时运行在「测试模式·模拟微信登录」，只适合本地演示与内部测试；正式对外前需配置真实参数、部署到已备案的 HTTPS 公网域名（`127.0.0.1` 收不到微信回调）并完成联调。
- 真实库 `data\xiaoju.db` 现状（2026-12-28 P1 收尾时只读核对，未写入/未删除/未修改）：questions 348（全部 `approved` 且 `published = 1`）、notes 78、attempts 89（84 条旧记录 `session_id` 为 NULL，5 条来自下述真实练习会话）、favorites 10、mistakes 6、review_log 33、users 2（学生 `小橘679980` 与管理员 `Admin`）、sessions 5、wechat_states 0（此前 1 条为该用户本地 09:44 模拟微信登录的待过期一次性 state，重启时由 `init_db()` 按设计清理过期记录，见 `server\app\db.py`）、wechat_tickets 0、student_prefs 1、practice_sessions 1（`completed`）、practice_session_items 5。其中 `student_prefs` 1 条为小橘679980 在真实站点保存的七年级 / 生物学偏好（本地 09:18:53）；`practice_sessions` 1 条为同一用户 2026-12-28 10:08 前后在真实站点完成的一次 5 题练习（5 条 `practice_session_items`、5 条带 `session_id` 的 `attempts`，错题 6、收藏 10 随之变化）；均为真实用户操作，不是测试数据。sessions 5 为旧会话过期清理一条 + 新登录一条的结果。接口测试与端到端测试都使用隔离的临时数据目录，不会写入真实库。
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
- **数据库回滚 / 恢复**：停服后复制 `后端\data\xiaoju.db` 备份；恢复时停服，用备份文件覆盖 `data\xiaoju.db` 后重新启动。回滚会丢失备份之后的真实学习记录（如 P0 后新增的偏好、会话与答题），操作前先另存当前库。P2 迁移同样只增不删（新表 + `questions` / `attempts` 增量列 + 版本回填），迁移前的完整备份在 `后端\data\backups\`；如需回滚到 P1 代码，直接切回上一提交重启即可，旧代码会忽略 P2 新表与新增列（旧记录的新列保持默认值），数据库文件无需回滚。
