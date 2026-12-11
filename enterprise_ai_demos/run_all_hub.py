"""
企业级 AI 应用实战演练场 —— 一键后端总控门户（前后端分离版）
=================================================================
运行命令：
  # 1) 一键启动总控门户(8000) + 三个子项目的 Python 后端 API/SSE 服务(8001~8003)
  python3 enterprise_ai_demos/run_all_hub.py

  # 2) 一键同时拉起全部后端(8000~8003) + 全部 React 前端开发服务器(8881~8883)
  python3 enterprise_ai_demos/run_all_hub.py --with-fe

端口映射一览：
  - 总控导航门户 : http://127.0.0.1:8000
  - 项目一 BI    : 后端 API http://127.0.0.1:8001  |  React 前端 http://localhost:8881
  - 项目二 RAG   : 后端 API http://127.0.0.1:8002  |  React 前端 http://localhost:8882
  - 项目三 多Agent: 后端 API http://127.0.0.1:8003  |  React 前端 http://localhost:8883
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from common import DeepSeekClient, MiniApp  # noqa: E402


def _load_module(name: str, filepath: Path):
    """按绝对路径动态加载各子项目 backend/app.py 模块，避免包名以数字开头无法常规 import"""
    spec = importlib.util.spec_from_file_location(name, str(filepath))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PORTAL_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>Enterprise AI Demos · 前后端分离总控导航门户</title>
<style>
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    background: radial-gradient(circle at top, #1e1b4b, #090d16 60%); color: #f3f4f6; min-height: 100vh;
  }
  .wrap { max-width: 1160px; margin: 0 auto; padding: 52px 24px; }
  h1 { font-size: 29px; margin: 0 0 10px; }
  .sub { color: #9ca3af; font-size: 14.5px; margin-bottom: 34px; line-height: 1.65; }
  .cards { display: grid; grid-template-columns: repeat(2, 1fr); gap: 22px; }
  .card {
    background: rgba(17, 24, 39, 0.92); border: 1px solid #374151; border-radius: 16px;
    padding: 24px; display: flex; flex-direction: column; justify-content: space-between;
    transition: 0.2s;
  }
  .card:hover { transform: translateY(-4px); border-color: #60a5fa; }
  .tag { display: inline-block; font-size: 12px; padding: 3px 10px; border-radius: 99px; background: rgba(96,165,250,0.15); color: #93c5fd; margin-bottom: 12px; }
  h2 { font-size: 19px; margin: 0 0 10px; }
  p { color: #cbd5e1; font-size: 13.5px; line-height: 1.65; }
  ul { padding-left: 18px; color: #9ca3af; font-size: 12.5px; line-height: 1.7; }
  .btn-group { margin-top: 18px; display: flex; flex-direction: column; gap: 8px; }
  a.btn {
    display: block; text-align: center; text-decoration: none;
    padding: 11px; border-radius: 10px; font-weight: 600; font-size: 13.5px; color: #fff;
    background: linear-gradient(135deg, #3b82f6, #06b6d4);
  }
  a.sub-btn {
    display: block; text-align: center; text-decoration: none;
    padding: 7px; border-radius: 8px; font-size: 12px; color: #9ca3af;
    border: 1px solid #374151; background: #111827;
  }
  code { background: #111827; color: #67e8f9; padding: 2px 6px; border-radius: 4px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>🚀 企业级 AI 应用全栈实战演练场（前后端分离版）</h1>
  <div class="sub">
    后端：Python 零依赖异步 HTTP + SSE 流式服务（<code>8001~8003</code>，自动读取根目录 <code>.env</code>）<br/>
    前端：基于 <code>kevinzzz-cli (react-ts-vite)</code> 脚手架独立构建（<code>8881~8883</code>，React 18 + TS + Redux Toolkit + SCSS）
  </div>
  <div class="cards">
    <div class="card">
      <div>
        <span class="tag">FE :8881 · BE :8001</span>
        <h2>📊 DataPulse 对话式 BI</h2>
        <p>自然语言直接查询 4 张关联电商经营表，自动绘制折线图、柱状图、环形图并流式输出商业归因洞察。</p>
        <ul>
          <li>SQLite <code>mode=ro</code> 物理级只读沙箱 + 高危 SQL 拦截</li>
          <li>SQL 报错自动回传模型 Self-Correction 自愈重写</li>
          <li>支持图表形态切换、CSV 导出与 Redux 历史记录</li>
        </ul>
      </div>
      <div class="btn-group">
        <a class="btn" href="http://localhost:8881" target="_blank">打开 React 前端看板 (:8881) ↗</a>
        <a class="sub-btn" href="http://127.0.0.1:8001" target="_blank">查看后端 API 状态 (:8001)</a>
      </div>
    </div>

    <div class="card">
      <div>
        <span class="tag">FE :8882 · BE :8002</span>
        <h2>🎧 OpsMind 智能工单客服</h2>
        <p>把“检索公司制度”与“查订单、算差价、自动落库建工单”彻底打通的企业级客户成功工作台。</p>
        <ul>
          <li>BM25 + 字符 N-gram 向量 RRF 融合检索</li>
          <li>点击回复中 <code>[SOP#]</code> 角标自动高亮定位原文</li>
          <li>支持在线热更新 SOP 文档秒级入库生效</li>
        </ul>
      </div>
      <div class="btn-group">
        <a class="btn" href="http://localhost:8882" target="_blank" style="background:linear-gradient(135deg,#8b5cf6,#06b6d4)">打开 React 客服工作台 (:8882) ↗</a>
        <a class="sub-btn" href="http://127.0.0.1:8002" target="_blank">查看后端 API 状态 (:8002)</a>
      </div>
    </div>

    <div class="card">
      <div>
        <span class="tag">FE :8883 · BE :8003</span>
        <h2>🛡️ CodeHelm 代码审计自愈</h2>
        <p>复刻 Copilot Workspace / Devin 核心闭环：多专家并发找漏洞 → 自动改代码 → 沙箱跑单测验收。</p>
        <ul>
          <li>Security + Perf 双专家 <code>asyncio.gather</code> 并发会诊</li>
          <li>隔离沙箱真跑 <code>unittest</code> 多轮自愈直至 100% PASS</li>
          <li>Git Unified Diff 高亮与一键采纳安全补丁</li>
        </ul>
      </div>
      <div class="btn-group">
        <a class="btn" href="http://localhost:8883" target="_blank" style="background:linear-gradient(135deg,#2563eb,#10b981)">打开 React 流水线控制台 (:8883) ↗</a>
        <a class="sub-btn" href="http://127.0.0.1:8003" target="_blank">查看后端 API 状态 (:8003)</a>
      </div>
    </div>

    <div class="card">
      <div>
        <span class="tag">FE :8884 · BE :8004</span>
        <h2>🌐 NexusFlow · MCP 多智能体中枢</h2>
        <p>装饰器工具注册表 + 真实 <code>stdio JSON-RPC 2.0</code> MCP 子进程 + Supervisor 调度 3 大最小权限专职 Agent。</p>
        <ul>
          <li>支持在线热插拔开关 MCP Server（零 <code>if/elif</code> 路由）</li>
          <li>ERP 只读分析图表 + Hybrid RAG 溯源 + 多轮会话记忆</li>
          <li>Human-in-the-Loop 高危调拨/赔付人工审批落库闭环</li>
        </ul>
      </div>
      <div class="btn-group">
        <a class="btn" href="http://localhost:8884" target="_blank" style="background:linear-gradient(135deg,#6366f1,#22d3ee)">打开 React 协同指挥台 (:8884) ↗</a>
        <a class="sub-btn" href="http://127.0.0.1:8004" target="_blank">查看后端 API 状态 (:8004)</a>
      </div>
    </div>
  </div>
</div>
</body>
</html>
"""


