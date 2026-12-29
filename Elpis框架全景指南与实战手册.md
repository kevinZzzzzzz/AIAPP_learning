# Elpis 企业级全栈应用框架：全景指南与实战手册

> **核心摘要**：请注意区分 **`Elpis 框架`** 与 **`elpis-core`** —— `elpis-core` 仅仅是早期服务端底层的轻量加载器微内核；而 **`Elpis 框架`** 是一套完整的 **企业级全栈配置驱动（Schema-Driven / DSL）与 AI Agent 协同开发框架（以 npm SDK 形态交付）**。开发者在业务仓库中无需重复编写底层加载器、构建脚本和通用 CRUD 页面，只需编写**领域模型配置（Model DSL）+ 业务接口 + 少量扩展组件/Agent Skill**，即可由 Elpis 自动完成前后端扫描挂载、工程化编译、多项目派生渲染与 AI 智能体编排。

## 零、 框架作者、背景与官方 Git 仓库生态

### 1. 作者与项目起源
- **框架作者**：**哲玄**（技术社区、掘金、CSDN、抖音等平台常称 **“哲玄前端”**，腾讯资深前端/全栈工程师，GitHub ID：`fsiaonma`）。
- **起源与生态说明**：Elpis 最早源于作者主讲的《大前端全栈实践》体系，带领开发者从底层 `elpis-core` 加载器一步步构建企业级配置驱动全栈框架；随后由作者本人持续演进并正式开源发布 2.x 现代版（`@fsiaonma/elpis`），将后端升级为 **NestJS**、前端构建升级为 **Vite**，并深度融合了 **LangGraph AI Agent、MCP、RAG 与评测体系**。
- **NPM 包甄别提示**：在 npm 上搜索 `elpis` 时，看到的 `@wwlbo/elpis`、`@npmforzx/elpis`、`@hanvzur/elpis` 等大多是学员在学习 1.x 阶段发布的个人实践包；**作者本人官方维护并持续发版的主线包为 `@fsiaonma/elpis`**（`package.json` 署名 `"author": "哲玄"`，MIT 协议）。

### 2. 官方 Git 仓库与文档资源汇总

| 资源名称 | 官方地址 | 说明 |
| :--- | :--- | :--- |
| **Elpis 核心框架仓库** | <https://github.com/fsiaonma/elpis> | 框架主源码仓库（含 NestJS 服务端、Vite 插件、前端 Schema 引擎、LangGraph 运行时） |
| **架构设计文档 (SDD)** | <https://github.com/fsiaonma/elpis/tree/main/sdd> | 仓库内的中文架构设计文档（涵盖 Vite、Nest、Agent 与 Harness 各阶段设计细节） |
| **官方在线中文文档站** | <https://fsiaonma.github.io/elpis/> | 包含 12 张核心架构图、快速开始、Model DSL、SchemaView 与 AI Agent 完整手册 |
| **官方 NPM 包主页** | <https://www.npmjs.com/package/@fsiaonma/elpis> | 生产业务项目直接 `npm install @fsiaonma/elpis` 引入使用的 SDK 包 |
| **官方全栈业务示例 (`elpis-demo`)** | <https://github.com/fsiaonma/elpis-demo> | 官方完整业务示例仓库（含后台 CRUD、Agent、Skill、RAG、评测与 MCP，需配置 MySQL） |
| **官方应用案例 (`elpis-repomap`)** | <https://github.com/fsiaonma/elpis-repomap> | 基于 Elpis 构建的代码仓库智能导读生成系统（每条结论均精确引用源码行号） |

### 3. 源码克隆与本地二次开发（`npm link`）
如果你除了在业务项目中直接使用 `@fsiaonma/elpis` 外，还想拉取作者的框架源码进行阅读或二次定制：
```bash
git clone https://github.com/fsiaonma/elpis.git
cd elpis
npm install
npm run build        # 编译框架服务端至 dist/
npm test             # 运行框架内置单元测试 (mocha)
npm link             # 链接至全局，随后可在业务项目中执行 npm link @fsiaonma/elpis 实时联调
```

---

## 一、 Elpis 框架是干嘛用的？（定位与解决的核心痛点）

