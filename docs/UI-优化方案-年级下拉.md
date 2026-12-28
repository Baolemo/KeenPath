# 小橘练习 · 年级选择下拉框优化（补充方案）

> 日期：2026-12-28　来源：用户反馈「学生端这里的年级选择做成下拉框，管理后台的这个也太极简了」
> 效果图：`docs/mockups/grade-selector.html` / `grade-selector.png`（左：学生端首页收起 + 展开；右：管理后台概览展开 + 学科与上架收起）
> 效果图里的数字、用户名、学科/已练数据均为示意，实现时一律用真实数据。本方案为 `docs/UI-优化方案.md` 的补充，冲突处以本文为准。

## 一、学生端：年级下拉（HomeView + PracticeView 共用 `GradeSelect.vue`）

新增组件 `web/src/components/GradeSelect.vue`，替换两处原来的 `.seg` 年级分段按钮：
- 首页 `HomeView.vue`：「选择学科」标题行下方、主学科卡上方（替换 `<div class="seg" role="tablist" aria-label="年级">`）。
- 练习页 `PracticeView.vue`：标题下方、学科 chips 上方（替换 7/8/9 三段按钮）。

**props / emits**
```ts
props: {
  modelValue: number,                 // 当前年级 7|8|9
  grades: { grade: number; subjects: { subject: string; count: number }[] }[],  // 来自 meta.grades，已在父组件过滤掉没有已上架题目的年级
  attempted?: (grade: number) => number,  // 该年级已练题数（overview.subjects 匹配 grade 的 attempted 之和；overview 未加载时传 undefined）
}
emits: { 'update:modelValue': [grade: number] }
```
- **只列出有已上架题目的年级**（沿用父组件现在的过滤结果；以前练习页对无题年级显示禁用按钮，现改为不显示）。只剩 1 个年级时仍显示下拉，菜单里 1 项。
- 切换年级沿用父组件现有逻辑（练习页 `pickGrade` 会重置学科/知识点；首页只改 grade）。

**触发器（占满父容器宽度）**
- 高 52px、圆角 16px、白底 `#fff`、1px 边框 `#d3e1db`、阴影 `0 8px 18px -15px rgba(18,51,44,.5)`；左侧内边距 10px。
- 左：32×32 圆角 10px 的年级徽章，渐变 `linear-gradient(140deg,#10a080,#076b56)`，白色粗体数字 7/8/9（14px）。
- 中：年级名（15.5px / 800 / `--ink`）+ 小字（12px / `--muted`）`N 个学科 · M 题`（M = 该年级 subjects 的 count 之和）。
- 右：26×26 圆角 8px 底 `#f1f6f3` 的 chevron（stroke 2.4）；展开时整体边框变 `#7ec9b3` + `box-shadow: 0 0 0 3px rgba(10,143,116,.14)`，chevron 背景 `#e6f5ef`、颜色 `#00795f`、旋转 180°。
- 语义：`<button type="button" aria-haspopup="listbox" :aria-expanded="open" aria-label="选择年级">`。

**下拉面板（绝对定位，覆盖下方内容，不改布局）**
- `position:absolute; left:0; right:0; top:58px; z-index:20`；白底、1px `--line`、圆角 18px、padding 8px、阴影 `0 26px 50px -22px rgba(18,51,44,.42), 0 2px 6px rgba(18,51,44,.06)`。
- 头部一行（padding 4px 8px 7px，11.5px，`--muted`）：左「选择年级」，右「共 N 个年级」。
- 每个选项（按钮，高约 54px，圆角 13px，padding 9px 8px）：
  - 左 36×36 圆角 11px 徽章：未选中 `#e6f5ef` 底 `#00795f` 字；选中渐变绿底白字。
  - 中两行：`七年级`（14.5px/800）；副文案 12px：`N 个学科 · M 题 · 已练 X 题`（X>0 时 `已练 X 题` 用 `#c46f0a` 加粗；X=0 或 attempted 未提供时灰字 `未开始` 仅在 attempted 已提供时显示，否则只显示 `N 个学科 · M 题`）。
  - 右 22px 圆形：选中 = 绿底 `#0a8f74` 白色对勾；未选中留空占位。
  - 选中行底色 `#e9f6f1`；hover/键盘高亮行底色 `#f5f9f7`。
