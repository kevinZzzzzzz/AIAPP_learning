# 🛡️ 项目三：CodeHelm —— 企业级多智能体（Multi-Agent）代码审计与自愈流水线

## 1. 这个项目是做什么的？

**CodeHelm** 对标 GitHub Copilot Workspace、Cursor Agent、Devin 以及大厂内部 CI/CD 智能门禁系统。它展示了当前 AI 工程界最火的 **Multi-Agent 协同编排 + 真实沙箱执行反馈闭环（Execution-Grounded Self-Healing）** 架构。

### 核心流程设计（为什么比单次问大模型强得多？）
如果只让一个大模型“帮我看看这段代码并改好”，往往顾此失彼（修了 SQL 注入却漏了超卖边界，或者改出来的代码连语法/单测都跑不通）。本项目把流水线拆成 **3 个严密阶段、4 个角色**：

```text
                  ┌──► 🕵️ Security Agent（专查注入/越权/负数刷单）──┐
原始缺陷代码 ──► Stage 1 沙箱红队单测复现漏洞 ──► Stage 2 并发会诊 ──┼──► 🛠️ Fixer Agent 生成完整补丁
                  └──► ⚡ Performance Agent（专查超卖/除零/污染）──┘           │
                                                                               ▼
                    🎉 100% PASS 输出 Git Diff  ◄── 是 ── 🧪 Stage 3 隔离沙箱重跑 unittest
                                                         │ 否（仍有报错，最多迭代 3 轮）
                                                         └── 把 Traceback 报错喂回 Fixer 继续修！
```

1. **Stage 1（红队单测先行）**：在 `tempfile.TemporaryDirectory` 隔离沙箱子进程（带 8 秒防死循环超时）中真跑 `python -m unittest`，直观展示原始代码是怎么被红队攻击用例（如 `' OR '1'='1`、负数购买量 `-5`）击穿的。
2. **Stage 2（`asyncio.gather` 双专家并发会诊）**：同时发出两个异步请求给 `deepseek-flash`，分别扮演安全专家和架构可靠性专家独立审查，耗时减半、视角互补。
3. **Stage 3（Generator-Verifier 自愈循环）**：首席修复工程师综合双专家意见 + 单测失败日志生成新代码，沙箱立即重跑验收；若未全绿则自动携带最新报错进入下一轮修复，直至 **全部测试用例 `OK`**，并自动计算 `difflib.unified_diff` 补丁！

---

## 2. 怎么运行？

```bash
# 方式 1：启动多智能体流水线可视化控制台（默认监听 8003 端口）
python3 enterprise_ai_demos/03_multi_agent_pr_guardian/app.py

# 浏览器打开：
# http://127.0.0.1:8003

# 方式 2：终端命令行闯关模式（在控制台直接看单测报错 -> 双专家报告 -> Diff -> 100% PASS）
python3 enterprise_ai_demos/03_multi_agent_pr_guardian/app.py --cli

# 方式 3：离线免 API Key 压测模式
python3 enterprise_ai_demos/03_multi_agent_pr_guardian/app.py --mock
```

---

## 3. 如何操作达到最佳演示效果？（3 种超好玩的闯关玩法）

打开 **http://127.0.0.1:8003** 后：

1. **玩法 1：一键修复“秒杀下单”三大线上事故（默认加载靶场 1）**
   - 直接点击左下角绿色按钮 **“🚀 启动 Multi-Agent 并发审计与自动修复流水线”**。
   - **观察右侧实时流式面板**：
     1. 左上方红色终端框先报出 `FAILED (failures=3)`——直观看到原代码被 SQL 注入、负数刷钱、库存超卖三个测试全部打穿！
     2. 中间左右两栏同时刷出 🕵️ 安全专家和 ⚡ 架构专家的独立诊断清单。
     3. 右上方绿色终端框变为 `Ran 4 tests ... OK`（100% 通过！），最下方自动渲染红绿高亮的 **Git Unified Diff**（可以看到 `f"SELECT ... '{username}'"` 被精准重构成了 `?` 参数化查询，且补齐了 `quantity <= 0` 与 `stock < quantity` 校验）。