在企业级中后台与 AI 业务系统的日常研发中，团队往往面临三大痛点：
1. **80% 的重复 CRUD 劳动**：每个管理模块都要重复编写高度雷同的「搜索栏 + 分页表格 + 新增弹窗 + 编辑抽屉 + 详情面板 + 删除确认」。
2. **多业务线/多租户同构系统难维护**：同一类业务（如电商后台、连锁门店预约系统、多渠道内容后台）往往有 80% 菜单和字段相同、20% 个性化差异，复制代码会导致维护灾难。
3. **中后台与 AI Agent 割裂（2.x 解决的新痛点）**：传统管理后台是一套技术栈，AI Agent（工具调用、RAG、多轮记忆）又是另一套独立服务，无法直接复用业务 Service 和权限链路。

**Elpis 框架**正是为了彻底解决上述问题而设计的全栈框架，其核心价值可以用四句话概括：

1. **约定优于配置（零手动注册）**：服务端模块、前端多页入口、环境配置、AI Agent 与 Skill 按约定目录和命名存放，启动时由框架自动扫描装配。
2. **领域模型继承（一套代码，派生多套系统）**：通过 `model`（行业基类模板）+ `project`（具体子项目差异覆盖）两级 DSL 模型深度合并，实现多项目高效复用。
3. **配置即页面（80% 配置自动生成 + 20% 自定义扩展兜底）**：一份 JSON Schema 风格的 `schemaConfig` 即可自动渲染出完整的 CRUD 管理页；遇到复杂个性化页面时，提供 **5 大前端自定义扩展插槽**无缝切入自定义 Vue 3 组件。
4. **同进程 AI Agent 运行时（Elpis 2.x）**：在同一服务端进程内内置基于 LangGraph 的 Agent 运行循环，Skill 可直接调用业务 Service，开箱支持 Tool、MCP、RAG、Guardrail、SSE 流式输出与 Trace 评测。

---

## 二、 Elpis 框架的架构演进（1.x 经典版 vs 2.x AI 全栈版）

在开源社区与工程实践中，Elpis 框架经历了从 **1.x 经典全栈版** 到 **2.x 现代 AI 全栈版** 的演进，两代版本保持了**完全一致的前端领域模型（Model DSL）与双入口设计**，主要升级了底层引擎与 AI 能力：

| 维度 | `elpis-core`（仅底层微内核） | **Elpis 1.x 框架**（如 `@wwlbo/elpis`） | **Elpis 2.x 框架**（如 `@fsiaonma/elpis`） |
| :--- | :--- | :--- | :--- |
| **定位** | 仅服务端 Koa 目录加载器内核 | 配置驱动型全栈中后台框架 | **配置驱动中后台 + 同进程 AI Agent 全栈框架** |
| **服务端架构** | Koa 2 + 自定义 Loader | Koa 2 + Loader + Ajv `router-schema` | **NestJS 12 (TypeScript)** + DTO `ValidationPipe` |
| **前端构建引擎** | 无 | **Webpack 5** + HappyPack + HMR | **Vite 8** + `@vitejs/plugin-vue` + 极速 HMR |
| **前端 UI 与状态** | 无 | Vue 3 + Pinia + Vue Router + Element Plus | Vue 3 + Pinia + Vue Router + Element Plus (支持中英双语) |
| **领域模型引擎** | 无 | `model` + `project` 继承 + `schema-view` | `model` + `project` 继承 + `schema-view`（含 `detailPanel`） |
| **安全与多租户** | 无 | `s_sign` 接口签名 + `proj_key` 项目隔离 | 全局 `ApiSignGuard` + `ProjKeyInterceptor` + 白名单 |
| **AI 原生能力** | 无 | 无 | **内置 LangGraph 运行时**：Agent / Skill / Tool / MCP / RAG / Trace / Job |
| **Node 版本要求** | Node 14+ | Node 18+ | Node 20.19+ 或 Node 22.12+ |

### Elpis 整体运行架构图

