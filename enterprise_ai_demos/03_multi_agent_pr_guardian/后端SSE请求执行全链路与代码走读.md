# 🔍 CodeHelm (项目三 · 多智能体代码审查与沙箱自愈) 后端 SSE 请求执行全链路与代码逐行走读

本文档以你在前端控制台（`:8883`）选择内置漏洞靶场 **「秒杀下单漏洞（SQL 注入 + 负数购买量刷钱 + 库存超卖）」** 并点击 **【启动多智能体审查与自愈流水线】** 为例，采用**全链路高清图集 + 逐行源码定位 + 真实事件帧拆解**的方式，完整梳理当浏览器向 `03_multi_agent_pr_guardian/backend/app.py` 发出 `POST /api/run_pipeline` 请求后，后端如何推进 **4 阶段确定性状态机流水线**、如何用 `asyncio.gather` 实现**双专家并发会诊**、如何计算 **Unified Git Diff**，以及如何在**物理隔离沙箱中跑真实 `unittest` 驱动多轮自愈**。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **HTTP/SSE 底层网关** | `common/web_server.py` `L117-L140` | `MiniApp.handle_client` | 保持 SSE 长连接，实时将每个阶段的 `stage`、`test_report`、`audit_done`、`fix_attempt` 编码刷给浏览器 |
| **路由入口挂载** | `03_multi_agent_pr_guardian/backend/app.py` `L469-L488` | `build_web_app` / `run_pipe` | 注册 `GET /api/challenges` 与 `POST /api/run_pipeline`，提取 `buggy_code` 与 `test_code` |
| **双漏洞靶场与红队单测** | `03_multi_agent_pr_guardian/backend/app.py` `L39-L202` | `CHALLENGES` | 内置 `flash_sale`（秒杀 SQL 注入+负数刷钱+超卖）与 `reconcile`（财务对账可变默认参数+除零）两套靶场 |
| **物理隔离沙箱执行器** | `03_multi_agent_pr_guardian/backend/app.py` `L207-L234` | `run_sandbox_unittest` / `extract_python_code` | 在 `/tmp` 创建一次性随机目录写入源码，用 `subprocess.run` 带 `8.0s` 超时执行 `python -m unittest -v` |
| **三大专职角色 Prompt** | `03_multi_agent_pr_guardian/backend/app.py` `L239-L254` | `SECURITY_PROMPT` / `PERF_PROMPT` / `FIXER_PROMPT` | 分别约束安全审计官、架构可靠性专家、首席自动修复工程师的审查视角与输出规范 |
| **4 阶段流水线编排器** | `03_multi_agent_pr_guardian/backend/app.py` `L346-L444` | `CodeHelmOrchestrator.run_pipeline` | **核心引擎**：串起红队复现 → `asyncio.gather` 双专家并发 → 最多 3 轮沙箱回归修复 + Unified Diff 生成 |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. 4 阶段多智能体并发会诊与沙箱自愈泳道时序图

![CodeHelm 4阶段多智能体流水线大字高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（已配置 22px 大字号）</summary>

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

<details>
<summary>📌 点击展开 Mermaid 源码版状态机控制流图（20px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '20px'}}}%%
flowchart TD
    START(["进入 run_pipeline(buggy_code, test_code) · L350"])
    S1["Stage 1 (L352-L354)<br/>yield stage:pre_test -> 隔离沙箱跑原始单测 -> yield test_report"]
    S2["Stage 2 (L357-L380)<br/>yield stage:parallel_audit -> asyncio.gather(Security, Perf) -> yield audit_done"]
    INIT_VARS["初始化自愈变量 (L383-L384)<br/>current_code = buggy_code · last_test_output = initial_test.output"]
    LOOP{"for attempt in range(1, 4) · L386"}
    S3_FIX["Stage 3 (L387-L405)<br/>拼装 5合1 fixer_input -> 调 Lead Fixer -> extract_python_code 抠代码"]
    S3_VERIFY["沙箱验真 + Diff (L406-L427)<br/>run_sandbox_unittest(candidate) + difflib.unified_diff -> yield fix_attempt"]
    PASSED{"verify_res['passed'] ? · L429"}
    SUCC["通关分支 (L430-L438)<br/>yield done(success=True, final_code) 并立即 return"]
    NEXT_ROUND["未通过滚动更新 (L440-L441)<br/>current_code = candidate · last_test_output = 新报错堆栈"]
    FAIL_ALL["3轮耗尽兜底 (L443)<br/>yield done(success=False, message='建议人工介入')"]

    START --> S1 --> S2 --> INIT_VARS --> LOOP
    LOOP -->|"attempt <= 3"| S3_FIX --> S3_VERIFY --> PASSED
    PASSED -->|"True (returncode==0)"| SUCC
    PASSED -->|"False"| NEXT_ROUND --> LOOP
    LOOP -->|"3轮均未过"| FAIL_ALL
