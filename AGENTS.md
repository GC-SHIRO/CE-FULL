# AGENTS.md

本文件面向在本仓库工作的 AI 编码代理，说明项目结构、技术栈、运行方式与必须遵守的约定。产品需求详见 `docs/prd.md`。

## 项目概览

CompoundEye 是面向文旅创业者与项目运营团队的**对话式情报助手**。核心价值是"持续替用户盯住值得关注的外部信息"，围绕具体文旅项目收集、整理、推送政策 / 平台内容 / 类似案例，并通过 AI 对话发起搜索、配置定时监测、接收简报。

产品形态：移动端优先（iOS / Android），Web 端承担更舒展的浏览与导出。当前处于 MVP 收敛阶段。

关键产品原则（来自 `docs/prd.md`，影响实现取舍）：

- **对话是核心交互**：高频流程从 AI 助手进入，页面只承担配置和结果展示。
- **项目是第一上下文**：每条对话、监测规则、推送、案例、报告都归属一个项目。
- **结构化能力隐藏在对话之后**：用户用自然语言表达，AI 识别意图并追问补齐参数。
- **来源可追溯**：每份报告 / 案例卡片必须保留来源链接，AI 总结不能取代原始来源。

## 仓库结构

```text
CE/
  server/          后端：FastAPI + LangGraph + DeepSeek（Python）
  CompoundEye/     前端：Expo + React Native + TypeScript（独立 git 仓库）
  prototype/       交互原型（单文件 index.html，用于设计验证）
  docs/prd.md      产品需求文档（v0.3，MVP 收敛版）
```

注意：`CompoundEye/` 内含自己的 `.git`，是一个独立仓库；仓库根目录 `CE/` 本身不是 git 仓库。修改前端时在 `CompoundEye/` 内做版本管理。

## 后端（server/）

FastAPI + LangGraph，后端持有 DeepSeek API Key，通过 SSE 把 token 流式推给前端，并持久化用户 / 项目 / 会话 / 消息 / 附件到 SQLite（开发）/ Postgres（生产）。

技术栈：Python 3.11+、FastAPI、SQLAlchemy 2.0、LangGraph + langchain-openai（DeepSeek 走 OpenAI 兼容接口）、Pydantic v2 / pydantic-settings、argon2-cffi（密码）、python-jose（JWT）、httpx、BeautifulSoup4、pypdf / python-docx / openpyxl（文档解析）。

源码布局（`server/src/compoundeye_server/`）：

```text
main.py            组装 FastAPI app、CORS、异常处理、startup 钩子
config.py          Settings（从 .env 读取），get_settings() 带 lru_cache
db.py              SQLAlchemy Base / engine / SessionLocal
models.py          ORM 模型（主键统一 UUID4 hex 字符串）
schemas.py         Pydantic schema + ORM→schema 转换函数
deps.py            依赖注入：get_db / get_current_user
security.py        密码哈希、JWT 签发与校验
errors.py          统一错误消息与 not_found() 等工厂
sse.py             SSE 事件格式化与响应头
seed.py            首次启动播种 root/123 管理员
providers/deepseek.py  ChatOpenAI 工厂，密钥在服务端
agent/graph.py     Agent 流式入口：DeepSeek tool calling + 工具轨迹
agent/documents.py 附件分块检索
routes/            auth / users / projects / conversations / attachments / chat
```

后端关键约定（修改时务必遵守）：

- **主键**统一用 `uuid.uuid4().hex` 字符串，保证 SQLite 与 Postgres 结构一致。
- **错误响应体**统一为 `{"error": "中文消息"}`；用 `errors.py` 的工厂抛 `HTTPException`，由 `main.py` 的处理器归一化。前端当前不展示字段级校验错误。
- **流式接口的 session 边界**：请求作用域 session 用于流前校验与初始化；SSE 生成器内必须用独立的 `SessionLocal()` 保存最终状态，因为请求 session 可能已关闭。客户端断开（`request.is_disconnected()` 或 `CancelledError`）时要保存已生成的部分内容。
- **Schema 迁移**：开发环境靠 `Base.metadata.create_all()` + `main.py:_ensure_dev_schema()` 的轻量补列；生产环境应改用 Alembic（尚未引入）。
- **密钥只在服务端**：DeepSeek / 搜索类 API Key 通过 `config.Settings` 从 `.env` 读取，绝不下发到前端。
- **新增模块文件**沿用现有顶部 docstring 风格：说明"对外边界"与"修改约定"。

## 前端（CompoundEye/）

Expo + React Native，跨端运行于 iOS / Android / Web。通过 SSE 消费后端流式聊天，本地用 AsyncStorage 缓存。