```mermaid
flowchart TB
    subgraph Browser["浏览器端 (Vue 3 + Element Plus + Vite/Webpack)"]
        PL["/view/project-list<br/>多项目门户页"]
        DB["/view/dashboard<br/>领域模型主容器 (Header + Sider)"]
        SV["schema-view<br/>(SearchBar + Table + Create/Edit/Detail Drawer)"]
        CV["custom / iframe / sider<br/>自定义业务视图与扩展组件"]
        CURL["$elpisCurl / $curl<br/>自动注入 s_t, s_sign, proj_key"]
        PL --> DB
        DB --> SV
        DB --> CV
        SV --> CURL
        CV --> CURL
    end

    subgraph ElpisSDK["Elpis 框架运行时 (serverStart & frontendBuild)"]
        PIPE["全局请求管道<br/>ApiSignGuard → ProjKeyInterceptor → ValidationPipe → AllExceptionsFilter"]
        MODEL_ENGINE["Model DSL 解析与继承引擎<br/>model/{domain}/model.js ⊕ project/{proj}.js"]
        NEST["服务端业务层 (NestJS Modules / Koa Controllers)<br/>GET /list | GET | POST | PUT | DELETE"]
        AGENT["内置 LangGraph AI Agent 运行时 (2.x)<br/>Guardrail → Plan → Execute(Skill/Tool/MCP) → Observe"]
    end

    CURL -->|"HTTP / SSE"| PIPE
    PIPE -->|"/api/project/*"| MODEL_ENGINE
    PIPE -->|"/api/proj/*"| NEST
    PIPE -->|"/api/ai/agent/*"| AGENT
    AGENT <-->|"同进程直接复用"| NEST
```

---

## 三、 Elpis 框架核心机制详解

### 1. 双入口机制：`serverStart` 与 `frontendBuild`
业务项目不需要维护繁杂的 Webpack/Vite 配置文件或服务端启动样板代码，根目录仅需两个极简入口文件：
- **`server.js`**：调用 `serverStart({ name, icon, homePage, locale })` 启动服务端容器（默认监听 `8080` 端口），自动合并框架与业务的多环境配置（`config.default.js` -> `config.{local|beta|prod}.js`），并挂载所有模块与页面渲染路由。
- **`build.js`**：调用 `frontendBuild(process.env._ENV)`。
  - 当 `_ENV=local` 时：启动前端热更新开发服务器（默认 `127.0.0.1:9002`），同时扫描**框架内置页面**与**业务 `app/pages/**/entry.*.js` 页面**。
  - 当 `_ENV=production` 时：打包编译所有前端资源与 `.tpl` 模板到业务项目的 `app/public/dist/` 目录。

### 2. 领域模型与多项目继承（`model` ⊕ `project`）
Elpis 最具特色的设计是位于项目根目录的 `model/` 文件夹：
```text
model/
└── appointment/                 # 领域模型目录（modelKey = appointment）
    ├── model.js                 # 行业通用基类模板（定义通用菜单、通用 Schema 字段与按钮）
    └── project/
        ├── clinic.js            # 子项目 1：医疗门诊预约（proj_key = clinic）
        └── salon.js             # 子项目 2：美业沙龙预约（proj_key = salon）
```
框架使用深度合并策略（数组按元素的唯一 **`key`** 对齐合并）：
- **基类有、子项目未声明**：原样继承保留；
- **基类与子项目有相同 `key`**：递归深度合并，子项目属性覆盖基类属性（例如将“客户姓名”改为“就诊人姓名”）；
- **仅子项目有该 `key`**：作为该子项目的专属菜单或字段追加。

框架自动暴露 3 个内置模型查询接口供前端渲染导航与项目切换：
- `GET /api/project/model_list`：获取所有领域模型及其下属子项目列表；
- `GET /api/project?proj_key=<key>`：获取某个子项目合并继承后的完整 DSL 配置；
- `GET /api/project/list?proj_key=<key>`：获取同一领域模型下的兄弟项目列表（用于顶部一键切换项目）。

### 3. 四大菜单视图类型（`moduleType`）
在 `model.js` 的 `menu` 数组中，每个菜单项（`menuType: 'module'`，或分组 `menuType: 'group'`）通过 `moduleType` 决定渲染模式：

