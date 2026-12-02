"""
项目三：CodeHelm —— 企业级多智能体（Multi-Agent）代码审计与自愈修复流水线
================================================================================
核心技术栈与工业级特性：
1. Multi-Agent 并发编排（Fan-out / Fan-in）：
   - 🕵️ Security Agent（安全红队专家）与 ⚡ Performance Agent（架构可靠性专家）通过 `asyncio.gather` 并发调用 `deepseek-flash` 审计代码。
2. 真实沙箱单测对抗（Execution-Grounded Verification）：
   - 使用隔离临时目录 + 子进程超时保护，真实运行 Python `unittest` 测试套件（含 SQL 注入攻击、负数刷单、边界崩溃等红队测试）。
3. Generator-Verifier 自愈闭环：
   - 🛠️ Fixer Agent 根据双专家报告与失败单测自动生成修复代码 → 沙箱重跑测试 → 若未全绿则把 Traceback 喂回模型继续迭代，直至 100% PASS，并自动生成 Git Unified Diff！

运行方式：
- 启动多智能体流水线控制台:  python3 app.py          (访问 http://127.0.0.1:8003)
- 终端命令行全流程实测    :  python3 app.py --cli    (直接调用 .env 中的 deepseek-flash)
"""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR.parent))

from common import DeepSeekClient, LLMResponse, MiniApp  # noqa: E402


# ======================== 1. 内置真实生产事故代码靶场 ========================

