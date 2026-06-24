# 案例库数据接入执行方案

版本：v1.0
日期：2026-06-03
适用范围：CompoundEye 案例库 / 搜索库的数据来源与深度研究能力
读者：项目开发者（入门级），用于决定接下来写什么代码

---

## 0. 一句话结论

不自建小红书/抖音/公众号/大众点评爬虫。先用 **Tavily + 自建 LangGraph 多轮研究循环**，把"AI 自主、多轮、深度地从公开权威来源找文旅案例与情报"这条又合规又低成本的路做扎实；平台互动数据（点赞/阅读数）设计成**可插拔的数据源接口**，等验证了需求、决定付费时再接第三方数据商（新榜/飞瓜/千瓜），不用重构。

---

## 1. 为什么是这个方向（调研结论）

针对"让 AI 自行寻找这几个平台的真实数据"，调研了五个平台的官方接口、第三方数据商、自建爬虫三条路，结论如下。

| 数据源 | 官方能否给"他人内容数据" | 自建爬虫难度/合规 | 对本项目的结论 |
| --- | --- | --- | --- |
| 小红书 | 否，开放平台只有电商/商品 | 高（x-s 签名加密、滑块、IP 风控）| 主路径不碰，后期买千瓜/新红 |
| 抖音 | 否，巨量引擎只面向广告投放，要企业资质 | 高（a_bogus 签名）| 同上，后期买飞瓜/蝉妈妈 |
| 公众号 | 否，官方 API 只能管自己的号 | 阅读数是受保护数据，靠 Cookie+key 抓，封号风险高 | 正文可走 RSS，阅读数只能买新榜 API |
| 大众点评 | 否，完全没有数据接口 | 最高（SVG 自定义字体加密，映射表每天更新）| 不碰，人工抽样 |
| 美团 | 否，美团联盟只给推广分佣 | 高 | 不碰 |
| **Tavily（公开网络）** | 是，政府/媒体/行业等公开来源 | 低、合规 | **现阶段主路径** |

三个关键事实：

1. **五个平台的官方都不给小团队开放"内容数据"接口。** 要么只面向广告/电商（要企业资质），要么只能管自己的账号。
2. **自建爬虫对本项目是"三杀"**：技术上要长期对抗签名加密和风控、法律上踩平台 ToS（MediaCrawler 等开源项目都自带"仅供学习，禁止商用"声明，国内有判例）、维护上会拖垮一个入门团队。
3. **这与 PRD 的边界完全一致**：`docs/prd.md` 第 4.3 节明确"MVP 不包含完整爬虫平台和大规模数据采集系统"，第 9.3 节"可以先用合规的公开搜索、人工补充和有限平台能力"。

> 名词解释：**ToS** = Terms of Service，平台的服务条款。违反 ToS 不一定犯法，但平台有权封号、且在商用场景下有法律风险。

---

## 2. 当前代码现状（接入点摸底）

读过 `server/src/compoundeye_server/` 后确认：

- **Tavily 已经接进来了**，在 `agent/graph.py` 的 `_tavily_search`，是 DeepSeek tool calling 的工具之一。但它现在是**单次搜索**：模型自己决定调几次，受 `agent_max_tool_rounds=8` 和 `agent_max_external_calls=5` 限制（见 `config.py`）。这不是"深度多轮研究循环"。
- **数据模型里还没有案例库的表**。`models.py` 现有 User / Project / Conversation / Message / Attachment / AuditEvent，PRD 第 11 节设计的 CaseRecord / CaseSearchRun 等都还没建。
- **配置已留位**：`config.py` 有 `tavily_api_key`，`.env.example` 有 `TAVILY_API_KEY=`（当前为空）。
- **迁移用 Alembic**（见记忆 [[backend-migrations-alembic]]），新表要走迁移，不能靠 `create_all()`。

所以这次要做的事，本质是：**新增一个"案例寻找"能力——它在幕后跑深度搜索，但最终产物不是一份报告，而是 3-5 张"相似商户/案例卡片"。** 深度搜索退居引擎角色，前台用户看到的是几张可比较、可收藏、带来源链接的卡片。

> 这是 2026-06-03 的关键需求收敛：成品 = 3-5 张相似商户卡片，不是深度研究报告。报告正文可以作为附属产物保留（供导出），但 UI 主体是卡片。

---

## 3. 整体架构

分三层，每层职责单一，方便你一层层理解和测试。