| `moduleType` | 配置字段 | 渲染效果与适用场景 |
| :--- | :--- | :--- |
| **`schema`** | `schemaConfig` | **核心低代码模式**：由 `schema-view` 自动生成「搜索栏 + 表格 + 新增/编辑/详情抽屉 + 删除」完整 CRUD 页面 |
| **`custom`** | `customConfig: { path: '/xxx' }` | **自定义视图模式**：跳转到业务自定义的 Dashboard 子路由页面（如复杂数据大屏、AI 对话工作台） |
| **`sider`** | `siderConfig: { menu: [...] }` | **侧边栏布局模式**：在顶部一级菜单下开启左侧二级菜单树，子菜单内可继续嵌套 `schema` / `custom` / `iframe` |
| **`iframe`** | `iframeConfig: { path: 'https://...' }` | **外部嵌入模式**：通过无边框 `<iframe>` 嵌入第三方系统、BI 报表或外部文档 |

### 4. `schemaConfig`：一份字段定义，五处组件复用
在 `moduleType: 'schema'` 中，每个字段在 `schema.properties` 里只声明一次数据类型与校验规则（如 `type`、`label`、`minLength`、`maximum`），再按需挂载各 UI 区域的 `xxxOption`——**挂了哪个 Option，该字段就会自动出现在哪个组件里**：

```javascript
booking_title: {
  type: 'string',
  label: '预约事项',
  minLength: 2,
  maxLength: 50,
  tableOption: { width: 200, 'show-overflow-tooltip': true }, // 1. 出现在表格列
  searchOption: { comType: 'input', default: '' },            // 2. 出现在顶部搜索栏
  createFormOption: { comType: 'input', default: '' },        // 3. 出现在「新增」抽屉表单
  editFormOption: { comType: 'input', disabled: false },      // 4. 出现在「编辑」抽屉表单
  detailPanelOption: {}                                       // 5. 出现在「详情」只读抽屉
}
```

常用内置表单与搜索控件类型（`comType`）：
- 搜索栏（`searchOption.comType`）：`input`（文本输入）、`select`（静态下拉，配 `enumList`）、`dynamicSelect`（远程接口下拉，配 `api`）、`dateRange`（日期区间）。
- 表单（`createFormOption` / `editFormOption`）：`input`、`inputNumber`、`select`（配 `enumList`）。

同时，`schema-view` 严格遵循统一的 **RESTful 5 接口约定**（假设 `schemaConfig.api` 为 `/api/proj/booking`）：
1. **分页列表查询**：`GET /api/proj/booking/list?page=1&size=50&...搜索条件` → 返回 `{ success: true, data: [...], metadata: { total } }`
2. **单条详情/回填**：`GET /api/proj/booking?<mainKey>=<val>` → 返回 `{ success: true, data: { ... } }`
3. **新增记录**：`POST /api/proj/booking` → Body 为表单 JSON，返回 `{ success: true, data: ... }`
4. **修改记录**：`PUT /api/proj/booking` → Body 含 `mainKey` 与修改字段，返回 `{ success: true, data: ... }`
5. **删除记录**：`DELETE /api/proj/booking` → Body 为 `{ <mainKey>: <val> }`，返回 `{ success: true, data: ... }`

### 5. 请求安全签名与多项目隔离管道
Elpis 默认内置严密的请求拦截链路：
- **接口签名（`ApiSignGuard`）**：所有包含 `/api` 的请求（除 `config` 中 `apiSignVerify.whiteList` 白名单外）必须携带 `s_t`（毫秒时间戳，10 分钟内有效）和 `s_sign`（`md5("${SIGN_KEY}_${s_t}")`）。前端使用内置别名 **`$elpisCurl`**（或 `$curl`）发请求时会自动计算并携带签名。
- **项目隔离（`ProjKeyInterceptor`）**：所有包含 `/api/proj/` 的接口自动校验请求头 `proj_key`，并注入到服务端请求上下文（NestJS 中为 `req.projKey`，Koa 中为 `ctx.projKey`），缺失时返回错误码 `446`。

---

## 四、 Elpis 怎么用？（从 0 到 1 标准开发流程）

下面以最新 **Elpis 2.x（`@fsiaonma/elpis`）** 为主线（文末附 1.x Koa 写法对照），演示完整开发步骤。

