# Elpis 智能预约与多门店管理中台 (`elpis-ai-appointment`)

本项目是基于 **`@fsiaonma/elpis` (v2.2.0)** 企业级全栈配置驱动框架搭建的完整实战落地应用，紧扣 **AI 智能预约与多业态管理** 场景。

- **Elpis 框架作者**：哲玄（哲玄前端 / GitHub: `fsiaonma`）
- **Elpis 官方源码仓库**：<https://github.com/fsiaonma/elpis>
- **Elpis 官方中文文档**：<https://fsiaonma.github.io/elpis/>

## 已落地的核心特性

1. **Model ⊕ Project 领域模型继承 (`model/appointment/`)**：
   - 基础模型 `model/appointment/model.js`：声明通用的预约工单管理（Schema 视图）、服务目录配置（Schema 视图）、AI 预约工作台（Custom 自定义视图）。
   - 子项目 1 `project/clinic.js` (`proj_key=clinic`)：**仁心智慧医疗门诊**（自动覆盖为就诊人、挂号科室、出诊医师术语）。
   - 子项目 2 `project/salon.js` (`proj_key=salon`)：**悦己高端美业沙龙**（自动覆盖为 VIP 会员、SPA 护理套餐，并额外派生 `sider` 二级侧边栏「门店运营中心」）。
2. **SchemaView 全自动 CRUD 闭环 (`app/modules/`)**：
   - 完整实现 `GET /list`、`GET`、`POST`、`PUT`、`DELETE` 五大标准接口与 `dynamicSelect` 动态枚举接口（`/api/proj/service_enum/list`）。
   - 通过 Elpis 内置 `ApiSignGuard` 校验签名、通过 `ProjKeyInterceptor` 按 `proj_key` 自动隔离医疗门诊与美业沙龙的数据。
3. **前端自定义门户与扩展路由 (`app/pages/`)**：
   - `/view/project-list`：多项目门户选择页。
   - `/view/dashboard/ai-workbench`：通过 `app/pages/dashboard/router.js` 扩展的自定义实时 KPI 看板 + 智能预约管家交互页。
4. **同进程 AI Agent、Skill 与离线 Job (`app/agents/`、`app/skills/`、`app/jobs/`)**：
   - 内置 `booking-query`、`booking-create` 两个业务 Skill 及 `appointment-assistant` Agent。
   - 支持配置 `LLM_API_KEY` 启用 LangGraph 多轮大模型推理，也支持无 Key 开箱即用的本地确定性 Skill 引擎体验。
   - 内置 `daily-summary` 一次性任务，可通过 `npm run job:summary` 独立运行。

## 运行方式

> 环境要求：**Node.js >= 20.19.0 或 >= 22.12.0**（本机已安装 NVM `v22.23.1`，运行前可执行 `nvm use 22.23.1`）。

### 方式 A：单终端生产模式快速体验（推荐首次一键预览）

```bash
# 1. 编译前端页面与模板至 app/public/dist
npm run build:prod

# 2. 编译后端 TS 模块并启动服务（默认监听 http://localhost:8080）
npm run prod
```

打开浏览器访问：<http://localhost:8080/view/project-list>

### 方式 B：双终端全栈热更新开发模式

```bash
# 终端 1：启动 Vite 前端 HMR 开发服务 (127.0.0.1:9002)
npm run build:dev

# 终端 2：启动 TypeScript 监听编译与 NestJS 服务端 (0.0.0.0:8080)
npm run dev
```

### 方式 C：运行一次性离线任务 (`jobStart`)

```bash
npm run job:summary
```

