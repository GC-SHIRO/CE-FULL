# Design.md

CompoundEye 设计规范。本文从现有代码（`prototype/index.html`、`CompoundEye/src/theme/colors.ts` 及各组件样式）反向梳理，是当前界面真实使用的设计语言，新页面与组件应据此保持统一。

## 设计基调

克制、纸感、专业。整体是一套"会客厅级"的研究工具气质，不靠花哨装饰取胜：

- **中性黑白为主色**，强调色就是纯黑 / 纯白本身，不用渐变彩色、不用拟物玻璃滥用。
- **苔藓绿（moss）作为唯一品牌点缀色**，仅用于需要"文旅 / 自然"语义提示的轻量场景。
- **大圆角 + 玻璃拟态**用在外层容器（抽屉、顶栏、浮层），内容卡片用中等圆角、实色描边。
- **重要标题用 Cinzel 衬线体**，与正文无衬线形成"标牌 / 印章"般的仪式感对比。

## 字体系统

### Cinzel —— 重要标题专用（必须遵守）

重要标题、品牌名、项目印章一律使用 **Cinzel Black**（衬线、罗马大写气质）。这是本产品的视觉签名，不可用普通无衬线替代。

- 字体文件：`CompoundEye/assets/fonts/Cinzel-Black.ttf`
- RN 加载：`app/_layout.tsx` 通过 `useFonts({ CinzelBlack: require('../assets/fonts/Cinzel-Black.ttf') })`，组件内 `fontFamily: 'CinzelBlack'`
- Web 原型回退栈：`"Cinzel", Georgia, "Times New Roman", "Songti SC", serif`（变量 `--brand`）
- 统一搭配 `fontWeight: '900'`、`letterSpacing: 0`

实际使用的标题字号（来自代码，照此沿用）：

| 用途 | 字号 | 出处 |
| --- | --- | --- |
| 空状态大标题 | 28 | `WorkspaceScreen.emptyTitle` |
| Hero 主标题 | 30 | `WorkspaceScreen.heroTitle` |
| 项目印章字 | 26 | `WorkspaceScreen.stampText` / 原型 `.project-stamp b` |
| 侧栏品牌名 | 17 | `Sidebar.brand` / 原型 `.brand b` |
| 顶栏标题 | 15–16 | `topbarText` / 原型 `.topbar-title h1` |
| AI 名牌 | 12 | `WorkspaceScreen.aiName` |

### 系统无衬线 —— 正文与 UI

正文、按钮、表单、导航等所有非"重要标题"文本用系统字体栈（变量 `--sans`）：

```
-apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif
```

### 等宽 —— 代码

行内代码与代码块（`MarkdownMessage.tsx`）：

```
ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace
```
（RN 原生端回退 `Menlo`）

## 配色系统

唯一来源是 `CompoundEye/src/theme/colors.ts`，原型 `:root` 变量与之一一对应。**所有用色必须从 palette 读取，禁止在组件里写散落色值。**

### 中性骨架

| Token | Light | Dark | 用途 |
| --- | --- | --- | --- |
| `background` | `#ffffff` | `#0a0a0a` | 页面底 |
| `surface` | `#f4f4f5` | `#17171a` | 次级面、输入框底 |
| `surfaceElevated` | `#ffffff` | `#121214` | 卡片、面板 |
| `sidebar` | `#fafafa` | `#0f0f10` | 侧栏底 |
| `text` | `#0a0a0a` | `#fafafa` | 正文主色 |
| `muted` | `#6b7280` | `#9ca3af` | 次要文字、说明 |
| `subtle` | `#a1a1aa` | `#6b7280` | 时间戳等最弱文字 |
| `border` | `#e4e4e7` | `#27272a` | 常规描边 |
| `borderStrong` | `#d4d4d8` | `#3f3f46` | hover / 选中描边 |

### 强调色（即黑白本身）

| Token | Light | Dark | 用途 |
| --- | --- | --- | --- |
| `accent` | `#0a0a0a` | `#fafafa` | 主按钮底、激活态、AI 标记底 |
| `accentContrast` | `#ffffff` | `#0a0a0a` | 强调底上的文字 / 图标 |
| `accentSoft` | `#f4f4f5` | `#1d1d20` | 轻强调底 |

强调色不是某个彩色，而是与背景反相的黑白。主操作按钮 = 黑底白字（暗色模式反相），hover 时切到 `#1f1f23`。

### 品牌点缀：苔藓绿 moss

| Token | Light | Dark | 用途 |
| --- | --- | --- | --- |
| `moss` | `#748474` | `#9baa98` | 文旅 / 自然语义的点缀文字、图标 |
| `mossSoft` | `#e8ede6` | `#202720` | moss 轻底 |
| `mossBorder` | `rgba(116,132,116,.24)` | `rgba(155,170,152,.22)` | moss 描边 |
| `paperWash` | `#f7f7f2` | `#101210` | 纸感暖白底 |
| `contour` | `rgba(116,132,116,.12)` | `rgba(155,170,152,.11)` | 等高线 / 纹理 |

