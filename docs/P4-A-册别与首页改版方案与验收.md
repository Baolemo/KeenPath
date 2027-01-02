# 小橘练习 · P4-A 方案与验收（册别维度 / 学科收窄 / 首页改版 / 缺陷修复）

> 依据：`4mv06xp1ux13f.doubao.link` 全流程实测报告 v3（2027-01-02）的 4 项产品决策与 3 个缺陷 + 用户提供的《上下册选择-设计稿 v1》5 屏（`docs/design/上下册选择-设计稿.html`，由用户附件提供，另见本文件末尾「效果图索引」）。
> 本轮 = **P4-A**（数据维度 + 首页改版 + 修复）；**P4-B** 另排（章节化练习、速记三态、试卷中心、小程序同步、扩题工具）。

## 0. 交接摘要（先读这一段）

1. **产品决策（本轮落地）**：① 分上/下学期（七上…九下六册）；② 首页按「小四门宝典」信息架构改版；③ 下线语文 / 数学 / 英语（保留 道德与法治、历史、地理、生物学 + 物理、化学）；④ 年级保持 7–9。
2. **数据增量（幂等迁移，先备份）**：`questions` 加 `term`（up/down，默认 `up`）与 `retired`（0/1，默认 0）；`student_prefs` 加 `term`；`practice_sessions` 加 `term`。**notes 表不加列**（按册通过同册已发布题目反查）。
3. **存量处置**：`UPDATE questions SET retired = 1 WHERE subject IN ('语文','数学','英语')`（幂等）；存量小四门 + 理化题目 `term` 默认 `up`，由后台「学科与上架」按册批量调整（不编造归属）；旧活跃会话（无 term）继续可用但界面标注。
4. **学生端**：首页改版（公告条 / 册别选择器 VolBar + 六册矩阵 VolSheet / 3 张学习数据卡 / 今日目标小条 / 2×2 学科卡 / 四宫格含成绩单 / 会员条）；练习设置、练习、速记、错题本、收藏、成绩单全部按当前册联动；切换册别调用 `PUT /api/prefs` 记住。
5. **管理后台**：学科与上架增加「册别」列 + 勾选批量设置上/下册；已下线（语数英）题目不出现在学生端与管理端默认列表，可在「已下线」筛选中查看；导入格式支持 `term` 字段。
6. **缺陷修复（报告实测发现）**：① 站点公告学生端不展示；② 「我的」页会员卡与下一张卡片零间距；③ 「账号与数据」打开合规文档返回时丢失上下文；④ 续练恢复后答题卡不区分对错；⑤ 后台关键操作改自定义对话框、退款备注必填、学习档案抽屉 1440 溢出。
7. **兼容硬约束**：`/api/health`、`/api/meta`（空库 `{"grades":[],"totalPublished":0}`）、`/api/auth/wechat/config` 结构不变；`/api/meta`、`/api/questions`、`/api/notes`、`/api/overview`、`/api/stats` 的 `term` 参数可选，不传 = 沿用旧行为（保证旧测试与旧客户端）。
8. **测试**：新增 `tests/test_p4.py`；原有 99 项保留通过（测试夹具里的数学题 `retired=0` 不受影响）；E2E 保留全部既有断言语义、适配首页 DOM 变化；新增截图 65 起。

## 1. 背景与目标

### 1.1 实测报告结论（摘要）

- 主链路全部跑通（94 步 89 通过，0 JS 报错），但**商用前必须解决 3 个缺陷**：站点公告学生端不可见、「我的」页卡片零间距粘连、合规文档返回丢上下文。
- **7 个体验问题**：续练恢复后答题卡不区分对错、后台关键操作原生 confirm/prompt、退款备注可留空、学习档案抽屉 1440 溢出等。
- **决策**：分上/下学期；首页改版对标「小四门宝典」；去掉语文 / 数学 / 英语；年级 7–9。
- **数据现实**：348 题中语数英 198 题下线后剩 150 题（物理 80、化学 40、小四门 30）；速记 78 条 → 42 条。**小四门每科每册平均 1–2 题**，所以本阶段必须在 UI 上如实表达「本册题目少 / 暂无题目」，不能制造空练习。

### 1.2 P4-A 目标

