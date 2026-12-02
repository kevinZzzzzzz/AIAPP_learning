"""
企业级 AI 应用实战演练场 —— 一键总控门户（同时启动 3 大项目）
=================================================================
运行命令：
  python3 enterprise_ai_demos/run_all_hub.py

启动后浏览器访问总控台：
  👉 http://127.0.0.1:8000
  - http://127.0.0.1:8001  DataPulse ChatBI 对话式商业智能看板
  - http://127.0.0.1:8002  OpsMind 混合检索 RAG 智能工单工作台
  - http://127.0.0.1:8003  CodeHelm 多智能体代码审计与自动修复流水线
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from common import DeepSeekClient, MiniApp  # noqa: E402


def _load_module(name: str, filepath: Path):
    spec = importlib.util.spec_from_file_location(name, str(filepath))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PORTAL_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>Enterprise AI Demos · 企业级 AI 应用总控台</title>
<style>
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    background: radial-gradient(circle at top, #1e1b4b, #090d16 60%); color: #f3f4f6; min-height: 100vh;
  }
  .wrap { max-width: 1120px; margin: 0 auto; padding: 56px 24px; }
  h1 { font-size: 30px; margin: 0 0 10px; }
  .sub { color: #9ca3af; font-size: 15px; margin-bottom: 36px; }
  .cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 22px; }
  .card {
    background: rgba(17, 24, 39, 0.9); border: 1px solid #374151; border-radius: 16px;
    padding: 24px; display: flex; flex-direction: column; justify-content: space-between;
    transition: 0.2s;
  }
  .card:hover { transform: translateY(-4px); border-color: #60a5fa; }
  .tag { display: inline-block; font-size: 12px; padding: 3px 10px; border-radius: 99px; background: rgba(96,165,250,0.15); color: #93c5fd; margin-bottom: 12px; }
  h2 { font-size: 19px; margin: 0 0 10px; }
  p { color: #cbd5e1; font-size: 13.5px; line-height: 1.65; }
  ul { padding-left: 18px; color: #9ca3af; font-size: 12.5px; line-height: 1.7; }
  a.btn {
    margin-top: 18px; display: block; text-align: center; text-decoration: none;
    padding: 11px; border-radius: 10px; font-weight: 600; color: #fff;
    background: linear-gradient(135deg, #3b82f6, #06b6d4);
  }
</style>
</head>
<body>
<div class="wrap">
  <h1>🚀 企业级 AI 应用全栈实战演练场</h1>
  <div class="sub">已自动挂载根目录 <code>.env</code> 配置（默认模型：<code>deepseek-flash</code>，具备智能网关自适应容错与零外部依赖 SSE 引擎）</div>
  <div class="cards">
    <div class="card">
      <div>
        <span class="tag">Port 8001 · Text-to-SQL + Generative UI</span>
        <h2>📊 DataPulse 对话式 BI</h2>
        <p>自然语言直接查询 4 张关联电商经营表，自动绘制折线图、柱状图、环形图并流式输出商业归因洞察。</p>
        <ul>
          <li>SQLite `mode=ro` 物理级只读沙箱 + 高危 SQL 拦截护栏</li>
          <li>SQL 报错自动回传模型 Self-Correction 自愈重写</li>
          <li>内置红队删表诱导测试按钮</li>
        </ul>
      </div>
      <a class="btn" href="http://127.0.0.1:8001" target="_blank">打开 DataPulse 看板 ↗</a>
    </div>

    <div class="card">
      <div>
        <span class="tag">Port 8002 · Hybrid-RAG + Action Agent</span>
        <h2>🎧 OpsMind 智能工单客服</h2>
        <p>把“检索公司制度”与“查订单、算差价、自动落库建工单”彻底打通的企业级客户成功工作台。</p>
        <ul>
          <li>纯 Python 实现 BM25 + 字符 N-gram 向量 RRF 融合检索（完美适配无 Embedding 接口的 DeepSeek）</li>
          <li>支持在线热更新 SOP 文档秒级入库</li>
          <li>自动识别 VIP 黑金 30 天隐藏价保并创建 P0 工单</li>
        </ul>
      </div>
      <a class="btn" href="http://127.0.0.1:8002" target="_blank" style="background:linear-gradient(135deg,#8b5cf6,#06b6d4)">打开 OpsMind 工作台 ↗</a>
    </div>

    <div class="card">
      <div>
        <span class="tag">Port 8003 · Multi-Agent + Sandbox CI</span>
        <h2>🛡️ CodeHelm 代码审计自愈</h2>
        <p>复刻 Copilot Workspace / Devin 核心闭环：多专家并发找漏洞 → 自动改代码 → 沙箱跑单测验收。</p>
        <ul>
          <li>Security + Performance 双 Agent `asyncio.gather` 并发会诊</li>
          <li>隔离沙箱真跑 `unittest`（含 SQL 注入与负数刷钱红队攻击）</li>
          <li>未通过测试自动回传 Traceback 多轮迭代直至 100% PASS</li>
        </ul>
      </div>
      <a class="btn" href="http://127.0.0.1:8003" target="_blank" style="background:linear-gradient(135deg,#2563eb,#10b981)">打开 CodeHelm 流水线 ↗</a>
    </div>
  </div>
</div>
</body>
</html>
"""


async def main(use_mock: bool = False) -> None:
    m1 = _load_module("bi_app", ROOT / "01_nl2sql_bi_copilot" / "app.py")
    m2 = _load_module("ops_app", ROOT / "02_hybrid_rag_ops_desk" / "app.py")
    m3 = _load_module("helm_app", ROOT / "03_multi_agent_pr_guardian" / "app.py")

    portal = MiniApp("Enterprise AI 总控门户")
    portal.set_html(PORTAL_HTML)

    app1 = m1.build_web_app(use_mock=use_mock)
    app2 = m2.build_web_app(use_mock=use_mock)
    app3 = m3.build_web_app(use_mock=use_mock)

    client_info = DeepSeekClient()
    print("=" * 72)
    print(f"🌟 企业级 AI 应用演练场已全部就绪！(当前配置模型: {client_info.model})")
    print("   🏠 总控导航门户 : http://127.0.0.1:8000")
    print("   📊 项目1 ChatBI : http://127.0.0.1:8001")
    print("   🎧 项目2 RAG工单: http://127.0.0.1:8002")
    print("   🛡️  项目3 多Agent: http://127.0.0.1:8003")
    print("=" * 72)

    await asyncio.gather(
        portal.serve(port=8000),
        app1.serve(port=8001),
        app2.serve(port=8002),
        app3.serve(port=8003),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true", help="离线模拟模式")
    args = parser.parse_args()
    asyncio.run(main(use_mock=args.mock))