moss 是克制的点缀，不喧宾夺主，不用于主操作。

### 语义色

| Token | Light | Dark | 用途 |
| --- | --- | --- | --- |
| `danger` | `#dc2626` | `#f87171` | 删除、错误 |
| `dangerSoft` | `rgba(220,38,38,.10)` | `rgba(248,113,113,.13)` | 危险底 |
| `success` | `#16a34a` | `#4ade80` | 成功、完成 |

### 玻璃与浮层

外层容器（抽屉、顶栏、历史浮层）用玻璃拟态：

| Token | Light | Dark |
| --- | --- | --- |
| `glass` | `rgba(255,255,255,.72)` | `rgba(18,18,20,.72)` |
| `glassStrong` | `rgba(255,255,255,.88)` | `rgba(21,21,24,.90)` |
| `glassBorder` | `rgba(15,23,42,.08)` | `rgba(255,255,255,.08)` |
| `navHover` | `rgba(15,23,42,.06)` | `rgba(255,255,255,.07)` |
| `navActive` | `rgba(15,23,42,.09)` | `rgba(255,255,255,.11)` |
| `overlay` | `rgba(10,10,10,.45)` | `rgba(0,0,0,.6)` |
| `shadow` | `rgba(0,0,0,.10)` | `rgba(0,0,0,.5)` |

玻璃面统一 `backdrop-filter: blur(18px)`。

## 间距、圆角、阴影

### 圆角阶梯（语义化使用）

| 半径 | 用途 |
| --- | --- |
| `6` | 行内代码 |
| `10` | 输入框、代码块、小图标底（nav-ico / head-ico） |
| `12` | 指标块 metric |
| `14` | 内容卡片 card / panel / result-card / quick |
| `16` | 导航项 nav-item |
| `18` | 项目切换卡、用户卡、消息气泡、行内列表 |
| `22` | 输入区 composer |
| `24` | 外层抽屉 drawer、历史浮层 |
| `999`（pill） | 按钮、徽章、chip、头像、顶栏 |

口诀：**越外层越圆，可点击的胶囊用全圆，内容卡片用 14。**

### 间距节奏

基础节奏围绕 **8**，常用步进 `4 / 6 / 8 / 10 / 12 / 14 / 16 / 18 / 22`。

- 卡片内边距：`16`（card）、`14`（result-card / quick）
- 面板头：`14 16`，面板体：`16`
- 网格间距：`gap: 14`（卡片网格）、`10`（指标 / chips / 列表）
- 内容区外边距：`18 22 92`（底部留出输入区空间）
- 主内容最大宽度：`1180px`，水平居中

### 阴影

阴影克制、偏柔，仅用于浮起容器：

- 抽屉：`0 18px 28px var(--shadow)`
- 顶栏：`0 12px 24px rgba(0,0,0,.08)`
- 输入区 composer：`0 8px 14px rgba(0,0,0,.07)`
- 历史浮层：`0 18px 36px rgba(0,0,0,.14)`

内容卡片**不用阴影**，靠描边区分层级。

## 组件规范

### 按钮（4 类）

全部为胶囊形（`border-radius: 999px`），`min-height: 36px`，`font-weight: 700`，`font-size: 13px`：

- **main-action**：黑底白字（`accent` / `accentContrast`），hover → `#1f1f23`。主操作唯一。
- **ghost-action**：`surfaceElevated` 底 + `border` 描边，次要操作。
- **text-action**：透明底、`muted` 文字，弱操作。
- **icon-btn**：36×36 方圆图标按钮，`muted` 色。

hover 统一规则：背景切 `navHover`、文字转 `text`、描边转 `border`。

### 图标

线性图标，`stroke-width: 1.9`，`stroke-linecap/linejoin: round`，`fill: none`，描边用 `currentColor`，标准尺寸 18×18。导航 / 头部图标置于 30×30 或 34×34 的圆角底（`surface`，激活态转 `accent`）。

### 卡片与面板

- **card**：`surfaceElevated` + `border` + 圆角 14 + 内边距 16，标题 15/800，副标题 12/`muted`。
- **panel**：带分隔的头部（`panel-head`，下边框）+ `panel-body`，头部可带 34×34 圆角图标。
- **metric**：`surface` 底，数字 22、说明 11/`muted`，三列网格。

### 徽章 badge / chip

- **badge**：胶囊、`min-height: 22px`、11/800；变体 `dark`（黑底）、`ok`（success 描边）、`fail`（danger 软底）。
- **chip**：胶囊、12/700，选中态 `on` 转黑底白字。用于多选过滤。

### 表单