1. 以「册」为最小组织单位：六册（七上 / 七下 / 八上 / 八下 / 九上 / 九下），全站可切换、可记忆、可比较进度。
2. 首页信息层级改为「一眼选册开练」：公告条 → 问候 + 册别选择器 → 3 张学习数据卡 → 今日目标小条 → 2×2 学科卡 → 四宫格（错题重练 / 我的收藏 / 成绩单 / 考点速记）→ 会员条。
3. 学科收窄为 6 科，按年级规则展示：七年级 4 科（道法 / 历史 / 地理 / 生物学）、八年级 5 科（+物理）、九年级 6 科（+物理 / 化学）；某科本册 0 题 → 灰置「即将上线」。
4. 修掉 3 个确认缺陷 + 4 个体验问题。

## 2. 数据库增量（幂等迁移，先停服备份真实库）

写入 `app/db.py` 的 `SCHEMA`（新列无法用 CREATE 覆盖，全部走 `_migrate` 的 `ALTER TABLE`）与 `_migrate`：

```sql
ALTER TABLE questions  ADD COLUMN term TEXT NOT NULL DEFAULT 'up';       -- 'up' | 'down'
ALTER TABLE questions  ADD COLUMN retired INTEGER NOT NULL DEFAULT 0;    -- 1 = 已下线（语数英）
ALTER TABLE student_prefs ADD COLUMN term TEXT NOT NULL DEFAULT 'up';
ALTER TABLE practice_sessions ADD COLUMN term TEXT NOT NULL DEFAULT 'up';
CREATE INDEX IF NOT EXISTS idx_questions_term ON questions(grade, subject, term, published, retired);
```

幂等处置（每次 `init_db()` 可重复执行，不影响测试临时库 —— 测试库此时无数据）：

```sql
UPDATE questions SET retired = 1 WHERE subject IN ('语文','数学','英语') AND retired = 0;
```

说明：

- **notes 不加列**：速记按「年级 + 学科 + 知识点」共享，按册筛选时用同 `grade+subject+topic` 下 `published=1 AND retired=0 AND term=?` 的题目反查（有题即显示）。
- 存量小四门与理化题目的 `term` 一律默认 `up`；**不要按题号/名字猜册别**，由教研在后台「学科与上架」用批量设置调整（P4-A 交付该功能）。
- `student_prefs.term` 记录学生选择；不写 `vol` 列（`grade + term` 由前端拼成「七上」等）。
- `practice_sessions.term` 是创建时的快照；旧会话 `term` 默认 `up`（界面按快照展示，不阻断续练）。

## 3. 后端接口增量

统一约定：`ApiError(status, message)`；学生接口 `require_student`，管理端 `require_admin`；写日志；错误信息保持中文可读。

### 3.1 学科白名单与顺序

- `app/core.py`：`SUBJECT_ORDER = ["道德与法治", "历史", "地理", "生物学", "物理", "化学"]`（仅用于排序；白名单外的学科若在库中存在仍按原有排序规则附在后面，保证测试与兼容）。
- 学生端所有查询的「可见题目」统一加 `retired = 0` 条件（与 `PUBLISHED_SQL` 合并为常量，避免漏改）。
- 年级应有学科（用于「即将上线」卡）：
  - 七年级：道德与法治 / 历史 / 地理 / 生物学
  - 八年级：+ 物理
  - 九年级：+ 物理 / 化学
  - 定义函数 `expected_subjects(grade) -> list[str]`。
- 会员权益文案：`app/db.py` 套餐种子 `features_json` 的「全部学科题库」→「道法 · 历史 · 地理 · 生物 · 物理 · 化学全科题库」（已售订单快照不变）。

### 3.2 学生端查询接口（新增可选 `term` 参数，不传 = 全部）