```
┌─────────────────────────────────────────────────────┐
│  路由层  routes/case_searches.py（新增）              │
│  POST /api/projects/:id/case-searches  发起一次案例寻找 │
│  GET  /api/case-searches/:id           查看某次结果    │
│  GET  /api/projects/:id/cases          列出案例卡片    │
│  以 SSE 流式推送寻找进度（复用现有 sse.py）            │
└───────────────────────┬─────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────┐
│  造卡引擎层  agent/research.py（新增）                 │
│  幕后跑深度搜索，但产物是 3-5 张商户卡片：              │
│  规划候选 → 检索 → 抽正文 → 反思补搜 → 挑出3-5个并构建卡片 │
└───────────────────────┬─────────────────────────────┘
                        │ 通过抽象接口调用，不直接绑定 Tavily
┌───────────────────────▼─────────────────────────────┐
│  数据源层  agent/sources/（新增目录）                  │
│  SearchSource 抽象接口                                │
│  ├─ TavilySource     （第一阶段实现，公开网络）         │
│  ├─ NewrankSource    （预留，公众号/小红书互动数据）    │
│  └─ FeiguaSource     （预留，抖音互动数据）            │
└─────────────────────────────────────────────────────┘
```

设计要点：

- **造卡引擎层不知道数据从哪来。** 它只调 `SearchSource` 接口。今天背后是 Tavily，明天加新榜，引擎层一行不用改。这就是你之前选的"可插拔"。
- **深度搜索是手段，不是产物。** 引擎在幕后多轮搜索、抽正文、对比，但最终只吐出 3-5 张结构化的商户卡片（外加一段可选的总览文字）。
- **复用现有的 SSE 流式机制**（`sse.py`），寻找进度像现在的 chat 一样实时推给前端。
- **不动现有 `graph.py` 的 chat 流程。** 案例寻找是独立能力，避免把现在能跑的对话搞坏。

### 3.1 对话流交互（2026-06-03 澄清）

整条链路挂在对话上，不是一个独立的搜索页：

```
用户进入"案例寻找"模式（案例库的入口 或 对话里的案例寻找按钮）
        │ 输入寻找目标
        ▼
前端在对话流里发出一条"特殊消息"（卡片类型 = 案例寻找进行中）
        │ 订阅 SSE，动态展示寻找进度（正在规划/正在检索/正在比对…）
        ▼
造卡引擎产出 3-5 张商户卡片
        │
        ├─ 案例库：本次结果作为「一行/一组」按时间线向下追加
        │   （同一次寻找的 3-5 张归为一组；不同次之间不去重，各占一行）
        │
        └─ 对话流：那条特殊消息更新为"已完成"，AI 给出这几张卡片的入口
            （点入口 → 跳到案例库对应那一组 / 或就地展开卡片）
```

关键约定：

- **不去重。** 同一商户在不同次寻找里重复出现，也各自独立保存。时间线如实记录"我在某个时刻搜到了什么"，这是用户的研究轨迹，不做合并。
- **以"一次寻找"为分组单位。** 案例库按 `CaseSearchRun` 分组，每组展示它产出的 3-5 张 `CaseRecord`，组与组按时间倒序排列。
- **对话里的入口是轻量的。** AI 消息不堆叠完整卡片正文，只给摘要 + "查看 N 张案例"的入口，符合 PRD 14.5「克制的结构化卡片」。

---

## 4. 数据源抽象接口（可插拔的核心）

这是整个方案最重要的一块——它让"今天用 Tavily、明天接新榜"变成换实现而不是改架构。

放在 `agent/sources/base.py`，用 Python 的 `Protocol`（鸭子类型接口，不强制继承）：

```python
from typing import Protocol
from dataclasses import dataclass

@dataclass
class SourceResult:
    title: str
    url: str | None
    content: str          # 正文摘要或片段
    published_at: str | None = None
    platform: str = "web" # web | xiaohongshu | douyin | wechat ...
    metrics: dict | None = None  # 互动数据：{likes, reads, comments...}，Tavily 阶段为 None

class SearchSource(Protocol):
    name: str
    async def search(self, query: str, *, max_results: int = 5,
                     include_domains: list[str] | None = None,
                     time_range: str | None = None) -> list[SourceResult]: ...
    async def fetch(self, url: str) -> SourceResult | None: ...
```

要点解释（给入门视角）：

- **`SourceResult.metrics` 是关键字段。** Tavily 阶段它一律是 `None`（公开网络拿不到点赞/阅读数），但接口里先留好。将来接新榜/飞瓜，互动数据就填进这里，上层代码和数据库结构都不用动。
- **`Protocol` 不是 `class A(Base)` 那种继承**，它只规定"长这样的对象都算 SearchSource"。好处：Tavily/新榜各写各的，互不依赖。
- 第一阶段只实现一个 `TavilySource`（把现有 `graph.py` 里的 `_tavily_search` 逻辑搬过来、补上 `include_domains`/`time_range` 参数）。

