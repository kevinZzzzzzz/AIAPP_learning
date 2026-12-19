# 🔍 CodeHelm (项目三) 后端 SSE 请求执行全链路与代码逐行走读

本文档以你在前端选择内置靶场 **「秒杀下单漏洞（SQL 注入 + 负数购买量刷钱 + 库存超卖）」** 并点击运行流水线为例，完整拆解当浏览器向 `03_multi_agent_pr_guardian/backend/app.py` 发出 `POST /api/run_pipeline` 请求后，后端如何依次推进 **4 阶段确定性状态机流水线**、如何用 `asyncio.gather` 实现**双专家并发会诊**，以及如何在**隔离沙箱中跑真实 `unittest` 驱动多轮自愈**。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **HTTP/SSE 网关层** | `common/web_server.py` `L117-L140` | `MiniApp.handle_client` | 保持 SSE 长连接，实时将每个阶段的 `stage`、`audit_done`、`fix_attempt` 事件推给浏览器 |
| **路由入口挂载** | `03_multi_agent_pr_guardian/backend/app.py` `L469-L488` | `build_web_app` / `run_pipe` | 注册 `GET /api/challenges` 与 `POST /api/run_pipeline`，接收 `buggy_code` 与 `test_code` |
| **漏洞靶场与红队单测** | `03_multi_agent_pr_guardian/backend/app.py` `L39-L202` | `CHALLENGES` | 内置 `flash_sale`（秒杀下单漏洞）与 `reconcile`（财务对账可变默认参数+除零漏洞）两套靶场 |
| **物理隔离沙箱执行器** | `03_multi_agent_pr_guardian/backend/app.py` `L207-L234` | `run_sandbox_unittest` / `extract_python_code` | 创建临时目录写入代码，用 `subprocess.run` 带 8 秒超时跑 `python -m unittest -v` |
| **三大专职角色 Prompt** | `03_multi_agent_pr_guardian/backend/app.py` `L239-L254` | `SECURITY_PROMPT` / `PERF_PROMPT` / `FIXER_PROMPT` | 分别约束安全审计官、架构可靠性专家、首席自动修复工程师的审查焦点与输出格式 |
| **4 阶段流水线编排器** | `03_multi_agent_pr_guardian/backend/app.py` `L346-L444` | `CodeHelmOrchestrator.run_pipeline` | **核心引擎**：串起红队复现 → `asyncio.gather` 双专家并发 → 最多 3 轮沙箱回归修复 |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. 4 阶段多智能体并发会诊与沙箱自愈泳道时序图

![CodeHelm 4阶段多智能体流水线大字高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（22px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '22px'}, 'sequence': {'actorFontSize': 22, 'messageFontSize': 21, 'noteFontSize': 20, 'width': 160, 'messageMargin': 46}}}%%
sequenceDiagram
    autonumber
    participant FE as React控制台(:8883)
    participant Pipe as CodeHelm编排器
    participant Box as 隔离沙箱(unittest)
    participant Dual as Security+Perf双专家
    participant Fix as LeadFixer修复官

    FE->>Pipe: POST /api/run_pipeline {buggy_code, test_code} (L481)
    Pipe-->>FE: SSE [stage: pre_test] 点亮第 1 阶段 (L352)
    Pipe->>Box: to_thread(run_sandbox_unittest) 跑原始代码 (L353)
    Box-->>Pipe: passed=False 返回红队击穿堆栈
    Pipe-->>FE: SSE [test_report] 展示修复前漏洞报错 (L354)

    Pipe-->>FE: SSE [stage: parallel_audit] 点亮第 2 阶段 (L357)
    par asyncio.gather 并发会诊 (L358-L372)
        Pipe->>Dual: sec_task 审查 SQL注入与负数刷钱
    and
        Pipe->>Dual: perf_task 审查库存超卖与边界崩溃
    end
    Dual-->>Pipe: 同时汇聚两份专家报告
    Pipe-->>FE: SSE [audit_done] 双栏渲染诊断报告 (L373)

    loop 最多 3 轮沙箱回归自愈 (L386-L442)
        Pipe-->>FE: SSE [stage: fixing] 点亮第 3 阶段 (L387)
        Pipe->>Fix: 传入 5合1 上下文请求完整修复源码 (L398)
        Fix-->>Pipe: 返回新代码 -> difflib 算 Git Diff (L408)
        Pipe->>Box: 再次运行 unittest 回归校验 (L406)
        Box-->>Pipe: 返回 passed=True (returncode==0)
        Pipe-->>FE: SSE [fix_attempt] 展示 Diff 与单测结果 (L417)
    end
    Pipe-->>FE: SSE [done] {success: true} 点亮第 4 阶段通关 (L430)