- `GET /api/meta?term=up|down`：按册过滤；不传 `term` 时**行为与响应结构完全不变**（空库仍 `{"grades":[],"totalPublished":0}`）。
- `GET /api/questions?grade&subject&term&...`：`term` 可选；`subject` 若为已下线学科（语文/数学/英语）→ 422「该学科已下线」。
- `GET /api/notes?grade&subject&term`：`term` 可选；按册反查规则见 §2。
- `GET /api/overview?term=`、`GET /api/stats?term=`：`term` 可选，过滤统计口径。
- `GET /api/prefs` 响应增加 `term`（并保留原字段）；`PUT /api/prefs` body 增加可选 `term`（`up|down`，非法 422），保存后返回同 `/api/prefs`。
- `POST /api/practice/sessions` body 增加可选 `term`（缺省取 `student_prefs.term`）；创建时把 `term` 写入会话行；组题条件包含 `term`；会话详情 / 结果返回 `term`。
- **默认册别规则**：`def default_term(today=None) -> str`：9–12 月与 1 月 → `'up'`；2–7 月 → `'down'`；8 月 → `'up'`（暑假默认上册）。仅在学生从未保存过 `term` 时用于展示推荐（`student_prefs.term` 默认 `up`，首次保存后以保存值为准；`/api/home` 返回 `termAuto` 标记是否为自动推荐）。
- `GET /api/home` 响应**新增**（不改已有字段名与语义）：
  ```json
  {
    "prefs": {"grade": 7, "term": "up", "subject": "历史", "source": "saved", "updatedAt": "..."},
    "termAuto": false,
    "notice": "站点公告文本或空字符串",
    "today": {"done": 12, "goal": 15, "remaining": 3},
    "stats": {"studyDays": 12, "streak": 12, "totalAttempts": 156, "accuracy": 82},
    "termSummary": {
      "grade": 7, "term": "up",
      "subjects": [{"subject": "历史", "questionCount": 3, "topicCount": 3, "attempted": 0, "available": true}],
      "subjectCount": 4, "attempted": 12, "questionCount": 150
    },
    "volumes": [
      {"grade": 7, "term": "up",   "label": "七上", "questionCount": 120, "subjectCount": 4, "attempted": 12, "available": true},
      {"grade": 7, "term": "down", "label": "七下", "questionCount": 0,   "subjectCount": 0, "attempted": 0,  "available": false},
      {"grade": 8, "term": "up",   "label": "八上", "...": "..."},
      {"grade": 8, "term": "down", "label": "八下", "...": "..."},
      {"grade": 9, "term": "up",   "label": "九上", "...": "..."},
      {"grade": 9, "term": "down", "label": "九下", "...": "..."}
    ],
    "gradeSubjects": [{"subject": "道德与法治", "questionCount": 3, "topicCount": 3, "attempted": 1, "available": true}, ...]
  }
  ```
  - `available = questionCount > 0`；`gradeSubjects` 按 `expected_subjects(grade)` 顺序给出（含 0 题科目，供首页画灰置「即将上线」卡）。
  - `notice` 来自 `app_settings.site_notice`（**这是缺陷 ① 的修复**：后台保存的公告必须出现在学生端首页）。

### 3.3 管理端：学科与上架（册别管理）

- `GET /api/admin/subjects`（若不存在则在本阶段补充；已有 `/api/admin/topics`、`/api/admin/summary` 可复用）→ 至少返回：按 `grade × subject × term` 的题量、已发布数、待审数、已下线数。
- `POST /api/admin/questions/set-term` body `{ ids: [str] }`（≤200 个）与 `{ grade, subject, fromTerm?, toTerm }`（批量按条件）→ 设置 `term`；写日志 `question_set_term`；返回 `{ updated: n }`。
- 题目列表接口（`/api/admin/questions`）增加 `term` 过滤与响应字段 `term`、`retired`；默认排除 `retired=1`，传 `retired=1` 才看已下线。
- 导入格式 `bank.json` 支持可选 `term`（接受 `上`/`上册`/`up`/`down`/`下`/`下册`，归一为 `up`/`down`；缺失默认 `up`，不报错）。
- 知识点管理 / 学习分析按册统计（可选 `term` 参数，不传 = 全部）。

## 4. 学生端页面方案（对齐效果图）

### 4.1 首页（`student-home-p4.png` / `student-home-down-p4.png`）

自上而下：

