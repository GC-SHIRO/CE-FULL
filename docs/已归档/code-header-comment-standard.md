# 代码头注释规范

版本：v0.1
适用范围：CompoundEye 前端、后端、脚本与自有 HTML 预览页
语言要求：所有自有代码文件的文件头注释统一使用中文

## 1. 现状结论

当前自有代码主要分为两块：

- 后端：`server/src/compoundeye_server/` 下 21 个 Python 文件。多数已有模块 docstring，但主要使用英文。
- 前端：`CompoundEye/app/`、`CompoundEye/src/`、`CompoundEye/scripts/` 下 27 个 TS / TSX / JS / HTML 文件。多数没有文件级头注释。

不纳入本规范的文件：

- 第三方依赖：`server/.venv/`、`node_modules/`
- 构建产物：`CompoundEye/dist/`、`CompoundEye/output/`
- 缓存文件：`__pycache__/`
- 二进制资源：图片、字体、数据库、可执行文件
- 机器严格解析且不支持注释的文件：JSON、`package-lock.json`

## 2. 目标

文件头注释用于让读者在打开文件的前 5 秒理解三件事：

- 这个文件负责什么。
- 它和系统其他边界如何协作。
- 修改时最容易踩到的约定或风险是什么。

文件头注释不用于记录作者、创建日期、修改历史，也不重复解释 import、类型声明或显而易见的实现细节。

## 3. 通用规则

- 所有一方自有源码文件都应有文件头注释，空的包初始化文件可用一句话说明包职责。
- 注释必须使用中文；技术名词、协议名、库名、事件名、接口名保持原文。
- 长度控制在 1 到 6 行。复杂边界文件可放宽到 8 行。
- 只写稳定职责，不写短期 TODO。短期任务放到 issue、PR 或临近代码注释。
- 不写作者、创建日期、更新时间、版权占位，除非未来项目引入正式许可证头。
- 文件头之后空一行，再进入 import、声明或正文。
- 如果文件有必须位于最顶部的语法元素，先保留该元素，再放头注释。

必须位于顶部的元素示例：

- Python：shebang、encoding 声明可在模块 docstring 前；模块 docstring 必须在 `from __future__` 前。
- HTML：`<!doctype html>` 放第一行，文件头注释放在其后。
- JS 可执行脚本：shebang 放第一行，文件头注释放在其后。
- TypeScript 三斜线指令如 `/// <reference ... />` 必须在文件头前。

## 4. 推荐内容结构

默认使用一句摘要即可：

```text
本文件负责……
```

当文件处在关键边界上，使用三段式：

```text
本文件负责……
对外边界：……
修改约定：……
```

字段说明：

- `本文件负责`：说明模块职责，不超过两句话。
- `对外边界`：说明它被谁调用、调用谁、承诺什么数据形状。
- `修改约定`：说明缓存、鉴权、流式传输、平台差异、环境变量等容易破坏行为的约定。

避免使用固定标签堆满每个文件。简单文件不需要硬凑“对外边界”和“修改约定”。

## 5. 各语言格式

### 5.1 Python

使用模块 docstring，放在文件最上方，位于 `from __future__` 之前。

```python
"""本文件负责组装 FastAPI 应用、注册路由、中间件和启动钩子。

修改约定：环境变量必须在 settings 缓存前加载，避免热重载读取旧配置。
"""

from __future__ import annotations
```

简单文件：

```python
"""本文件定义 CompoundEye 后端包元信息。"""

__version__ = "0.1.0"
```

### 5.2 TypeScript / TSX

使用 JSDoc 风格块注释，放在 import 之前。

```ts
/**
 * 本文件封装会话相关 API，供认证状态仓库调用。
 * 对外边界：组件不直接调用 fetch，只通过 store 间接触达这里。
 */

import { SessionUser } from '../types/auth';
```

页面文件可强调路由职责：

```tsx
/**
 * 本文件实现对话详情页，负责会话列表、消息流和移动端侧栏交互。
 * 修改约定：页面只编排 UI 与 store 行为，不直接拼接后端请求。
 */

import { router } from 'expo-router';
```

类型文件可简写：

```ts
/**
 * 本文件定义聊天域的前端类型，与后端 SSE 事件结构保持一致。
 */

export type MessageRole = 'user' | 'assistant' | 'system';
```

### 5.3 JavaScript 脚本

使用 JSDoc 风格块注释。若有 shebang，shebang 必须保留第一行。

```js
/**
 * 本脚本对本地 Web 端执行 Playwright 冒烟检查，并保存调试截图。
 * 修改约定：默认目标地址为 Expo Web 开发服务。
 */

const { chromium } = require('playwright');
```

### 5.4 HTML

`<!doctype html>` 保持第一行，中文文件头注释放在其后。

```html
<!doctype html>
<!--
  本页面用于预览 CompoundEye 标志资源，方便本地检查 SVG 在浏览器中的渲染效果。
-->
<html lang="en">
```

### 5.5 配置文件

- JSON 不添加头注释，因为 JSON 标准不支持注释。
- TOML 可使用 `#`，但只在配置含义不明显时添加。
- `package.json`、`tsconfig.json`、`app.json` 不添加伪注释字段。

## 6. 分层建议

后端 Python：

- `main.py`：说明应用组装、CORS、异常处理、启动钩子。
- `routes/*.py`：说明 HTTP 路由职责、鉴权要求、响应结构或 SSE 行为。
- `agent/*.py`：说明 LangGraph 状态、节点和流式输出边界。
- `providers/*.py`：说明模型供应商封装和环境变量约定。
- `models.py` / `schemas.py`：说明数据库模型与 API 数据模型边界。
- `security.py` / `deps.py` / `db.py`：说明安全、依赖注入、会话生命周期。

前端 TypeScript：

- `app/*.tsx`：说明页面路由职责和它编排的 store / 组件。
- `src/api/*.ts`：说明后端接口封装边界，禁止组件直接 fetch。
- `src/store/*.ts`：说明状态权威来源、缓存策略和异步副作用。
- `src/components/*.tsx`：说明组件职责、输入约定和平台差异。
- `src/storage/*.ts`：说明本地存储键、缓存权威性和清理策略。
- `src/types/*.ts`：说明类型与后端契约的对应关系。
- `src/theme/*.ts`：说明 token 来源和禁止内联颜色的约定。

## 7. 示例改写方向

当前后端英文 docstring 可统一改为中文，例如：

```python
"""本文件定义流式聊天路由。

对外边界：把 LangGraph 输出包装为 SSE，负责持久化用户消息与助手消息。
修改约定：客户端断开时必须保存已经生成的部分内容。
"""
```

当前前端无头注释文件可逐步补齐，例如：

```ts
/**
 * 本文件封装后端基础请求能力，统一处理 base URL、JSON、鉴权头和错误结构。
 * 对外边界：业务 API 文件基于这里构造请求，组件和 store 不重复实现 fetch 细节。
 */
```

## 8. 落地顺序

建议分两步执行：

1. 先批量统一后端 Python 文件头，把现有英文 docstring 翻译并按本规范压缩。
2. 再补齐前端 TS / TSX / JS / HTML 文件头，优先处理 `api/`、`store/`、`app/` 这些系统边界文件。

每次提交只做文件头注释，不混入功能改动，便于 code review。