```

</details>

---

### 2. 隔离沙箱防卡死机制与 5 合 1 自愈循环原理图

![隔离沙箱与5合1自愈机制图解](./assets/control_and_state_flow.svg)

---

## 三、分步逐行代码走读

### 第 1 步：路由接收缺陷源码与测试套件（`backend/app.py` `L480-L486`）
前端发起 `POST /api/run_pipeline`，携带左侧编辑器的 `buggy_code` 和右侧红队测试套件 `test_code`。`run_pipe()` 提取这两个字符串后，通过 `async for evt in orch.run_pipeline(buggy, tests): yield evt` 进入 4 阶段流水线生成器（`L350`）。
> **注意与前两个项目的架构差异**：项目一和项目二是让单个 Agent 自己决定调哪个工具（自主循环）；而代码合入审查属于严格的标准研发 SOP，所以项目三采用了**确定性编排工作流（Deterministic Multi-Agent Pipeline）**，不把流程控制权交给大模型的随机性。

---

### 第 2 步：Stage 1 —— 物理隔离沙箱复现漏洞（`backend/app.py` `L351-L355` & `L207-L225`）
1. **`L352` 第 1 次 `yield`**：推送 `event: stage` (`stage="pre_test"`)，前端顶部 4 步进度条点亮第 1 步。
2. **`L353` 后台线程跑真实单测**：`initial_test = await asyncio.to_thread(run_sandbox_unittest, buggy_code, test_code)`。
   跳入 `run_sandbox_unittest`（`L207-L225`）：
   - `L209`：`tempfile.TemporaryDirectory(prefix="codehelm_sbx_")` 在系统 `/tmp` 创建一次性随机目录（`with` 块结束自动彻底删除）；
   - `L211-L212`：把待测代码写成 `target_module.py`，把红队单测写成 `test_suite.py`；
   - `L214-L220`：调用 `subprocess.run([sys.executable, "-m", "unittest", "test_suite.py", "-v"], timeout=8.0)` 启动独立子进程跑测试，若超过 8 秒直接抛 `TimeoutExpired`（`L224`）防死循环；
   - 原始代码因存在 `f"SELECT ... WHERE username = '{username}'"` 拼接注入与负数数量未拦截，单测报错退出（`returncode != 0`，`passed = False`）。
3. **`L354` 第 2 次 `yield`**：推送 `event: test_report` (`phase="before_fix"`)，把红队击穿漏洞的真实堆栈展示给前端。

---

### 第 3 步：Stage 2 —— `asyncio.gather` 双专职专家并发会诊（`backend/app.py` `L356-L380`）
1. **`L357` 第 3 次 `yield`**：推送 `event: stage` (`stage="parallel_audit"`)，点亮进度条第 2 步。
2. **`L358-L372` 同时发出两路大模型协程**：
   - `sec_task`（`L358-L364`）：注入 `SECURITY_PROMPT`（专注 SQL 注入、越权、负数盗刷）；
   - `perf_task`（`L365-L371`）：注入 `PERF_PROMPT`（专注库存超卖、空列表除零、Python 可变默认参数 `[]` 污染）；
   - **`L372` 核心并发点**：`sec_resp, perf_resp = await asyncio.gather(sec_task, perf_task)` —— 两个大模型请求在网络层**同时并行飞行**，总耗时取决于较慢的那一个（比如各需 4 秒，串行要 8 秒，并发只需 4 秒！）。
3. **`L373-L380` 第 4 次 `yield`**：推送 `event: audit_done`，前端双栏同时渲染出安全专家与架构专家的 Markdown 报告。

---

### 第 4 步：Stage 3 & 4 —— 首席修复官生成补丁 + 最多 3 轮沙箱回归自愈（`backend/app.py` `L382-L444`）
1. **初始化自愈状态变量（`L383-L384`）**：
   - `current_code = buggy_code`
   - `last_test_output = initial_test["output"]`（第 1 轮把刚才 Stage 1 复现的报错日志喂进去）
2. **进入最多 3 轮的自愈循环 `for attempt in range(1, 4):`（`L386`）**：
   - **`L387` `yield` `event: stage`**：告知前端当前正在执行第 `attempt` 轮自动修复；
   - **`L391-L397` 拼装 5 合 1 修复上下文 `fixer_input`**：把 `current_code` + `安全报告` + `架构报告` + `test_code` + `last_test_output` 一次性喂给 `FIXER_PROMPT`（`L398-L404`）；
   - **`L405` 提取纯净代码**：`extract_python_code()`（`L228-L234`）用正则抠出模型返回的 ` ```python ... ``` ` 代码块；
   - **`L406` 真沙箱回归大考**：再次调用 `await asyncio.to_thread(run_sandbox_unittest, candidate_code, test_code)` 检验新代码能不能跑过全部红队单测！
   - **`L408-L415` 生成标准 Git 补丁**：调用 Python 标准库 `difflib.unified_diff` 对比原始 `buggy_code` 与 `candidate_code`，生成带 `+` / `-` 行号的 Unified Diff；
   - **`L417-L427` `yield` `event: fix_attempt`**：把修复代码、`diff`、是否通过 `passed` 和测试输出实时推给前端。
3. **分支判定（`L429-L442`）**：
   - **若 `verify_res["passed"] == True`（100% 通过！）**：立刻在 `L430` `yield {"event": "done", "data": {"success": True, "attempts": attempt, ...}}`，前端点亮 Stage 4 通关徽章并开放【一键采纳补丁】按钮，随后 `L438` `return` 结束！
   - **若本轮仍有某个边缘单测没过**：走到 `L440-L441`，执行 `current_code = candidate_code` 和 `last_test_output = verify_res["output"]`，带着最新的报错堆栈进入下一轮 `attempt + 1` 继续修正！若 3 轮全败则在 `L443` 推送 `success: False` 交由人工介入。