1. **公告条**：`/api/home.notice` 非空时显示（📢 公告 + 单行截断 + 关闭 ✕，关闭状态按公告内容 hash 记到 `localStorage`，内容变化后重新出现）。
2. **品牌行**：橘色 mark + 「小橘练习」+「初中 · 四选一」角标 + 右侧头像（进我的）。
3. **问候区**：「下午好，{username}」+ 「今天也要加油呀 · 已连续学习 N 天」（无记录时改为「欢迎来到小橘练习」）。
4. **册别选择器 VolBar**（高 44px，圆角 16px）：
   - 左：年级胶囊 `七上 · 七年级 ▾`（点击打开 VolSheet）；
   - 右：分段 `● 上册 9–1月 | ● 下册 2–7月`（当前册高亮：上册=橙 `#f08a12`、下册=绿 `#1c9a72`，滑块 200ms 过渡）。
   - 点击切换 → 调 `PUT /api/prefs {grade, term}` → 重新拉 `/api/home` → 顶部 toast「已切换到 七年级下册」。
5. **3 张学习数据卡**：学习天数（`stats.studyDays`）、做题数量（`stats.totalAttempts`）、正确率（`stats.accuracy%`）。
6. **今日目标小条**：深绿底 `今日目标 {done}/{goal} 题` + 副标题「{七上} · 还剩 {remaining} 题」（今日已完成时「今日目标已完成」）+ 进度条 + 右侧按钮「继续 › / 开始 ›」（有未完成会话则「继续」，否则「开始」）。
7. **学科区标题**：`{上册|下册} · 学科` + 右侧「{subjectCount} 科 · 已练 {attempted} 题」。
8. **2×2 学科卡**（`grid-template-columns: 1fr 1fr`）：
   - 卡内：学科字块（道/史/地/生/物/化，按学科取色）、学科名、`{questionCount} 题 · {topicCount} 章`（章 = 知识点数，文案用「个知识点」以避免与 P4-B 章节混淆，或统一「章」——**以「章」为准**，P4-B 会真正引入章节）、进度条 + `{attempted}/{questionCount}`、右下「去练习 ›」。
   - `available=false`（0 题）→ 灰底虚线卡 + 「即将上线」按钮（点击 toast「本册即将上线，换一册看看」）。
   - 点击卡片 → 进入练习设置（预选该学科 + 当前册）。
9. **四宫格工具**：错题重练（角标=当前册错题数）、我的收藏（角标）、成绩单（新）、考点速记。
10. **会员条**：未开通时显示「开通会员 · 解锁全部学科题库与学习报告 / 去看看 ›」（→ 会员中心）；已开通显示会员到期日。
11. **底部 Tab**：保持 5 个（首页 / 练习 / 错题本 / 速记 / 我的）。

### 4.2 六册矩阵面板 VolSheet（`student-volume-sheet-p4.png`）

- 底部抽屉 + 半透明遮罩；标题「选择学习册别」+ 副标题「切换后，首页、练习、速记都会同步到这一册」。
- 3 列（七年级 / 八年级 / 九年级，列头带 `{n} 科`）× 2 行（上册 / 下册，左列彩色标签）。
- 每格：册名（七上…）+ `{n} 科 · {m} 题` + 进度条 + `已练 {k} 题`；当前册橙色描边 + 右上勾选角标；0 题册灰底虚线 + 「即将上线」不可点（点击 toast）。
- 底部提示条：默认规则说明 + 灰底虚线册暂无题目。
- 主按钮「进入 {年级}{册} →」关闭面板并保存；说明「选择会被记住，下次打开仍是这一册」。

### 4.3 练习设置 / 练习（按册）

- `SetupView.vue`：顶部显示当前册别卷标（`七上`）并可切换；默认学科从 `预计学科` 里选第一个有题的（**移除硬编码「数学」**）；知识点列表来自 `/api/meta?term=`。
- `PracticeView.vue` / `FocusQuiz.vue` / `ResultView.vue`：会话带 `term`，结果页显示册别；「再练一组」保持同册。
- 续练卡：按当前册显示（未完成会话属别册时提示「上次在 七下 有未完成练习，点击继续」）。

### 4.4 速记（按册）

- `NotesView.vue`：顶部册别胶囊（VolChip：`七上 上册 ▾`，点开 VolSheet）+ 三态统计位（本阶段只展示「本册共 {n} 条 / 已涉及 {k} 个知识点」，**三态掌握度放 P4-B**）+ 按学科分组的速记列表（学科字块 + 知识点 + 速记正文 + 用到的题数）。

### 4.5 错题本 / 收藏