```

</details>

---

### 3. 4 阶段数据加工与 SSE 事件组装流水线图（数据是怎么一步步拼接的？）

![CodeHelm 4阶段数据加工与SSE事件组装流水线](./assets/data_pipeline_and_sse_assembly.svg)

---

## 三、分步逐行代码走读（针对秒杀漏洞靶场 `flash_sale`）

### 第 1 步：路由接收缺陷源码与红队测试套件（`backend/app.py` `L480-L486`）
前端发起 `POST /api/run_pipeline`，请求体携带左侧编辑器的 `buggy_code` 和右侧红队测试套件 `test_code`。`run_pipe()` 提取参数后，通过 `async for evt in orch.run_pipeline(buggy, tests): yield evt` 进入 4 阶段流水线生成器（`L350`）。
> 💡 **架构设计对比**：项目一（ChatBI）和项目二（客服 RAG）是**自主工具循环型 Agent（ReAct）**，调哪个工具由模型自己决定；而代码 PR 门禁属于严格的研发工程 SOP，因此项目三采用了**确定性多智能体编排流水线（Deterministic Multi-Agent Pipeline）**——由 Python 代码牢牢掌控阶段推进，把不确定性收敛在单点分析与补丁生成内。

---

### 第 2 步：Stage 1 —— 物理隔离沙箱复现红队漏洞（`backend/app.py` `L351-L355` & `L207-L225`）
1. **`L352` 第 1 帧 SSE**：`yield {"event": "stage", "data": {"stage": "pre_test", "message": "阶段 1/4：正在隔离沙箱中运行红队测试套件复现漏洞..."}}`，点亮前端进度条第 1 步。
2. **`L353` 后台线程执行真实 `unittest`**：
   ```python
   initial_test = await asyncio.to_thread(run_sandbox_unittest, buggy_code, test_code)
   ```
   进入 `run_sandbox_unittest()`（`L207-L225`）：
   - `L209`：`with tempfile.TemporaryDirectory(prefix="codehelm_sbx_") as tmpdir:` 在系统 `/tmp` 下创建一次性空目录（退出 `with` 块自动彻底销毁，零残留）；
   - `L211-L212`：将待测代码写入 `target_module.py`，将红队单测写入 `test_suite.py`（单测顶部 `from target_module import create_order` 即可直接导入）；
   - `L214-L220`：调用 `subprocess.run([sys.executable, "-m", "unittest", "test_suite.py", "-v"], cwd=tmpdir, capture_output=True, text=True, timeout=8.0)`；
   - **原始代码为什么挂掉？** 因为 `flash_sale` 靶场（`L51-L59`）里写了 `f"SELECT ... WHERE username = '{username}'"` 字符串拼接 SQL，被 `test_2_sql_injection_blocked` 的 `"hacker' OR '1'='1"` 越权击穿；同时没校验 `quantity <= 0` 和 `stock < quantity`，连挂 3 个单测，`proc.returncode != 0`。
   - **数据组装（`L221-L222`）**：把 `proc.stdout` 和 `proc.stderr` 用换行拼接成完整终端报错文本 `output`，连同 `"passed": False` 返回。
3. **`L354` 第 2 帧 SSE**：推送 `event: test_report` (`phase="before_fix"`)，前端实时展示红队击穿堆栈。

---

### 第 3 步：Stage 2 —— `asyncio.gather` 双专职专家并发会诊（`backend/app.py` `L356-L380`）
1. **`L357` 第 3 帧 SSE**：推送 `event: stage` (`stage="parallel_audit"`)，点亮进度条第 2 步。
2. **`L358-L372` 同时并发飞出两路独立大模型协程**：
   ```python
   sec_task = self.client.chat(
       messages=[{"role": "system", "content": SECURITY_PROMPT}, {"role": "user", "content": f"请对以下待合入代码进行安全审计：\n```python\n{buggy_code}\n```"}],
       temperature=0.2,
   )
   perf_task = self.client.chat(
       messages=[{"role": "system", "content": PERF_PROMPT}, {"role": "user", "content": f"请对以下待合入代码进行性能与可靠性审查：\n```python\n{buggy_code}\n```"}],
       temperature=0.2,
   )
   sec_resp, perf_resp = await asyncio.gather(sec_task, perf_task)
   ```
   - **为什么要拆成两个专家并发，而不是让一个 Prompt 全看？**
     单一冗长 Prompt 极易产生“注意力稀释”（抓了 SQL 注入却漏掉库存并发边界）；拆成 `SECURITY_PROMPT` 和 `PERF_PROMPT` 两个独立上下文后，不仅检查粒度更深，而且 `asyncio.gather` 让两次大模型调用在网络上**并行执行**，端到端等待时间直接减半！
3. **`L373-L380` 第 4 帧 SSE**：把两份报告拼成 `{"event": "audit_done", "data": {"security_report": sec_resp.content, "perf_report": perf_resp.content}}` 一次性推给前端双栏面板。

---

### 第 4 步：Stage 3 & 4 —— 5 合 1 补丁生成、Git Diff 计算与最多 3 轮沙箱自愈（`L382-L444`）
1. **初始化自愈滚动变量（`L383-L384`）**：`current_code = buggy_code`，`last_test_output = initial_test["output"]`。
2. **进入最多 3 轮自愈循环 `for attempt in range(1, 4):`（`L386`）**：
   - **① 拼接 5 合 1 修复上下文 `fixer_input`（`L391-L397`）**：
     把 `current_code`（待修代码） + `sec_resp.content`（安全诊断） + `perf_resp.content`（可靠性诊断） + `test_code`（红队断言标准） + `last_test_output`（上次报错堆栈）按固定标题拼成一份高信息密度的指令发给 `FIXER_PROMPT`。
   - **② 正则剥离 Markdown 外壳（`L405` -> `L228-L234`）**：
     `extract_python_code(fix_resp.content)` 用正则 `r"```(?:python)?\s*\n(.*?)```"` 提取出可直接运行的纯净 Python 源码 `candidate_code`。
   - **③ 再次进隔离沙箱真跑 `unittest`（`L406`）**：
     检验修复后的代码（改用 `?` 参数化查询 + 校验 `quantity <= 0` 抛 `ValueError` + 校验库存余额）是否真正跑通全部 4 项红队测试。
   - **④ 计算标准 Git Unified Diff（`L408-L415`）**：
     ```python
     diff_lines = list(
         difflib.unified_diff(
             buggy_code.splitlines(),
             candidate_code.splitlines(),
             fromfile="a/service_original.py",
             tofile="b/service_patched.py",
             lineterm="",
         )
     )
     diff_text = "\n".join(diff_lines)
     ```
   - **⑤ 推送尝试结果帧（`L417-L427`）**：`yield {"event": "fix_attempt", "data": {"attempt": attempt, "code": candidate_code, "diff": diff_text, "passed": verify_res["passed"], "test_output": verify_res["output"]}}`。
3. **通关或自愈重试判定（`L429-L442`）**：
   - **通关（`verify_res["passed"] == True`）**：在 `L430` 推送 `event: done` (`success=True, attempts=attempt, final_code=candidate_code`) 并 `return` 提前结束循环！
   - **未通过（自愈闭环）**：在 `L440-L441` 把 `current_code` 更新为本轮 `candidate_code`，把 `last_test_output` 更新为本轮最新的 `verify_res["output"]`，自动进入下一轮 `attempt + 1` 对照新报错继续打补丁！

---

## 四、多智能体独立上下文隔离与自愈状态演变图解

与单 Agent 持续往同一个 `messages` 里追加消息不同，CodeHelm 采用**角色上下文隔离**（每次调用都是干净的 `[system, user]` 2 条消息，杜绝跨角色幻觉传染）：

![CodeHelm 多智能体独立上下文隔离与自愈状态演进图解](./assets/memory_context_evolution.svg)

```text
【Stage 2 并发协程 A —— Security Agent 独立 messages (L359)】共 2 条：
  [0] system | SECURITY_PROMPT（专注 SQL 注入、越权、负数盗刷，输出漏洞定位与修复方案）
  [1] user   | "请对以下待合入代码进行安全审计：\n```python\n<buggy_code>\n```"