def _spawn_frontends() -> List[subprocess.Popen]:
    """可选辅助：一键在后台拉起三个项目的 Vite 开发服务器"""
    pkg_mgr = shutil.which("pnpm") or shutil.which("npm")
    if not pkg_mgr:
        print("⚠️ 未检测到 pnpm / npm，跳过自动拉起前端，请手动进入各项目 frontend 目录运行 pnpm dev。")
        return []

    fe_dirs = [
        ROOT / "01_nl2sql_bi_copilot" / "frontend",
        ROOT / "02_hybrid_rag_ops_desk" / "frontend",
        ROOT / "03_multi_agent_pr_guardian" / "frontend",
        ROOT / "04_mcp_multi_agent_nexus" / "frontend",
    ]
    procs: List[subprocess.Popen] = []
    cmd = [pkg_mgr, "run", "dev"]
    for d in fe_dirs:
        procs.append(subprocess.Popen(cmd, cwd=str(d)))
    return procs


async def main(use_mock: bool = False, with_fe: bool = False) -> None:
    m1 = _load_module("bi_app", ROOT / "01_nl2sql_bi_copilot" / "backend" / "app.py")
    m2 = _load_module("ops_app", ROOT / "02_hybrid_rag_ops_desk" / "backend" / "app.py")
    m3 = _load_module("helm_app", ROOT / "03_multi_agent_pr_guardian" / "backend" / "app.py")
    m4 = _load_module("nexus_app", ROOT / "04_mcp_multi_agent_nexus" / "backend" / "app.py")

    portal = MiniApp("Enterprise AI 总控门户")
    portal.set_html(PORTAL_HTML)

    app1 = m1.build_web_app(use_mock=use_mock)
    app2 = m2.build_web_app(use_mock=use_mock)
    app3 = m3.build_web_app(use_mock=use_mock)
    app4 = m4.build_web_app(use_mock=use_mock)

    fe_procs = _spawn_frontends() if with_fe else []

    client_info = DeepSeekClient()
    print("=" * 78)
    print(f"🌟 企业级 AI 应用演练场（前后端分离版）后端已全部就绪！(模型: {client_info.model})")
    print("   🏠 总控导航门户 : http://127.0.0.1:8000")
    print("   📊 项目1 ChatBI : 后端 API http://127.0.0.1:8001 | 前端 http://localhost:8881")
    print("   🎧 项目2 RAG工单: 后端 API http://127.0.0.1:8002 | 前端 http://localhost:8882")
    print("   🛡️  项目3 多Agent: 后端 API http://127.0.0.1:8003 | 前端 http://localhost:8883")
    print("   🌐 项目4 MCP中枢: 后端 API http://127.0.0.1:8004 | 前端 http://localhost:8884")
    if not with_fe:
        print("   💡 提示：可加 `--with-fe` 参数一键同时启动 4 个 React 前端，或分别在 frontend 目录执行 `pnpm dev`")
    print("=" * 78)

    try:
        await asyncio.gather(
            portal.serve(port=8000),
            app1.serve(port=8001),
            app2.serve(port=8002),
            app3.serve(port=8003),
            app4.serve(port=8004),
        )
    finally:
        for p in fe_procs:
            p.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true", help="离线模拟模式（免 API Token 验证全链路）")
    parser.add_argument("--with-fe", action="store_true", help="同时拉起 3 个项目的 Vite React 前端开发服务器")
    args = parser.parse_args()
    asyncio.run(main(use_mock=args.mock, with_fe=args.with_fe))