- 顶部加「当前册 / 全部」切换（默认当前册），每条记录显示册别 chip（`七上`）；为空时提示「本册暂无错题，可切到全部查看」。

### 4.6 成绩单（新视图 `ReportView.vue`）

- 进入：首页四宫格「成绩单」或「我的」页入口。
- 内容（按当前册）：3 张统计卡（已练题数 / 正确率 / 学习天数）、分学科正确率条（学科名 + 已练 + 正确率）、最近 5 次练习（时间 / 学科 / 题数 / 正确率）；空态「本册还没有练习记录，去练一组试试」。

### 4.7 合规文档返回上下文（缺陷 ③）

- `LegalDocView.vue` 记录来源视图（`from: 'consent' | 'account' | 'login'`），点返回回到来源页；从「账号与数据」进入再返回必须回到「账号与数据」而不是「我的」。

### 4.8 「我的」页卡片间距（缺陷 ②）

- `.card + .card { margin-top: 12px }` 或统一卡片间距，会员卡与下一张卡片不再 0 间距粘连；标题不再贴边。

### 4.9 续练答题卡状态（缺陷 ④）

- 续练恢复后，答题卡上已作答的题按对错着色（绿=对 / 红=错 / 灰=未答），并在结果区显示已答进度；数据来自会话已有答题记录（`practice_session_items` / `attempts`），不改表结构。

## 5. 管理后台（`后端/admin/index.html`）

1. **学科与上架**：学科分组增加册别维度——每个 `年级 × 学科` 下分「上册 / 下册」两行（题量、待审、已发布）；顶部年级筛选；点击册行可进入题目列表（带 `term` 过滤）。
2. **批量设置册别**：题目列表支持勾选（≤200）→「设置上册 / 设置下册」按钮（自定义确认对话框，非原生 confirm）；按条件批量（当前筛选全部设为上/下册）。
3. **已下线学科**：`retired=1` 的题目默认不出现在列表；题目列表筛选项增加「已下线」；「学科与上架」不显示语数英分组（或显示为「已下线」不可点）。
4. **原生 confirm/prompt 清理**：关键操作（退款、注销执行、删除、批量）改用页面内模态对话框（确认 + 可选备注输入）；**退款备注必填**（≥2 字）。
5. **学习档案抽屉溢出**：1440 宽下 `users` 页学习档案抽屉不超出视口（`max-width: 100%`、`overflow-wrap: anywhere`）。
6. **系统设置**：站点公告说明改为「显示在学生端首页顶部，可关闭」（与首条修复一致）。

## 6. 兼容与硬约束

- `/api/health` 仍为 `{"status":"ok"}`；空库 `/api/meta` 仍为 `{"grades":[],"totalPublished":0}`；`/api/auth/wechat/config` 不变。
- 旧客户端不传 `term` 时行为不变；新增字段只做加法。
- 原有 99 项单测全部保留通过（测试夹具中的数学题 `retired=0`，不受迁移影响；如确有断言依赖首页旧 DOM/字段，只可改选择器或数据准备，不得改断言语义）。
- 真实库只读（测试用隔离临时库 + 8010，跑完释放 8010）；不新增第三方依赖；不造假按钮 / 假数据 / 假统计（题目为 0 的册如实显示「即将上线」）；不改项目名 / 品牌色 / 定位；不提交 `后端/data`、`.env`、`.venv`、`node_modules`、`.stage`、`后端/uploads`；不 force push。
- 迁移前备份真实库到 `后端/data/backups/`（如 `xiaoju-p4a-<ts>.db`）。
- 不删除用户学习数据：`attempts / mistakes / favorites / notes / practice_sessions` 中涉及语数英的记录保留（历史可查），只是不再出现在新的练习里。

## 7. 验证与验收清单