### 第一步：环境准备与安装
确保使用 **Node.js `>= 20.19.0` 或 `>= 22.12.0`**：

```bash
mkdir my-elpis-app && cd my-elpis-app
npm init -y
npm install @fsiaonma/elpis
npm install -D typescript @types/node @types/express nodemon concurrently cross-env
```

### 第二步：标准目录结构
```text
my-elpis-app/
├── app/
│   ├── modules/            # [服务端] NestJS 业务模块（自动扫描 *.module.ts）
│   ├── agents/             # [AI 层] Agent 定义（自动扫描 *.agent.ts）
│   ├── skills/             # [AI 层] Skill 工具函数（自动扫描 *.skill.ts）
│   ├── jobs/               # [任务层] 一次性/定时离线任务（*.job.ts，通过 jobStart 调用）
│   ├── pages/              # [前端层] 自定义页面 entry.<page>.js 与 5 大扩展点
│   └── public/             # [静态资源] 静态文件与前端构建输出目录 dist/
├── config/
│   ├── config.default.js   # 默认公共配置（如签名白名单、默认参数）
│   ├── config.local.js     # 本地开发环境配置（如大模型 API Key、本地数据库）
│   └── config.prod.js      # 生产环境配置
├── model/                  # [核心 DSL] 领域模型与多项目继承配置
├── server.js               # 服务端启动入口（调用 serverStart）
├── build.js                # 前端构建入口（调用 frontendBuild）
├── tsconfig.json           # TypeScript 编译配置（rootDir: ./app -> outDir: ./dist）
└── package.json
```

### 第三步：编写双入口与配置
**1. `server.js`**：
```javascript
const { serverStart } = require('@fsiaonma/elpis');

serverStart({
  name: '企业智能中台',
  homePage: '/view/project-list', // 默认落地页与未知路由兜底重定向
});
```

**2. `build.js`**：
```javascript
const { frontendBuild } = require('@fsiaonma/elpis');

// _ENV 为 'local' 时启动 Vite HMR 服务(9002)；为 'production' 时打包至 app/public/dist
frontendBuild(process.env._ENV);
```

**3. `config/config.default.js`**：
```javascript
module.exports = {
  apiSignVerify: {
    // 方便命令行/第三方回调免签名调试的接口路径白名单
    whiteList: ['/api/health'],
  },
};
```

### 第四步：编写领域模型 `model/`
创建 `model/shop/model.js` 与 `model/shop/project/flagship.js`，定义 `schemaConfig`、`tableConfig`（`headerButtons` / `rowButtons`）和 `componentConfig`（`createForm` / `editForm` / `detailPanel`）。

### 第五步：编写服务端业务接口
在 `app/modules/product/` 下创建 `product.module.ts` 和继承自 `BaseController`（`@fsiaonma/elpis/nest`）的 `product.controller.ts`：
- 成功响应统一调用：`return this.success(data, metadata)`
- 失败响应统一调用：`return this.fail(message, code)`

> **附：若使用 Elpis 1.x（Koa 版 `@wwlbo/elpis`）的服务端写法对照**：
> - 无需 `tsconfig.json`，直接在 `app/controller/product.js` 中导出 `(app) => class ProductController extends Elpis.Controller.Base(app) { ... }`；
> - 在 `app/router/product.js` 中绑定路由，在 `app/router-schema/product.js` 中用 JSON Schema 声明参数校验规则。

### 第六步：前端 5 大扩展点（当纯配置不够用时）
Elpis 在前端预留了 5 个约定路径，文件存在时自动接入构建，不存在时自动以空模块兜底：

1. **独立多页入口**：`app/pages/<page>/entry.<page>.js`，使用 `import boot from '$elpisBoot'; boot(App);`，构建后通过 `/view/<page>` 访问。
2. **Dashboard 自定义子路由**：`app/pages/dashboard/router.js`，导出 `({ routes, siderRoutes }) => { ... }`，配合菜单 `moduleType: 'custom'` 渲染任意自定义 Vue 页面。
3. **SchemaView 自定义抽屉/弹窗组件**：`app/pages/dashboard/complex-view/schema-view/components/component-config.js`，注册如审核弹窗 `auditForm`，按钮通过 `eventKey: 'showComponent', eventOption: { comName: 'auditForm' }` 唤起。
4. **SchemaForm 自定义表单控件**：`app/pages/widgets/schema-form/form-item-config.js`，扩展富文本、上传器等新 `comType`（暴露 `getValue` 与 `validate`）。
5. **SchemaSearchBar 自定义搜索控件**：`app/pages/widgets/schema-search-bar/search-item-config.js`，扩展级联选择器等搜索组件（暴露 `getValue` 与 `reset`）。