> 名词解释：**Protocol** = Python 的"结构化接口"。只要一个类有 `name`、`search`、`fetch` 这几个方法，它就能当 `SearchSource` 用，不需要显式声明"我实现了这个接口"。

---

## 5. 造卡引擎：自建 LangGraph 循环（你选的路线）

放在 `agent/research.py`。它在幕后跑深度搜索（参考 GPT-Researcher、LangChain Open Deep Research，都是 Tavily + LangGraph），**但产物是 3-5 张商户卡片，不是报告**。

流程是一个有"反思—补搜"回路、最后收敛到挑卡+造卡的状态图：

```
   ┌──────────┐
   │  plan    │  根据寻找目标+项目档案，规划要找哪类相似商户、用哪些检索词
   └────┬─────┘
        ▼
   ┌──────────┐
   │ research │  调 SearchSource.search + fetch，收集候选商户线索
   └────┬─────┘
        ▼
   ┌──────────┐      候选不足/信息不够
   │ reflect  │─────────────────┐  够不够 3-5 个可用候选？每个信息全不全？
   └────┬─────┘                 │
        │ 候选足够               ▼
        ▼                  （回到 research 补搜，最多 N 轮）
   ┌──────────┐
   │ build    │  从候选里挑出最相似的 3-5 个，为每个构建一张结构化卡片
   └──────────┘   （标题/平台/链接/地区/摘要/评分/相似点/可借鉴点/风险点）
```

引擎状态（`ResearchState`）大致字段：

```python
class ResearchState(TypedDict):
    goal: str                    # 用户的寻找目标
    project_context: str         # 项目档案，带入相似度判断
    plan: list[str]              # plan 阶段产出的检索策略/子查询
    candidates: list[dict]       # research 收集的候选商户线索（可能 >5 个）
    iteration: int               # 当前轮次
    cards: list[dict]            # build 阶段产出的 3-5 张卡片（最终产物）
    overview: str                # 可选：一句话总览，给对话里的入口消息用
```

`cards` 里每张卡片的结构，直接对应数据库的 `CaseRecord`（见第 6 节），由 LLM 在 build 阶段按固定 JSON schema 生成，关键是 **`url` 必须是 research 阶段真实抓到的来源链接**，不允许 LLM 编造。

防止失控的三个闸门（在 `config.py` 新增）：

- `case_search_max_iterations`（建议 2-3）：reflect→research 的回路最多转几圈。
- `case_search_max_sources`（建议 15-20）：总共最多抓多少来源，控制 Tavily credit 消耗。
- `case_search_card_count`（默认 5，下限 3）：最终产出几张卡片。

进度通过现有 `sse.py` 实时推给前端：`plan`/`research`/`reflect`/`build` 各阶段发 `step` 事件，找到候选发 `source` 事件，最终一次性发 `cards` 事件——前端那条"案例寻找进行中"的特殊消息据此从"进行中"切到"已完成 + N 张卡片入口"。

---

## 6. 数据表设计

落地 PRD 第 11.6 / 11.7 节，新增两张表，走 Alembic 迁移。

**CaseSearchRun（一次案例寻找的运行记录 = 时间线上的一组）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | str(64) PK | UUID4 hex，与现有表一致 |
| project_id | FK projects | 归属项目 |
| conversation_id | FK conversations nullable | 这次寻找挂在哪条对话上（对话里那条特殊消息据此关联）|
| message_id | str(64) nullable | 对话流里那条"案例寻找"特殊消息的 id，供前端回跳 |
| query_json | JSON | 寻找配置：目标、平台、地区、关键词、排除词、时间范围、指标模板 |
| status | str(16) | running / completed / failed |
| overview | Text | 可选总览（给对话入口消息用），**不是报告正文** |
| created_at / completed_at | DateTime(tz) | 时区感知，与现有约定一致 |

每个 `CaseSearchRun` 就是案例库时间线上的**一行/一组**，下面挂它产出的 3-5 张 `CaseRecord`。不同 run 之间不去重、不合并。

**CaseRecord（单张商户卡片）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | str(64) PK | UUID4 hex |
| project_id | FK projects | 归属项目 |
| case_search_run_id | FK case_search_runs | 来自哪次寻找（决定它在时间线哪一组）|
| folder_id | str(64) nullable | 收藏文件夹，先留空 |
| title / type / platform | str | 商户名/案例标题、类型、来源平台 |
| url | Text | **来源链接（PRD 14.4 硬性要求，必填，须是真实抓到的链接）** |
| region / summary | str / Text | 地区、摘要 |
| scores_json | JSON | 指标评分（相似度/热度/口碑/传播/可复制性/适配度）|
| similarities_json / references_json / risks_json | JSON | 相似点、可借鉴点、风险点 |
| metrics_json | JSON nullable | 互动数据。**Tavily 阶段为空，接第三方数据商后填充** |
| created_at | DateTime(tz) | |