- **交互**：点击触发器开/关；点选项 → emit 新年级并关闭；点击组件外部、Esc 关闭；打开时 ↑/↓ 移动高亮项、Enter/Space 选中、Home/End 首尾；菜单 `role="listbox"`，选项 `role="option" :aria-selected`；点击菜单内部不触发「外部关闭」。
- 不引入第三方库；样式 scoped；沿用 styles 里的 CSS 变量与字体。

## 二、管理后台：年级筛选改为带统计的下拉框（概览 + 学科与上架）

替换两处分段 tabs（`admin/index.html` 仍是单文件零依赖，用原生 JS + 内联 SVG）：
- 概览「各年级学科上架进度」卡头右侧的 `#dashGradeTabs`（全部/七/八/九）。
- 「学科与上架」卡头左侧的 `#subjTabs`（全部/七/八/九）+ 右侧搜索框。

**触发器（紧凑型）**
- 高 38px、圆角 11px、白底、1px `#d3e1db`、padding 0 8px 0 7px、阴影 `0 6px 14px -12px rgba(18,51,44,.45)`。
- 左 24×24 圆角 7px 徽章：`all` 时 `#e6f5ef` 底绿字「全」；7/8/9 为渐变绿底白字数字。
- 中间粗体 13.5px：`全部年级` / `七年级` / `八年级` / `九年级`；灰字 12px：`N 个学科 · M 题`；右 22×22 圆角 7px 底 `#f1f6f3` chevron。
- 展开样式同学生端（边框 `#7ec9b3`、3px ring、chevron 旋转、底色 `#e6f5ef`）。

**下拉面板**
- 宽 312px，绝对定位在触发器下方 8px：概览卡头里 **右对齐**（trigger 在右侧），学科与上架里 **左对齐**。z-index 高于表格与面板阴影。
- 头部：「按年级筛选」 / 「学科 · 题数 · 已上架」（11.5px 灰字）。
- 4 个选项始终显示（全部年级 / 七年级 / 八年级 / 九年级）：左 30×30 圆角 9px 徽章、名称、副文案 `N 个学科 · M 题 · 已上架 K`（`已上架 K` 绿色 `#00795f` 加粗）；选中行 `#e9f6f1` + 渐变徽章 + 20px 绿圆白勾；hover `#f5f9f7`。
- **统计口径**（全部来自 `summary`）：
  - 全部年级：学科数 = `summary.groups.length`，题数 = `summary.totals.questions`（或各 group total 之和），已上架 = `summary.totals.published`。
  - 某年级：`summary.groups` 中该年级的学科数、total 之和、published 之和。
  - 触发器上的 `N 个学科 · M 题` 与菜单里对应项一致（全部年级用汇总数）。