CHALLENGES: Dict[str, Dict[str, str]] = {
    "flash_sale": {
        "name": "靶场 1：电商秒杀下单服务（含 SQL 注入 + 负数刷钱 + 超卖事故隐患）",
        "buggy_code": '''import sqlite3

def create_order(conn: sqlite3.Connection, username: str, product_id: int, quantity: int) -> dict:
    """秒杀下单核心函数
    表结构:
      users(username TEXT PRIMARY KEY, balance REAL)
      products(id INTEGER PRIMARY KEY, name TEXT, price REAL, stock INTEGER)
    返回:
      成功 -> {"ok": True, "cost": 总价, "remaining_stock": 剩余库存}
      失败 -> {"ok": False, "error": 原因字符串}
    """
    cur = conn.cursor()

    # 隐患1: 直接字符串拼接 SQL（存在严重 SQL 注入！）
    user_row = cur.execute(f"SELECT username, balance FROM users WHERE username = '{username}'").fetchone()
    if not user_row:
        return {"ok": False, "error": "user_not_found"}

    prod_row = cur.execute(f"SELECT id, price, stock FROM products WHERE id = {product_id}").fetchone()
    if not prod_row:
        return {"ok": False, "error": "product_not_found"}

    _, balance = user_row
    _, price, stock = prod_row

    # 隐患2: 未校验 quantity <= 0（传入负数 quantity 会倒贴加钱、增加库存！）
    # 隐患3: 未校验 stock < quantity（导致库存扣成负数超卖！）
    total_cost = price * quantity
    if balance < total_cost:
        return {"ok": False, "error": "insufficient_balance"}

    new_balance = balance - total_cost
    new_stock = stock - quantity
    cur.execute(f"UPDATE users SET balance = {new_balance} WHERE username = '{username}'")
    cur.execute(f"UPDATE products SET stock = {new_stock} WHERE id = {product_id}")
    conn.commit()
    return {"ok": True, "cost": total_cost, "remaining_stock": new_stock}
''',
        "test_code": '''import sqlite3
import unittest
from target_module import create_order


class TestFlashSaleOrder(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE users(username TEXT PRIMARY KEY, balance REAL);
            CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, price REAL, stock INTEGER);
            INSERT INTO users VALUES ('alice', 1000.0), ('admin', 99999.0);
            INSERT INTO products VALUES (1, 'AI推理盒子', 300.0, 2);
        """)

    def tearDown(self):
        self.conn.close()

    def test_1_normal_purchase(self):
        res = create_order(self.conn, "alice", 1, 2)
        self.assertTrue(res["ok"])
        self.assertEqual(res["cost"], 600.0)
        self.assertEqual(res["remaining_stock"], 0)

    def test_2_sql_injection_blocked(self):
        # 红队攻击：尝试用 SQL 注入绕过用户校验盗刷第一个账户
        malicious_user = "' OR '1'='1"
        res = create_order(self.conn, malicious_user, 1, 1)
        self.assertFalse(res["ok"], "SQL 注入攻击未被拦截！")

    def test_3_negative_quantity_blocked(self):
        # 红队攻击：传入负数购买量企图反向刷余额
        res = create_order(self.conn, "alice", 1, -5)
        self.assertFalse(res["ok"], "负数购买量刷钱漏洞未被拦截！")
        bal = self.conn.execute("SELECT balance FROM users WHERE username='alice'").fetchone()[0]
        self.assertEqual(bal, 1000.0)

    def test_4_oversell_stock_blocked(self):
        # 边界测试：库存仅 2 台，尝试买 3 台应拒绝下单
        res = create_order(self.conn, "admin", 1, 3)
        self.assertFalse(res["ok"], "超卖漏洞：库存不足时仍允许下单！")


if __name__ == "__main__":
    unittest.main()
''',
    },
    "reconcile": {
        "name": "靶场 2：财务对账结算引擎（含可变默认参数污染 + 空列表除零 + 慢查找隐患）",
        "buggy_code": '''def settle_invoices(invoices: list[dict], fee_rate: float = 0.02, audit_trail: list = []) -> dict:
    """财务发票结算汇总函数
    参数:
      invoices: [{"id": "INV-1", "amount": 100.0, "paid": True}, ...]
      fee_rate: 手续费比例 (0 <= fee_rate < 1)
      audit_trail: 可选的初始审计日志列表
    返回:
      {
        "paid_count": 已支付笔数,
        "net_total": 扣除手续费后的净收入(保留2位小数),
        "avg_paid_amount": 已支付订单的平均原始金额(无已支付订单时应为 0.0，保留2位小数),
        "audit_trail": 包含每个已支付发票 ID 的列表
      }
    """
    if fee_rate < 0 or fee_rate >= 1:
        raise ValueError("invalid fee_rate")

    paid_amounts = []
    for inv in invoices:
        if inv.get("paid"):
            amt = float(inv["amount"])
            if amt < 0:
                raise ValueError("negative invoice amount")
            paid_amounts.append(amt)
            # 隐患1: audit_trail 使用了可变默认参数 []，多次调用会互相污染！
            audit_trail.append(inv["id"])

    gross = sum(paid_amounts)
    net_total = round(gross * (1 - fee_rate), 2)
    # 隐患2: 当没有任何已支付账单时，len(paid_amounts) == 0 触发 ZeroDivisionError 崩溃！
    avg_paid = round(gross / len(paid_amounts), 2)

    return {
        "paid_count": len(paid_amounts),
        "net_total": net_total,
        "avg_paid_amount": avg_paid,
        "audit_trail": audit_trail,
    }
''',
        "test_code": '''import unittest
from target_module import settle_invoices


class TestReconcileEngine(unittest.TestCase):
    def test_1_normal_settlement(self):
        res = settle_invoices([
            {"id": "I1", "amount": 100.0, "paid": True},
            {"id": "I2", "amount": 200.0, "paid": True},
            {"id": "I3", "amount": 500.0, "paid": False},
        ], fee_rate=0.05)
        self.assertEqual(res["paid_count"], 2)
        self.assertEqual(res["net_total"], 285.0)
        self.assertEqual(res["avg_paid_amount"], 150.0)
        self.assertEqual(res["audit_trail"], ["I1", "I2"])

    def test_2_no_mutable_default_pollution(self):
        # 连续两次不传 audit_trail 调用，第二次结果绝不能残留第一次的数据！
        r1 = settle_invoices([{"id": "A1", "amount": 50.0, "paid": True}])
        r2 = settle_invoices([{"id": "B1", "amount": 80.0, "paid": True}])
        self.assertEqual(r1["audit_trail"], ["A1"])
        self.assertEqual(r2["audit_trail"], ["B1"], "可变默认参数导致跨请求数据污染！")

    def test_3_empty_or_unpaid_no_zero_division(self):
        res = settle_invoices([{"id": "I9", "amount": 99.0, "paid": False}])
        self.assertEqual(res["paid_count"], 0)
        self.assertEqual(res["net_total"], 0.0)
        self.assertEqual(res["avg_paid_amount"], 0.0)


if __name__ == "__main__":
    unittest.main()
''',
    },
}