1. **备份与迁移**：迁移前备份真实库；`init_db()` 幂等（新列 + 索引 + 语数英 `retired=1`）；原有计数不变（questions 348、notes 78、attempts 89、favorites 10、mistakes 6、users 2、sessions 5、question_versions 348、ai_models 2、membership_plans 3）。
2. **单测**（新增 `tests/test_p4.py`，隔离临时库）：
   - 迁移幂等、`term`/`retired` 列存在、语数英 `retired=1`；
   - `expected_subjects(7/8/9)` 顺序与内容；
   - `/api/meta?term=up` 与不传的差异、空库响应不变；
   - `/api/questions?term=`、`/api/notes?term=` 过滤；已下线学科请求 422；
   - `/api/home` 新字段（notice / volumes 六册 / termSummary / gradeSubjects / stats / today）与 `termAuto`；
   - `PUT /api/prefs {term}` 持久化、非法值 422、默认册别规则（`default_term` 按月：1 月 up、2 月 down、7 月 down、8 月 up、9 月 up、12 月 up）；
   - 会话创建写入 `term` 快照、按册组题不串册、结果带 term；
   - `/api/overview?term=` 与 `/api/stats?term=` 按册过滤；
   - 管理端 `set-term` 批量、导入带 `term` 归一、`/api/admin/questions?term=`；
   - 公告：`PUT /api/admin/system/settings {site_notice}` 后 `/api/home.notice` 出现；
   - 原有 99 项全绿。
3. **前端**：`cd D:\初中\web; npm run build`（`vue-tsc` + `vite build`）通过，`web/dist` 更新。
4. **E2E**（隔离临时库 + 8010，更新 `ui.mjs`）：保留全部既有断言语义，适配首页新 DOM；新增 P4-A 断言（公告条显示与关闭、册别切换与持久化、六册矩阵面板、学科卡点进练习设置、0 题册「即将上线」、速记按册、错题本当前册/全部切换、成绩单页、合规文档返回「账号与数据」、我的页卡片间距、续练答题卡对错着色、后台学科与上架册别行 + 批量设置册别 + 已下线筛选、退款备注必填、自定义确认对话框）；日志写 `e2e-run.log`。
5. **截图**：新增 65 起（65-student-home-p4、66-student-home-down-p4、67-student-volume-sheet-p4、68-student-notes-p4、69-student-report-p4、70-student-setup-p4、71-admin-subjects-p4、72-student-profile-p4 等），逐张人工核对；原有受影响首页截图重拍。
6. **重启 8000 并只读验证**：`/api/health`、`/api/home`（未登录 401）、`/api/meta` 空结构、`/` 与 `/admin` 200；登录后 `/api/home` 含新字段。
7. **真实库核对**：迁移后原有计数不变；`SELECT subject, term, retired, COUNT(*) FROM questions GROUP BY 1,2,3` 存档；`student_prefs.term` 存在。
8. **文档**：`README.md`、`后端/README.md`、`docs/UI-优化方案.md`、`docs/开发进度.md` 更新 P4-A 内容。
9. **git**：`git add` 相关文件 → `git commit`（如 `feat(p4a): 册别维度/学科收窄/首页改版与若干缺陷修复`）→ `git push origin main`；确认干净且无未推送提交。
10. **汇报**：完成项、改动文件、数据库变更、单测与 E2E PASS 数、截图清单、8000 验证、真实库计数、commit hash、遗留问题。

## 8. 效果图索引

| 页面 | 效果图 |
|---|---|
| 首页改版 · 七年级上册 | `docs/mockups/student-home-p4.png` |
| 首页改版 · 切到下册（toast） | `docs/mockups/student-home-down-p4.png` |
| 六册书架矩阵面板 | `docs/mockups/student-volume-sheet-p4.png` |
| 参考设计稿（用户提供，5 屏） | 用户附件《上下册选择-设计稿.html》（含 00 总览板 / 01 首页上册 / 02 首页下册 / 03 六册矩阵 / 04 章节页 / 05 按册速记） |

> 设计稿中的「章节页（1.1 / 1.2 课）」与「速记三态（待学习 / 已掌握 / 未掌握）」需要章节数据与掌握度记录，**放到 P4-B**；本阶段学科卡上的「{topicCount} 章」先用现有知识点数占位。

## 9. 后续（P4-B，不在本轮）

- 章节化练习（章节 / 课的数据结构、按册章节页、整册抽题）。
- 速记三态掌握度 + 按册书脊式速记卡。
- 试卷中心（月考 / 期中 / 期末 / 模拟 / 真题）与学习报告。
- 微信小程序端同步册别与首页改版。
- 按册扩题工具与题库建设（小四门 24 册 + 理化 6 册，目标 ≥100 题/册）。
- 会员权益文案联动（全科题库口径）。