> **注意**：新增或删除上述扩展文件后，需重启 `npm run build:dev` 让构建工具重新绑定模块别名。

### 第七步：接入内置 AI Agent 与 Skill（Elpis 2.x）
1. **定义 Skill（`app/skills/query-order.skill.ts`）**：声明 `name`、`description`、`inputSchema`（JSON Schema）和 `execute(input, ctx)` 函数。
2. **定义 Agent（`app/agents/assistant.agent.ts`）**：声明 `name`、`skills: ['query-order']`、`tools: []` 和 `prompt`。
3. **配置 LLM（`config/config.local.js`）**：在 `ai.llm` 下配置任意 OpenAI 兼容模型（如通义千问 Qwen、DeepSeek、OpenAI 等）。
4. **调用 Agent**：
   - 同步调用：`POST /api/ai/agent/run`，Body `{ "agent": "assistant", "input": "...", "threadId": "optional-session-1" }`
   - SSE 流式调用：`POST /api/ai/agent/run/stream`（实时推送 `plan`、`skill`、`tool`、`observe`、`delta`、`final` 步骤事件）。

---

## 五、 本工作区落地项目说明（`elpis-ai-appointment`）

为了让你直观体验 Elpis 框架的完整威力，我们在当前工作区落地了一个真实可运行的 **Elpis 2.2 全栈项目** —— **[elpis-ai-appointment](./elpis-ai-appointment)**（**AI 智能预约与多门店管理中台**）：

1. **多项目领域模型继承实战（`model/appointment/`）**：
   - 基类模板 `model/appointment/model.js` 定义了通用的「预约工单管理（Schema CRUD）」、「服务项目管理（Schema CRUD）」、「AI 预约工作台与看板（Custom 自定义视图）」及「运营中心（Sider 二级导航）」。
   - 派生出两个差异化子项目：**智慧医疗门诊预约系统（`proj_key = clinic`）** 与 **高端美业沙龙预约系统（`proj_key = salon`）**，共用一套前后端代码，自动呈现不同的字段文案、专属菜单与隔离数据！
2. **完整 NestJS 后端 CRUD 与多租户数据隔离（`app/modules/`）**：
   - `booking` 模块与 `service-item` 模块完整实现了 Elpis SchemaView 要求的全部 5 类标准接口（分页筛选列表、详情回填、新增、修改、删除）与动态下拉枚举接口，内置丰富的内存种子数据，开箱即用无需额外部署 MySQL。
3. **前端门户与自定义扩展视图（`app/pages/`）**：
   - 实现了 `/view/project-list` 多项目门户页与 Dashboard 自定义路由 `/ai-workbench`（统计卡片 + 智能排期助手面板）。
4. **内置 AI Agent 与业务 Skill 联动（`app/agents/` & `app/skills/`）**：
   - 内置 `appointment-query` 与 `appointment-create` 两个业务 Skill 及 `appointment-assistant` Agent，直接打通预约数据库服务。

### 快速启动命令

> **提示**：Elpis 2.x 需要 Node.js `>= 20.19.0` 或 `>= 22.12.0`（本机 NVM 已安装 `v22.23.1`，若全局默认版本较低，请先执行 `nvm use 22.23.1`）。

```bash
cd elpis-ai-appointment

# 方式一：生产构建后单进程一键体验（最简单，仅需一个终端）
npm run build:prod
npm run prod
# 浏览器打开：http://localhost:8080/view/project-list

# 方式二：本地全栈热更新开发模式（开启两个终端）
# 终端 1（启动 Vite 前端热更新服务 9002）：
npm run build:dev
# 终端 2（编译 TS 并启动 NestJS 服务 8080）：
npm run dev
```