技术栈：Expo（~54）、React Native（0.81）、React 19、TypeScript、Expo Router（文件路由）、Zustand（状态）、AsyncStorage（本地存储）、react-native-markdown-display（Markdown 渲染）、expo-clipboard、Playwright（Web 端检查脚本）。

源码布局（`CompoundEye/`）：

```text
app/                         Expo Router 文件路由
  _layout.tsx                根布局
  index.tsx                  入口
  chat/[id].tsx              单会话聊天
  settings.tsx               设置
  projects/[projectId]/      项目级页面（与 PRD 信息架构对应）
    index.tsx                项目空间
    chat.tsx                 项目助手
    tasks.tsx                推送看板
    cases.tsx                案例库
    search.tsx               搜索库
    profile.tsx              项目档案
    reports.tsx              报告（PRD 计划合并入业务库，注意收敛方向）
src/
  ai/provider.ts             AI Provider 统一切换点（当前指向 backendProvider）
  ai/backendProvider.ts      走后端 SSE 的 Provider 实现
  api/                       client（base URL / 鉴权 / 错误）、auth、conversations、projects、chatStream、attachments
  components/                Sidebar、ChatMessage、MarkdownMessage、LoginModal、ProfileModal、LogoMark
  features/workspace/        工作台屏幕
  storage/                   chatStorage、sessionStorage、workspaceStorage（AsyncStorage）
  store/                     authStore、chatStore、themeStore、workspaceStore（Zustand）
  theme/colors.ts            明暗主题色
  types/                     chat、auth、workspace、env.d.ts
```

前端关键约定（修改时务必遵守）：

- **AI 来源单一切换点**：UI 和 store 只依赖 `src/ai/provider.ts` 导出的 `aiProvider`，不直接绑定 DeepSeek 或后端细节。后续替换模型 / Agent 只改这里。
- **请求统一走 `api/client.ts`**：组件不直接写 `fetch`，通过 `apiJson` / `apiFetch`。错误体约定为 `{"error": ...}`，由 client 解析成 `ApiError`。鉴权头通过 `setTokenGetter` 注入。
- **后端地址**用环境变量 `EXPO_PUBLIC_API_BASE_URL`（默认 `http://localhost:8000`）。所有暴露给客户端的环境变量必须 `EXPO_PUBLIC_` 前缀。
- **模块顶部 docstring** 同样写"对外边界 / 修改约定"，与现有文件保持一致。
- **本地优先存储**：会话先存 AsyncStorage，后续接入云同步时尽量保留 store 的 UI 调用方式，只换 storage / 同步层。

## 运行与验证

环境：Windows，shell 为 bash（用 Unix 语法：`/dev/null`、正斜杠路径）。

### 后端

```bash
cd server
python -m venv .venv && .venv\Scripts\activate     # 首次
pip install -r requirements.txt
copy .env.example .env                              # 填入 DEEPSEEK_API_KEY
uvicorn compoundeye_server.main:app --reload --port 8000 --app-dir src
```

健康检查：`GET http://localhost:8000/health` 应返回 `{"status":"ok"}`。开发库 `server/dev.db` 首次启动自动建表并播种 `root` / `123` 管理员。

### 前端

```bash
cd CompoundEye
npm install
cp .env.example .env          # 设置 EXPO_PUBLIC_API_BASE_URL
npm run web                   # Web；或 npm run android / npm run ios
```

### 改完代码后的验证

- 前端类型检查：`cd CompoundEye && npx tsc --noEmit`
- 前端 Web 构建：`npx expo export --platform web`
- Web 冒烟检查（需先 `npm run web` 起在 8081）：`node scripts/check-web.js`、`scripts/check-conversational-shell.js`、`scripts/check-dashboard-responsive.js`（基于 Playwright）

UI / 前端改动：仅类型检查和构建通过不等于功能正确，应在浏览器里实际操作走查关键流程；无法亲自验证时要明确说明。

## 工作约定

- **语言**：与用户用中文交流；代码注释、文档、提交信息、PRD 均用中文，与现有风格一致。
- **PRD 是产品事实来源**：实现取舍以 `docs/prd.md` 为准。注意当前处于收敛阶段——文案生成入口已计划删除，报告记录、项目工作台、项目档案将合并进项目空间，前端 `reports.tsx` 等遗留页面属于收敛对象。
- **不擅自扩张范围**：只解决当前任务，不顺手重构、不加超出需求的抽象或防御代码。
- **密钥安全**：DeepSeek 与搜索类 API Key 只放服务端 `.env`，不提交、不下发前端。`.env` 文件不要提交或读出明文值。
- **数据模型 / 接口 / 路由的目标形态**见 `docs/prd.md` 第 11–13 章；当前实现尚未覆盖全部（如推送看板、案例库、搜索库的后端仍待建），新增时对齐 PRD 的字段与路径命名。
- **大型可拆分任务**优先并行派发子代理，而不是在主线程串行处理。