**结构、id 与状态**
- 保留容器 id `#dashGradeTabs`（概览卡头里）与 `#subjTabs`（学科与上架卡头里）作为外层包裹，内部重写为 `.asel`（按钮 `.asel-btn` + 菜单 `.asel-menu`）；触发器 `.asel-btn`，选项 `.a-opt` 带 `data-grade="all|7|8|9"` 与 `role="option"`、`aria-selected`。
- 选中逻辑沿用 `state.dashGrade`：点选项后更新 `state.dashGrade` 并像原来点 tab 一样重绘（`renderDash()` / 学科页重绘），关闭菜单；`renderDash()` 现有里生成 tabs 的那段（约 1040 行）与学科页（约 1121 行）一起替换为「生成触发器 + 菜单」函数；事件处理沿用现有委托或按需补充（约 1542 行的 `data-grade` 点击、1614 行的容器 click 委托）。
- **注意裁剪**：概览的 `<section class="panel" style="overflow:hidden">` 会裁剪绝对定位菜单——改为由内部 `.tbl-wrap` / `.foot-link` 自己处理圆角裁剪（例如给 `.tbl-wrap` 加 `overflow-x:auto;border-radius:0 0 18px 18px` 之类），或者菜单打开时用 `position:fixed` 按触发器坐标定位；二选一，保证菜单完整可见即可。学科与上架的面板同理检查。
- 面板头部布局：概览卡头右侧放触发器（保持标题/说明在左）；学科与上架的 `.subj-head` 为「触发器 + 搜索框（右对齐，`flex:1;max-width:240px`）」，窄屏（<1080）允许换行。
- **交互**：点击触发器开/关；点选项选中并关闭；点击外部、Esc 关闭；↑/↓ 移动高亮、Enter 选中；`aria-haspopup="listbox"`、`aria-expanded`、菜单 `role="listbox"`。同一时刻只开一个菜单。
- 顺带把「题目审核」工具条里原生 `<select id="fGrade">`、批量 `<select id="bGrade">` 保留不动（原生下拉框已符合下拉框要求）。

## 三、测试与验收（补充）

1. **更新 `e2e/ui.mjs`**（scratch e2e）：原来依赖 `.home .seg button`、`.practice [aria-label="年级"] button`、`#subjTabs [data-grade]`、`#dashGradeTabs [data-grade]` 的断言全部改走下拉：点击 `.gsel-btn` / `.asel-btn` 打开 → 点对应 `role="option"`；并新增断言：
   - 首页下拉触发器显示当前年级 + `N 个学科 · M 题`；菜单只列有已上架题目的年级（隔离种子库下为七年级 1 项），含学科数/题数/已练；选中后菜单收起、下方学科卡为所选年级；
   - 练习页下拉切到八年级后学科 chips 与题池随之更新；Esc 与点击外部能关闭菜单；
   - 后台概览年级下拉：4 个选项带 `学科 · 题数 · 已上架` 统计，选「八年级」后进度表为该年级的学科行，选回「全部」恢复；菜单不被面板裁剪（菜单最后一项可见）；
   - 学科与上架下拉切「七」→ 7 行、回「全部」→ 22 行；
   - 全程无控制台报错。
2. **单测**：23 项保持通过（本次不改后端）。
3. **构建**：`web` 执行 `npm run build`（vue-tsc 通过）。
4. **截图**：新增 `docs/screenshots/31-student-grade-dropdown.png`（学生首页展开年级下拉）、`32-admin-grade-dropdown.png`（后台概览展开年级下拉）；重拍受影响旧图（24、25、26、28 中能看出年级控件的）。
5. **文档**：在 `docs/UI-优化方案.md` 对应小节（2.2 学生端年级分段、3.2/3.4 后台分段）加一句「已按下拉框补充方案改造，见 docs/UI-优化方案-年级下拉.md」；两份 README 更新新截图与年级下拉说明。
6. **收尾**：隔离库 + 8010 跑通 E2E 并释放 8010；重启 8000（先停当前进程再 `uvicorn app.main:app --host 127.0.0.1 --port 8000` 后台启动，日志 `data\server.log / server.err.log`）并只读验证 `/api/health` 200、`/api/overview` 401、`/` 与 `/admin` 200；核对真实库保持完全不变（questions 348、notes 78、attempts 84、favorites 10、mistakes 2、review_log 33、users 2【小橘679980、Admin】、sessions 2、wechat_states 0、wechat_tickets 0）——**禁止对真实库做任何写入**；在 `D:\初中` 提交（不提交 后端/data、.env、.venv、node_modules、.stage）并推送 `origin main`（https://github.com/Baolemo/KeenPath.git）；最终汇报改动文件、E2E/单测结果、截图、服务 PID、提交号。