【Stage 2 并发协程 B —— Performance Agent 独立 messages (L366)】共 2 条：
  [0] system | PERF_PROMPT（专注并发超卖、空列表除零、可变默认参数污染）
  [1] user   | "请对以下待合入代码进行性能与可靠性审查：\n```python\n<buggy_code>\n```"

【Stage 3 自愈循环 Attempt k —— Lead Fixer 独立 messages (L391-L403)】每轮全新构造 2 条：
  [0] system | FIXER_PROMPT（保持原函数签名，综合两份报告与报错堆栈，只输出完整 Python 源码）
  [1] user   | "【原始待修复代码】<current_code>\n【安全审计报告】...\n【性能审查报告】...\n【单元测试】<test_code>\n【上次报错日志】<last_test_output>"
```

---

## 五、补充：另外两条实战保护分支是什么时候触发的？

1. **沙箱死循环 8 秒硬熔断分支（`backend/app.py` `L219` & `L223-L224`）**
   - **触发条件**：如果用户在前端自定义靶场里写了 `while True: pass`，或者大模型生成的修复代码意外引入了死循环。
   - **代码走向**：`subprocess.run(..., timeout=8.0)` 在满 8 秒时立即强杀子进程并抛出 `subprocess.TimeoutExpired`，被 `L223` 捕获返回 `{"passed": False, "output": "执行超时 (>8s)：疑似存在死循环！"}`。下一轮自愈时，Lead Fixer 看到这句超时报错就会自动消除死循环条件！
2. **第二套靶场「财务对账引擎 `reconcile`」多缺陷联合修复（`backend/app.py` `L131-L201`）**
   - 当你在前端下拉框切换到第二套靶场时，原始代码存在两个极隐蔽的 Python 生产事故：`def settle_invoices(..., audit_trail: list = [])`（可变默认列表跨请求串数据污染）以及全未支付订单导致的 `total_net / paid_count` 除零崩溃。`PERF_PROMPT` 会在 Stage 2 精准揪出这两处隐患，并由 Lead Fixer 在 Stage 3 一次性改为 `audit_trail: Optional[list] = None` 与安全三元表达式。