两个字段要特别注意：

- `metrics_json` 是为将来接平台互动数据预留的"空位"，现在建表就加上，避免以后改表结构。
- `conversation_id` / `message_id` 是这次需求新增的——因为产物要回到对话流，必须能把"一组卡片"和"对话里那条特殊消息"双向关联起来。

---

## 7. 分阶段执行计划

每个阶段都能独立跑通、独立验证，不会出现"写了一半不能用"的状态。

### 阶段 A：数据源抽象 + Tavily 实现（地基）

- 新增 `agent/sources/base.py`（`SearchSource` Protocol + `SourceResult`）。
- 新增 `agent/sources/tavily.py`（`TavilySource`），把 `graph.py` 里 `_tavily_search` 的逻辑搬过来，补 `include_domains` / `time_range` 参数。
- 单元测试：mock Tavily 的 HTTP 响应，验证 `search` 返回规范化的 `SourceResult`。
- **验证标准**：跑通一次 `TavilySource.search("湖州 乡村旅游 案例")`，拿到结构化结果。

### 阶段 B：造卡引擎（核心）

- 新增 `agent/research.py`（`ResearchState` + LangGraph 状态图：plan/research/reflect/build）。
- 在 `config.py` 加 `case_search_max_iterations`、`case_search_max_sources`、`case_search_card_count`。
- build 阶段让 LLM 按固定 JSON schema 输出 3-5 张卡片，`url` 必须来自真实抓到的来源。
- 进度走 SSE，复用现有事件协议（`step` / `source`），结束发 `cards` 事件。
- **验证标准**：给一个目标（如"湖州周边亲子农场"），能看到多轮搜索进度，最后拿到 3-5 张结构化商户卡片，每张都有真实可点的来源链接。

### 阶段 C：数据表 + 路由 + 对话流接入（沉淀）

- `models.py` 加 CaseSearchRun（含 `conversation_id`/`message_id`/`overview`）/ CaseRecord，写 Alembic 迁移。
- 新增 `routes/case_searches.py`：`POST /api/projects/:id/case-searches`（发起，SSE 流式）、`GET /api/case-searches/:id`（查某次的卡片组）、`GET /api/projects/:id/cases`（按 run 分组、时间倒序列出，**不去重**）。
- 寻找结束后：3-5 张卡片落 CaseRecord；对话流里那条特殊消息更新为"已完成"，带卡片入口。
- **验证标准**：在对话里进入案例寻找模式 → 发出特殊消息看到流式进度 → 出 3-5 张卡片 → 案例库新增一组（按时间线在最上）→ 对话消息显示卡片入口、可回跳。

### 阶段 D（可选，验证需求后）：接第三方数据商

- 新增 `agent/sources/newrank.py` 等，实现同一个 `SearchSource` 接口。
- 造卡引擎里按平台路由到对应数据源，互动数据填进卡片的 `metrics_json`。
- **这一阶段不在现在做**，等产品验证了"用户确实需要平台互动数据"再启动。架构已经给它留好位置。

---

## 8. 成本与额度

- **Tavily 免费档**：每月 1000 credits，不需要信用卡，每月 1 号重置。
- 消耗：basic 搜索 1 credit/次，advanced 搜索 2 credit/次；抽正文（extract）每 5 个成功 URL 算 1-2 credit。
- 一次"深度研究"按本方案的闸门（≤3 轮、≤20 来源）估算，大约消耗 20-40 credit。**免费额度够你每月跑 25-50 次研究做原型验证。**
- 正式上线、跑量上去后，建议上 Tavily $30/月档（4000 credits），并默认用 basic 档省钱。
- DeepSeek 的 LLM 调用成本另算（plan/reflect/synthesize 每阶段都要调模型），但 DeepSeek 单价很低，原型阶段可忽略。

---

## 9. 合规底线（写进代码注释和产品说明）

- 只采集**公开可访问**的网页内容，尊重 `robots.txt`。
- 每条案例卡片**必须保留原始来源链接**（PRD 14.4），AI 摘要不能取代原文。
- 不绕过任何平台的登录墙、验证码、签名加密。
- 不做小红书/抖音/公众号/大众点评的自建爬虫。
- 接第三方数据商时，数据合规责任通过商业合同转移给服务商。

---

## 10. 下一步

阶段 A 是地基，最小、最独立、风险最低。建议从这里开始写代码：先把 `SearchSource` 接口和 `TavilySource` 落地并测通，再往上叠研究循环。需要我开始时，从阶段 A 动手。