2. **玩法 2：切换“靶场 2：财务对账引擎”**
   - 点击左上角 **“💸 靶场 2：财务对账引擎”**，再点启动。
   - 观察它如何精准揪出你前几天刚学过的 **Python 经典大坑 `audit_trail: list = []`（可变默认参数跨次调用污染）** 以及空账单 `ZeroDivisionError` 除零崩溃！
3. **玩法 3：自己动手故意加 Bug 考考它（自由沙盒模式）**
   - 左侧两个代码框**完全可编辑**！你可以直接在上面的 `target_module.py` 里故意多写一个除以 0、或者把返回值字段名故意改错，再点启动——亲眼看它在第 1 轮单测不过时自动触发第 2 轮重试修好！

---

## 4. 如何跟前端对接？（API 接口契约与流水线状态机）

在真实研发效能平台（或 AI IDE 插件）中，前端核心是维护一个 **流水线阶段状态机（Pipeline Stepper）** + **Monaco Editor / Diff Viewer**。

### 接口 1：获取内置靶场代码模板
- **请求**：`GET http://127.0.0.1:8003/api/challenges`
- **响应示例**：
  ```json
  {
    "model": "deepseek-flash",
    "challenges": {
      "flash_sale": { "name": "靶场 1...", "buggy_code": "...", "test_code": "..." },
      "reconcile":  { "name": "靶场 2...", "buggy_code": "...", "test_code": "..." }
    }
  }
  ```

### 接口 2：启动多智能体审查与修复流水线（POST + SSE）
- **请求**：`POST http://127.0.0.1:8003/api/run_pipeline`
- **请求体（JSON）**：
  ```json
  {
    "buggy_code": "待审查的 Python 源码字符串",
    "test_code": "unittest 测试用例源码字符串"
  }
  ```
- **SSE 事件流字典（按流水线推进顺序推送）**：

| `event` 名称 | `data` JSON 结构示例 | 前端 UI 状态更新建议 |
| :--- | :--- | :--- |
| `stage` | `{"stage": "pre_test" \| "parallel_audit" \| "fixing", "title": "..."}` | 驱动顶部 Steps 步骤条高亮当前所处阶段（1.红队测试 → 2.并发审计 → 3.生成补丁验收） |
| `test_report` | `{"phase": "before_fix", "passed": false, "returncode": 1, "output": "FAIL: test_2..."}` | 在“修复前测试面板”渲染终端报错日志 |
| `audit_done` | `{"security_report": "...", "perf_report": "...", "model": "deepseek-flash"}` | 同时点亮 Security Agent 与 Performance Agent 两张专家卡片并渲染 Markdown 报告 |
| `fix_attempt` | `{"attempt": 1, "fixed_code": "...", "diff": "--- before...", "passed": true, "test_output": "OK"}` | 1) 把 `buggy_code` 和 `fixed_code` 传给 `@monaco-editor/react` 的 `<DiffEditor />`；2) 更新修复后单测结果面板 |
| `done` | `{"success": true, "attempts": 1, "model": "deepseek-flash"}` | 若 `success === true` 弹出绿色通关横幅，并激活“一键采纳修复代码（Apply Patch）”按钮 |

### React + Monaco DiffEditor 对接示例

如果你在自己的 React 项目中安装了 `@monaco-editor/react`，收到 `fix_attempt` 事件后可以直接渲染媲美 VS Code / Cursor 的左右分栏 Diff 编辑器：

```tsx
import { DiffEditor } from "@monaco-editor/react";

// 当 SSE 收到 event === "fix_attempt" 时更新 fixedCode state：
<DiffEditor
  height="420px"
  language="python"
  theme="vs-dark"
  original={buggyCode}
  modified={fixedCode}
  options={{ readOnly: true, renderSideBySide: true }}
/>
```