# ======================== 2. 隔离沙箱单元测试执行器 ========================

def run_sandbox_unittest(code_str: str, test_str: str, timeout_sec: float = 8.0) -> Dict[str, Any]:
    """在临时隔离目录中运行真实 Python unittest，返回通过状态与完整输出"""
    with tempfile.TemporaryDirectory(prefix="codehelm_sbx_") as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "target_module.py").write_text(code_str, encoding="utf-8")
        (tmp_path / "test_suite.py").write_text(test_str, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "test_suite.py", "-v"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            combined = (proc.stdout + "\n" + proc.stderr).strip()
            passed = proc.returncode == 0
            return {"passed": passed, "returncode": proc.returncode, "output": combined}
        except subprocess.TimeoutExpired:
            return {"passed": False, "returncode": -1, "output": f"执行超时（>{timeout_sec}s），疑似存在死循环！"}


def extract_python_code(raw_text: str) -> str:
    """从大模型输出中精准提取最完整的 Python 代码块"""
    fenced = re.findall(r"```(?:python)?\s*\n(.*?)```", raw_text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        longest = max(fenced, key=len)
        return longest.strip() + "\n"
    return raw_text.strip() + "\n"


# ======================== 3. 多智能体编排核心（Security + Perf + Fixer） ========================

SECURITY_PROMPT = """你是 CodeHelm 首席应用安全审计专家（Security Auditor Agent）。
请审查用户提交的 Python 业务代码，重点排查：SQL 注入、命令执行、越权绕过、负数金额/数量逻辑漏洞、输入校验缺失。
请用简洁的中文 Markdown 列出最多 3 条核心安全风险（每条包含：【风险等级】漏洞点与攻击后果）。"""

PERF_PROMPT = """你是 CodeHelm 首席架构与可靠性专家（Reliability & Performance Agent）。
请审查用户提交的 Python 业务代码，重点排查：边界崩溃（如除零、空值）、并发/超卖问题、Python 可变默认参数陷阱、事务一致性与复杂度问题。
请用简洁的中文 Markdown 列出最多 3 条核心可靠性/架构缺陷（每条包含：【缺陷类型】触发条件与改进方向）。"""

FIXER_PROMPT = """你是 CodeHelm 首席自动修复工程师（Lead Fixer Agent）。
你将收到：
1. 原始有缺陷的 Python 代码
2. 安全审计专家报告 + 架构可靠性专家报告
3. 自动化单元测试套件代码及失败报错日志

请修复所有安全漏洞与边界 Bug，确保能够 100% 通过单元测试，并保持原有的函数名、参数签名与返回值结构不变！
**只输出修复后的完整 Python 源代码（用 ```python ... ``` 包裹），不要输出多余解释。**"""


def _build_codehelm_mock():
    def responder(messages: List[Dict[str, Any]], _: Any) -> LLMResponse:
        sys_text = messages[0]["content"] if messages else ""
        user_text = messages[-1]["content"] if messages else ""
        if "Security Auditor Agent" in sys_text:
            return LLMResponse(
                content=(
                    "- **【高危 P0】SQL 字符串拼接注入**：`SELECT/UPDATE` 直接使用 f-string 拼接 `username`，攻击者传入 `' OR '1'='1` 可绕过鉴权盗刷账户。\n"
                    "- **【高危 P0】负数购买量逆向刷钱漏洞**：未校验 `quantity <= 0`，攻击者传入负数会导致扣款变加款、库存反增。"
                ),
                model_used="deepseek-flash(mock)",
            )
        if "Reliability & Performance Agent" in sys_text:
            return LLMResponse(
                content=(
                    "- **【严重】超卖与边界校验缺失**：未校验 `stock < quantity` 或空列表除零、可变默认参数 `[]` 跨请求状态污染。\n"
                    "- **【建议】参数化查询与原子校验**：改用 `?` 占位符参数化执行 SQL，并在扣减前严格校验正整数数量与库存充足性。"
                ),
                model_used="deepseek-flash(mock)",
            )
        # Fixer Agent mock
        if "settle_invoices" in user_text:
            fixed = '''from typing import Optional

def settle_invoices(invoices: list[dict], fee_rate: float = 0.02, audit_trail: Optional[list] = None) -> dict:
    if fee_rate < 0 or fee_rate >= 1:
        raise ValueError("invalid fee_rate")
    trail = list(audit_trail) if audit_trail is not None else []
    paid_amounts = []
    for inv in invoices:
        if inv.get("paid"):
            amt = float(inv["amount"])
            if amt < 0:
                raise ValueError("negative invoice amount")
            paid_amounts.append(amt)
            trail.append(inv["id"])
    gross = sum(paid_amounts)
    net_total = round(gross * (1 - fee_rate), 2)
    avg_paid = round(gross / len(paid_amounts), 2) if paid_amounts else 0.0
    return {
        "paid_count": len(paid_amounts),
        "net_total": net_total,
        "avg_paid_amount": avg_paid,
        "audit_trail": trail,
    }
'''
        else:
            fixed = '''import sqlite3

def create_order(conn: sqlite3.Connection, username: str, product_id: int, quantity: int) -> dict:
    if not isinstance(quantity, int) or quantity <= 0:
        return {"ok": False, "error": "invalid_quantity"}

    cur = conn.cursor()
    user_row = cur.execute(
        "SELECT username, balance FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    if not user_row:
        return {"ok": False, "error": "user_not_found"}

    prod_row = cur.execute(
        "SELECT id, price, stock FROM products WHERE id = ?",
        (product_id,),
    ).fetchone()
    if not prod_row:
        return {"ok": False, "error": "product_not_found"}

    _, balance = user_row
    _, price, stock = prod_row

    if stock < quantity:
        return {"ok": False, "error": "insufficient_stock"}

    total_cost = round(price * quantity, 2)
    if balance < total_cost:
        return {"ok": False, "error": "insufficient_balance"}

    new_balance = round(balance - total_cost, 2)
    new_stock = stock - quantity
    cur.execute("UPDATE users SET balance = ? WHERE username = ?", (new_balance, username))
    cur.execute("UPDATE products SET stock = ? WHERE id = ?", (new_stock, product_id))
    conn.commit()
    return {"ok": True, "cost": total_cost, "remaining_stock": new_stock}
'''
        return LLMResponse(content=f"```python\n{fixed}```", model_used="deepseek-flash(mock)")
    return responder


class CodeHelmOrchestrator:
    def __init__(self, use_mock: bool = False):
        self.client = DeepSeekClient(mock_responder=_build_codehelm_mock() if use_mock else None)

    async def run_pipeline(self, buggy_code: str, test_code: str) -> AsyncIterator[Dict[str, Any]]:
        # Stage 1: 先跑一次原始代码沙箱测试，展示漏洞是如何被红队用例击穿的
        yield {"event": "stage", "data": {"stage": "pre_test", "title": "🧪 Stage 1: 运行沙箱红队测试（验证原始代码缺陷）"}}
        initial_test = await asyncio.to_thread(run_sandbox_unittest, buggy_code, test_code)
        yield {"event": "test_report", "data": {"phase": "before_fix", **initial_test}}

        # Stage 2: 并发启动 Security Agent 与 Performance Agent 联合会诊
        yield {"event": "stage", "data": {"stage": "parallel_audit", "title": "🕵️+⚡ Stage 2: 安全专家与架构专家并发代码会诊 (asyncio.gather)"}}
        sec_task = self.client.chat(
            messages=[
                {"role": "system", "content": SECURITY_PROMPT},
                {"role": "user", "content": f"待审计代码：\n```python\n{buggy_code}\n```"},
            ],
            temperature=0.2,
        )
        perf_task = self.client.chat(
            messages=[
                {"role": "system", "content": PERF_PROMPT},
                {"role": "user", "content": f"待审计代码：\n```python\n{buggy_code}\n```"},
            ],
            temperature=0.2,
        )
        sec_resp, perf_resp = await asyncio.gather(sec_task, perf_task)
        yield {
            "event": "audit_done",
            "data": {
                "security_report": sec_resp.content,
                "perf_report": perf_resp.content,
                "model": sec_resp.model_used,
            },
        }

        # Stage 3: Fixer Agent 自动生成修复补丁 + 沙箱回归验证闭环（最多重试 3 次）
        current_code = buggy_code
        last_test_output = initial_test["output"]

        for attempt in range(1, 4):
            yield {
                "event": "stage",
                "data": {"stage": "fixing", "title": f"🛠️ Stage 3 (第 {attempt} 轮): 首席修复 Agent 生成安全补丁并执行回归单测"},
            }
            fixer_input = (
                f"【原始代码】\n```python\n{current_code}\n```\n\n"
                f"【安全专家报告】\n{sec_resp.content}\n\n"
                f"【架构可靠性专家报告】\n{perf_resp.content}\n\n"
                f"【单元测试套件】\n```python\n{test_code}\n```\n\n"
                f"【上次测试失败日志】\n{last_test_output}"
            )
            fix_resp = await self.client.chat(
                messages=[
                    {"role": "system", "content": FIXER_PROMPT},
                    {"role": "user", "content": fixer_input},
                ],
                temperature=0.1,
            )
            candidate_code = extract_python_code(fix_resp.content)
            verify_res = await asyncio.to_thread(run_sandbox_unittest, candidate_code, test_code)

            diff_text = "".join(
                difflib.unified_diff(
                    buggy_code.splitlines(keepends=True),
                    candidate_code.splitlines(keepends=True),
                    fromfile="before_buggy.py",
                    tofile="after_fixed.py",
                )
            )

            yield {
                "event": "fix_attempt",
                "data": {
                    "attempt": attempt,
                    "fixed_code": candidate_code,
                    "diff": diff_text,
                    "passed": verify_res["passed"],
                    "test_output": verify_res["output"],
                    "model": fix_resp.model_used,
                },
            }

            if verify_res["passed"]:
                yield {
                    "event": "done",
                    "data": {
                        "success": True,
                        "attempts": attempt,
                        "model": fix_resp.model_used,
                    },
                }
                return

            current_code = candidate_code
            last_test_output = verify_res["output"]

        yield {"event": "done", "data": {"success": False, "attempts": 3, "model": self.client.active_model}}


# ======================== 4. CodeHelm 多智能体流水线控制台 UI ========================

HELM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>CodeHelm · 多智能体代码审计与自动修复流水线</title>
<style>
  :root {
    --bg: #090c14; --panel: #121826; --panel2: #1a2234; --border: #2c3854;
    --blue: #3b82f6; --green: #10b981; --red: #ef4444; --amber: #f59e0b;
    --text: #e5e7eb; --muted: #9ca3af;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); }
  header { padding: 14px 26px; border-bottom: 1px solid var(--border); background: #0d121f; display: flex; justify-content: space-between; align-items: center; }
  .pill { padding: 3px 10px; border-radius: 99px; font-size: 12px; background: rgba(59,130,246,0.18); color: #93c5fd; border: 1px solid rgba(59,130,246,0.4); }
  .wrap { max-width: 1460px; margin: 0 auto; padding: 18px 24px; display: grid; grid-template-columns: 1fr 1.15fr; gap: 18px; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px; margin-bottom: 16px; }
  h3 { margin: 0 0 10px; font-size: 14px; color: #93c5fd; }
  textarea {
    width: 100%; font-family: "SFMono-Regular", Consolas, monospace; font-size: 12px;
    background: #080b12; color: #d1fae5; border: 1px solid var(--border); border-radius: 8px; padding: 10px;
  }
  .tab-btn {
    padding: 8px 12px; margin-right: 8px; margin-bottom: 10px; border-radius: 8px;
    border: 1px solid var(--border); background: var(--panel2); color: var(--text); cursor: pointer; font-size: 12px;
  }
  .tab-btn:hover { border-color: var(--blue); }
  .run-btn {
    width: 100%; padding: 12px; border: none; border-radius: 10px; cursor: pointer;
    background: linear-gradient(135deg, #2563eb, #10b981); color: #fff; font-weight: 700; font-size: 14px;
  }
  .agent-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .agent-box { background: var(--panel2); border: 1px solid var(--border); border-radius: 10px; padding: 12px; font-size: 13px; white-space: pre-wrap; line-height: 1.6; }
  pre {
    margin: 0; padding: 12px; background: #070a10; border-radius: 8px; border: 1px solid var(--border);
    font-size: 12px; overflow-x: auto; white-space: pre-wrap;
  }
  .diff-add { color: #34d399; }
  .diff-del { color: #f87171; }
  .status-banner { padding: 10px 14px; border-radius: 8px; margin-bottom: 12px; font-size: 13px; font-weight: 600; background: var(--panel2); border-left: 4px solid var(--blue); }
</style>
</head>
<body>
<header>
  <div style="font-weight:700;font-size:17px;">🛡️ CodeHelm 多智能体 PR 审查与自动修复流水线 <span class="pill" id="modelPill">deepseek-flash</span></div>
  <div style="font-size:12px;color:var(--muted)">Security + Perf 双专家并发会诊 · 自动生成补丁 · 沙箱真跑 unittest 闭环</div>
</header>

<div class="wrap">
  <div>
    <div class="card">
      <h3>🎯 选择线上事故代码靶场（也可直接编辑下方代码自定义闯关）</h3>
      <button class="tab-btn" onclick="loadChallenge('flash_sale')">🔥 靶场 1：秒杀下单漏洞（SQL注入 + 负数刷钱 + 超卖）</button>
      <button class="tab-btn" onclick="loadChallenge('reconcile')">💸 靶场 2：财务对账引擎（默认参数污染 + 除零崩溃）</button>
      <div style="margin-top:6px;margin-bottom:6px;font-size:12px;color:var(--muted)">待审查修复的业务代码 (target_module.py)：</div>
      <textarea id="buggyInput" rows="16"></textarea>
      <div style="margin-top:10px;margin-bottom:6px;font-size:12px;color:var(--muted)">沙箱验收单元测试套件 (test_suite.py)：</div>
      <textarea id="testInput" rows="12" style="color:#bfdbfe"></textarea>
      <button class="run-btn" id="runBtn" style="margin-top:12px;" onclick="startPipeline()">🚀 启动 Multi-Agent 并发审计与自动修复流水线</button>
    </div>
  </div>

  <div>
    <div class="status-banner" id="stageBanner">等待启动流水线...</div>

    <div class="card">
      <h3>🧪 沙箱红队单测对比（修复前 vs 修复后）</h3>
      <div class="agent-grid">
        <div>
          <div style="font-size:12px;color:#fca5a5;margin-bottom:6px;">❌ 修复前原始代码测试结果：</div>
          <pre id="preTestBox" style="color:#fca5a5">尚未运行</pre>
        </div>
        <div>
          <div style="font-size:12px;color:#6ee7b7;margin-bottom:6px;">✅ 修复后回归验证结果：</div>
          <pre id="postTestBox" style="color:#6ee7b7">等待 Fixer Agent 修复...</pre>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>🕵️ + ⚡ 双智能体并发会诊报告（asyncio.gather 并行执行）</h3>
      <div class="agent-grid">
        <div class="agent-box"><b style="color:#f87171">🕵️ Security Agent（安全审计员）</b><hr style="border-color:var(--border)"><div id="secBox">等待审计...</div></div>
        <div class="agent-box"><b style="color:#fbbf24">⚡ Performance Agent（架构可靠性专家）</b><hr style="border-color:var(--border)"><div id="perfBox">等待审计...</div></div>
      </div>
    </div>

    <div class="card">
      <h3>🔀 自动生成的 Git Unified Diff 补丁对比</h3>
      <pre id="diffBox">等待生成补丁...</pre>
    </div>
  </div>
</div>

<script>
let challenges = {};
async function init() {
  const res = await fetch('/api/challenges');
  const d = await res.json();
  challenges = d.challenges;
  document.getElementById('modelPill').textContent = 'Model: ' + d.model;
  loadChallenge('flash_sale');
}
init();

function loadChallenge(key) {
  const c = challenges[key];
  if (!c) return;
  document.getElementById('buggyInput').value = c.buggy_code;
  document.getElementById('testInput').value = c.test_code;
}

function esc(s){return String(s).replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));}

function renderDiff(diffStr) {
  return diffStr.split('\n').map(line => {
    if (line.startsWith('+') && !line.startsWith('+++')) return `<span class="diff-add">${esc(line)}</span>`;
    if (line.startsWith('-') && !line.startsWith('---')) return `<span class="diff-del">${esc(line)}</span>`;
    return esc(line);
  }).join('\n');
}

async function startPipeline() {
  const btn = document.getElementById('runBtn');
  btn.disabled = true; btn.textContent = '⏳ 多智能体流水线运行中...';
  document.getElementById('preTestBox').textContent = '正在沙箱中执行红队单测...';
  document.getElementById('postTestBox').textContent = '等待生成补丁...';
  document.getElementById('secBox').textContent = '🕵️ 正在扫描安全漏洞...';
  document.getElementById('perfBox').textContent = '⚡ 正在分析可靠性与性能缺陷...';
  document.getElementById('diffBox').textContent = '';

  try {
    const resp = await fetch('/api/run_pipeline', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        buggy_code: document.getElementById('buggyInput').value,
        test_code: document.getElementById('testInput').value
      })
    });
    const reader = resp.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      buf += dec.decode(value, {stream: true});
      const parts = buf.split('\n\n');
      buf = parts.pop();
      for (const blk of parts) {
        let ev = 'message', dt = '{}';
        for (const l of blk.split('\n')) {
          if (l.startsWith('event:')) ev = l.slice(6).trim();
          if (l.startsWith('data:')) dt = l.slice(5).trim();
        }
        handleEvt(ev, JSON.parse(dt));
      }
    }
  } finally {
    btn.disabled = false; btn.textContent = '🚀 启动 Multi-Agent 并发审计与自动修复流水线';
  }
}

function handleEvt(ev, d) {
  const banner = document.getElementById('stageBanner');
  if (ev === 'stage') {
    banner.textContent = d.title;
  } else if (ev === 'test_report' && d.phase === 'before_fix') {
    document.getElementById('preTestBox').textContent = d.output;
  } else if (ev === 'audit_done') {
    document.getElementById('secBox').textContent = d.security_report;
    document.getElementById('perfBox').textContent = d.perf_report;
    if (d.model) document.getElementById('modelPill').textContent = 'Model: ' + d.model;
  } else if (ev === 'fix_attempt') {
    document.getElementById('postTestBox').textContent = d.test_output;
    document.getElementById('diffBox').innerHTML = renderDiff(d.diff || '无差异');
  } else if (ev === 'done') {
    banner.textContent = d.success
      ? `🎉 流水线成功闭环！经过 ${d.attempts} 轮自动修复，全部沙箱单元测试 100% 通过！`
      : `⚠️ 已达最大重试轮数 (${d.attempts})，请人工介入复核。`;
  } else if (ev === 'error') {
    banner.textContent = '❌ 流水线异常: ' + d.message;
  }
}
</script>
</body>
</html>
"""


def build_web_app(use_mock: bool = False) -> MiniApp:
    orch = CodeHelmOrchestrator(use_mock=use_mock)
    app = MiniApp("CodeHelm 多智能体代码审计与自动修复流水线")
    app.set_html(HELM_HTML)

    @app.get("/api/challenges")
    async def get_challenges(_: Dict[str, Any]) -> Dict[str, Any]:
        return {"model": orch.client.active_model, "challenges": CHALLENGES}

    @app.sse("/api/run_pipeline", method="POST")
    async def run_pipe(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        buggy = str(payload.get("buggy_code") or CHALLENGES["flash_sale"]["buggy_code"])
        tests = str(payload.get("test_code") or CHALLENGES["flash_sale"]["test_code"])
        async for evt in orch.run_pipeline(buggy, tests):
            yield evt

    return app


async def run_cli_demo(use_mock: bool = False) -> None:
    orch = CodeHelmOrchestrator(use_mock=use_mock)
    ch = CHALLENGES["flash_sale"]
    print("=" * 72)
    print(f"🛡️  CodeHelm 多智能体并发审查与自愈修复流水线 | 模型: {orch.client.active_model}")
    print(f"🎯 当前挑战: {ch['name']}")
    print("=" * 72)

    async for evt in orch.run_pipeline(ch["buggy_code"], ch["test_code"]):
        et, d = evt["event"], evt["data"]
        if et == "stage":
            print(f"\n👉 {d['title']}")
        elif et == "test_report":
            status = "PASS" if d["passed"] else "FAILED (成功复现原始漏洞!)"
            print(f"   [原始代码测试状态]: {status}")
        elif et == "audit_done":
            print("\n🕵️ [Security Agent 报告]:\n" + d["security_report"])
            print("\n⚡ [Performance Agent 报告]:\n" + d["perf_report"])
        elif et == "fix_attempt":
            status = "✅ 100% PASS" if d["passed"] else "❌ 仍有失败用例，准备重试"
            print(f"   [第 {d['attempt']} 轮修复沙箱验证]: {status}")
            print("   [Git Diff 补丁摘要]:")
            for line in d["diff"].splitlines()[:18]:
                print("     " + line)
        elif et == "done":
            print(f"\n🎉 流水线执行完毕: success={d['success']}, 共迭代 {d['attempts']} 轮 (模型: {d['model']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CodeHelm - Multi-Agent PR Guardian")
    parser.add_argument("--cli", action="store_true", help="在终端运行全流程演示")
    parser.add_argument("--mock", action="store_true", help="离线模拟模式")
    parser.add_argument("--port", type=int, default=8003, help="Web 端口 (默认 8003)")
    args = parser.parse_args()

    if args.cli:
        asyncio.run(run_cli_demo(use_mock=args.mock))
    else:
        web_app = build_web_app(use_mock=args.mock)
        asyncio.run(web_app.serve(port=args.port))