- label：12/800、`muted`。
- input / textarea / select：`surface` 底 + `border` 描边 + 圆角 10，`min-height: 40px`，focus 时描边转 `borderStrong`、底转 `surfaceElevated`（**不使用彩色 focus ring**）。
- textarea 最小高 94，行高 1.55，仅纵向可拉伸。

### 聊天

- 用户气泡：`surface` 底、圆角 18、`max-width: 76%`、右对齐。
- AI 消息：**无气泡**（透明底、无内边距）、`max-width: 88%`，左侧配 30×30 黑底 `ai-mark` 图标（图标 invert 为白）。
- composer：圆角 22、`surfaceElevated`、顶部带工具条（`composer-tools`，上边框，`min-height: 44px`）。
- 消息流间距 `gap: 18`，正文 14/行高 1.55。

### 其他模式组件

- **tabs**：`surface` 底容器（圆角 14、内边距 4）内放 tab（圆角 10、12/800/`muted`），选中态 `on` 转 `surfaceElevated` + 极轻阴影 `0 1px 2px rgba(0,0,0,.06)`。
- **calendar**：7 列网格、`gap: 6`，日格 `min-height: 58`、圆角 10；`has`（有内容）转 `surfaceElevated`，`on`（选中）转黑底白字。
- **timeline / step**：步骤行 12/`muted` + 8×8 圆点；进行中 `on` 圆点转 `accent` 并 `pulse` 呼吸动画。
- **report-body**：长报告正文 14/行高 1.72、`white-space: pre-wrap`；来源列表 `source-list` 用 `surface` 底、圆角 12、12/`muted`。
- **section-label / eyebrow**：小标签 11/800、`muted`、`letter-spacing: .06em`、`text-transform: uppercase`（英文场景）。

## 布局与响应式

### 宽屏（Web）

- 左侧固定侧栏 316px（玻璃抽屉，可收起 `collapsed` → 宽 0）。
- 主区顶部胶囊顶栏 + 可滚动内容区，内容最大宽 1180px 居中。
- 网格：`two`（1.12 : 0.88）、`three`、`four`、`result-grid`（3 列）。
- 聊天为全屏模式（`chat-mode`），左右侧栏可独立收起，符合 PRD「对话全屏 + 左右可收起」。

### 移动端

- **不使用底部导航栏作为主导航**（PRD 原则）；原型中的 `bottom-nav` 为玻璃胶囊浮条，仅作过渡/特定场景，主导航走顶部左侧菜单 → 侧边抽屉。
- 多列网格在窄屏降级为单列；输入框始终易触达。
- 结构化卡片在移动端以「摘要 + 一个主操作」为主，复杂配置渐进展开。

## 动效与交互

- 过渡克制：侧栏收起 `width .2s ease`，hover 态即时切换背景/描边。
- 唯一「持续动画」是进行中步骤的 `pulse` 呼吸（`scale .85→1.2`、`opacity .45→1`，1s alternate），用于表达 AI 正在工作。
- 打字机/流式：AI 回复走 SSE 逐字流式，不要一次性弹出。
- 不滥用滚动触发动画、不做无意义的入场动画。

## 可访问性

- 触摸目标 ≥ 36px（按钮 `min-height: 36px`，输入 40px）。
- 文字层级靠 `text` / `muted` / `subtle` 三档对比拉开，时间戳等最弱信息才用 `subtle`。
- focus 通过描边 + 底色变化表达，**不要移除 focus 可见性**。
- 深色模式是一等公民，所有色值都有 light/dark 双值，新增 token 必须两套都给。
- 完整 WCAG 合规需借助辅助技术实测与专家评审，本规范只覆盖设计层约定。

## 反「AI 套路化」红线

本产品刻意避开通用 AI 生成感，以下做法**禁止**：

- ❌ 紫蓝渐变、彩虹渐变做主色或大面积背景。
- ❌ 到处堆玻璃卡片；玻璃只用于外层容器（抽屉 / 顶栏 / 浮层）。
- ❌ 给内容卡片、表格、小元素套大圆角 + 投影。内容卡片用圆角 14 + 描边、无阴影。
- ❌ 彩色 focus ring、彩色按钮渐变。强调=黑白反相。
- ❌ 无个性的纯无衬线标题。重要标题必须上 Cinzel。
- ❌ 居中 hero 文案盖在 stock 渐变图上。

## 落地清单（新页面自检）

1. 重要标题用了 `CinzelBlack` 吗？
2. 所有颜色都来自 `palette`，没有写死 hex 吗？
3. 圆角按「外层圆 / 卡片 14 / 可点胶囊」的阶梯了吗？
4. 主操作只有一个黑底按钮吗？
5. light / dark 两套都验证过吗？
6. 移动端走侧边抽屉、卡片是「摘要 + 单主操作」吗？
7. 报告 / 卡片保留了来源链接吗（PRD 硬性要求）？

