import React, { useEffect, useRef, useState } from 'react';
import api from '@/api';
import { useDispatch, useSelector } from '@/store';
import { addHistory, clearHistory, setActiveModel, setCounts, setMemoryTurns } from '@/store/slice';
import type {
  AgentLiveState,
  AgentProfileInfo,
  ChartSpec,
  ChartType,
  HitlApprovalItem,
  MCPServerInfo,
  RagHitItem,
  SopDocItem,
  TelemetryTraceItem,
} from '@/type/common';
import ChartCanvas from './components/ChartCanvas';
import MarkdownWithCitations from './components/MarkdownWithCitations';
import styles from './index.module.scss';

const PRESET_SCENARIOS = [
  {
    label: '🌐 全链路三专职 Agent 并发会诊（查数 + RAG 制度 + stdio 子进程审批）',
    question: '全面诊断深圳区域订单履约延迟与仓库安全库存缺口，检索公司SOP合规标准并生成跨仓紧急调拨审批单',
  },
  {
    label: '⛈️ 暴雨物流 SLA 预警 + VIP 赔付代金券 HITL 审批',
    question: '核查深圳分拨中心实时天气与物流延误风险，按极端天气SOP标准提交VIP客户赔付代金券审批提案',
  },
  {
    label: '📈 单专家最小路由：仅唤醒 DataAnalyst 分析月度营收趋势',
    question: '统计2026年6月到11月全网已完成订单的月度营收增长趋势',
  },
  {
    label: '📚 合规问答：仅唤醒 KnowledgeRAG 核查 AI 最小权限红线',
    question: '公司的 MCP 插件权限最小化红线和大客户流失预警制度是怎么规定的？',
  },
];

const Home: React.FC = () => {
  const dispatch = useDispatch();
  const { sessionId, counts, history } = useSelector((state) => state.nexus);

  const [question, setQuestion] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [statusText, setStatusText] = useState<string>('');
  const [connError, setConnError] = useState<string>('');

  const [mcpServers, setMcpServers] = useState<MCPServerInfo[]>([]);
  const [agents, setAgents] = useState<AgentProfileInfo[]>([]);
  const [agentStates, setAgentStates] = useState<Record<string, AgentLiveState>>({});
  const [planReasoning, setPlanReasoning] = useState<string>('');

  const [traces, setTraces] = useState<TelemetryTraceItem[]>([]);
  const [chartSpec, setChartSpec] = useState<ChartSpec | null>(null);
  const [overrideChartType, setOverrideChartType] = useState<ChartType | null>(null);
  const [sqlRows, setSqlRows] = useState<Record<string, string | number | null>[]>([]);
  const [lastSql, setLastSql] = useState<string>('');

  const [ragHits, setRagHits] = useState<RagHitItem[]>([]);
  const [highlightedDocId, setHighlightedDocId] = useState<string>('');
  const [sops, setSops] = useState<SopDocItem[]>([]);
  const [showIngestForm, setShowIngestForm] = useState<boolean>(false);
  const [newSopTitle, setNewSopTitle] = useState<string>('');
  const [newSopContent, setNewSopContent] = useState<string>('');

  const [approvals, setApprovals] = useState<HitlApprovalItem[]>([]);
  const [hitlBanner, setHitlBanner] = useState<string>('');
  const [reportMd, setReportMd] = useState<string>('');

  const abortRef = useRef<AbortController | null>(null);

  const refreshMeta = () => {
    api
      .getMeta()
      .then((res) => {
        setConnError('');
        dispatch(setActiveModel(res.model));
        dispatch(setCounts(res.counts));
        setMcpServers(res.mcp_servers || []);
        setAgents(res.agents || []);
        setApprovals(res.approvals || []);
        setSops(res.sops || []);
      })
      .catch(() => {
        setConnError('尚未检测到后端服务，请先运行 python 04_mcp_multi_agent_nexus/backend/app.py (端口 8004)');
      });
  };

  useEffect(() => {
    refreshMeta();
  }, []);

  /** 热插拔开关任意 MCP Server */
  const handleToggleMcp = async (serverId: string, nextEnabled: boolean) => {
    try {
      const res = await api.toggleMcpServer(serverId, nextEnabled);
      if (res.ok) {
        setMcpServers(res.mcp_servers);
      }
    } catch (err: any) {
      setConnError(`切换 MCP 状态失败: ${err.message}`);
    }
  };

  /** Human-in-the-Loop 人工批准或驳回高危提案 */
  const handleHitlDecision = async (actionId: string, decision: 'APPROVED' | 'REJECTED') => {
    try {
      const res = await api.decideHitl(actionId, decision);
      if (res.ok) {
        setApprovals(res.approvals || []);
        setHitlBanner(res.effect);
        refreshMeta();
      }
    } catch (err: any) {
      setConnError(`审批操作失败: ${err.message}`);
    }
  };

  /** 在线热入库新 SOP 制度 */
  const handleIngestSop = async () => {
    if (!newSopTitle.trim() || !newSopContent.trim()) return;
    const res = await api.ingestKnowledge(newSopTitle, '在线新增SOP', newSopContent);
    if (res.ok && res.sops) {
      setSops(res.sops);
      setNewSopTitle('');
      setNewSopContent('');
      setShowIngestForm(false);
      refreshMeta();
    }
  };

  /** 发起多专职 Agent 协同流式对话 */
  const runWorkflow = async (presetQ?: string) => {
    const targetQ = (presetQ ?? question).trim();
    if (!targetQ || loading) return;
    if (presetQ !== undefined) setQuestion(presetQ);

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setConnError('');
    setHitlBanner('');
    setStatusText('正在唤醒 Supervisor 总控路由...');
    setPlanReasoning('');
    setTraces([]);
    setReportMd('');
    setHighlightedDocId('');
    setOverrideChartType(null);
    setAgentStates({});

    let activeAgentsList: string[] = [];

    await api.chatStream(
      targetQ,
      sessionId,
      {
        onEvent(event, data) {
          switch (event) {
            case 'status':
              setStatusText(data.message || '协同执行中...');
              break;

            case 'plan': {
              setPlanReasoning(data.reasoning || '');
              const assignedIds = (data.assignments || []).map((a: any) => a.agent_id);
              activeAgentsList = assignedIds;
              setTraces((prev) => [
                ...prev,
                {
                  id: `plan-${Date.now()}`,
                  kind: 'plan',
                  title: `🧭 Supervisor 路由决策：唤醒 ${assignedIds.join(' + ')}`,
                  detail: data.reasoning,
                },
              ]);
              break;
            }

            case 'agent_start':
              setAgentStates((prev) => ({
                ...prev,
                [data.agent_id]: {
                  status: 'running',
                  task: data.task,
                  scopedTools: data.scoped_tools || [],
                },
              }));
              break;

            case 'tool_call':
              setTraces((prev) => [
                ...prev,
                {
                  id: `tc-${Date.now()}-${prev.length}`,
                  kind: 'tool',
                  agentName: data.agent_name,
                  serverId: data.server_id,
                  transport: data.transport,
                  tool: data.tool,
                  title: `调用 MCP 工具 ${data.tool}`,
                  detail: JSON.stringify(data.args),
                },
              ]);
              break;

            case 'tool_error':
              setTraces((prev) => [
                ...prev,
                {
                  id: `err-${Date.now()}-${prev.length}`,
                  kind: 'error',
                  tool: data.tool,
                  title: `🛡️ 工具拦截 / 自愈触发 (${data.tool})`,
                  detail: data.error,
                },
              ]);
              break;

            case 'sql_result':
              setSqlRows(data.rows || []);
              setChartSpec(data.chart || null);
              setLastSql(data.sql || '');
              break;

            case 'rag_citations':
              setRagHits(data.hits || []);
              break;

            case 'hitl_proposal':
              refreshMeta();
              break;

            case 'agent_done':
              setAgentStates((prev) => ({
                ...prev,
                [data.agent_id]: {
                  ...(prev[data.agent_id] || { scopedTools: [] }),
                  status: data.status === 'disabled' ? 'disabled' : 'done',
                  summary: data.summary,
                },
              }));
              break;

            case 'token':
              setReportMd((prev) => prev + (data.text || ''));
              break;

            case 'done':
              if (data.model) dispatch(setActiveModel(data.model));
              if (typeof data.memory_turns === 'number') dispatch(setMemoryTurns(data.memory_turns));
              refreshMeta();
              dispatch(
                addHistory({
                  id: `${Date.now()}`,
                  question: targetQ,
                  agentsUsed: activeAgentsList,
                  timestamp: new Date().toLocaleTimeString('zh-CN', { hour12: false }),
                })
              );
              break;
          }
        },
        onError(err) {
          setConnError(`执行异常：${err.message}`);
          setLoading(false);
          setStatusText('');
        },
        onComplete() {
          setLoading(false);
          setStatusText('');
        },
      },
      controller.signal
    );
  };

  const handleStop = () => {
    abortRef.current?.abort();
    setLoading(false);
    setStatusText('已主动停止');
  };

  const pendingApprovals = approvals.filter((a) => a.status === 'PENDING');

  return (
    <div className={styles.wrapper}>
      {connError && <div className={styles.errorBanner}>⚠️ {connError}</div>}
      {hitlBanner && <div className={styles.okBanner}>✅ {hitlBanner}</div>}

      {/* 顶部核心资产概览 */}
      <div className={styles.kpiRow}>
        <div className={styles.kpiCard}>
          <span className={styles.kpiLabel}>已挂载 MCP Servers</span>
          <strong className={styles.kpiValue}>
            {mcpServers.filter((s) => s.enabled).length} / {mcpServers.length || 3}
          </strong>
          <span className={styles.kpiSub}>含真实 stdio 子进程通信</span>
        </div>
        <div className={styles.kpiCard}>
          <span className={styles.kpiLabel}>ERP 区域经营订单</span>
          <strong className={styles.kpiValue}>{counts.regional_orders}</strong>
          <span className={styles.kpiSub}>SQLite mode=ro 只读隔离</span>
        </div>
        <div className={styles.kpiCard}>
          <span className={styles.kpiLabel}>SOP 合规知识文档</span>
          <strong className={styles.kpiValue}>{sops.length || counts.sop_documents}</strong>
          <span className={styles.kpiSub}>BM25 + Bi-gram RRF 融合</span>
        </div>
        <div className={styles.kpiCard}>
          <span className={styles.kpiLabel}>HITL 待人工审批单</span>
          <strong className={styles.kpiValue} style={{ color: pendingApprovals.length ? '#f59e0b' : '#10b981' }}>
            {pendingApprovals.length}
          </strong>
          <span className={styles.kpiSub}>累计沉淀审批 {approvals.length} 笔</span>
        </div>
      </div>

      <div className={styles.mainGrid}>
        {/* ==================== 左栏：指挥输入 + MCP 热插拔中心 + 在线知识入库 ==================== */}
        <aside className={styles.leftCol}>
          <section className={styles.card}>
            <div className={styles.cardHeader}>
              <h3>🎯 高管多智能体协同指令</h3>
              <span className={styles.tip}>Ctrl/⌘ + Enter 发送</span>
            </div>
            <textarea
              className={styles.inputArea}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') runWorkflow();
              }}
              placeholder="输入跨领域复杂诉求，Supervisor 将按最小权限自动编排专职 Agent 并调用对应 MCP 工具..."
            />
            <div className={styles.btnRow}>
              <button className={styles.primaryBtn} disabled={loading || !question.trim()} onClick={() => runWorkflow()}>
                {loading ? `⏳ ${statusText}` : '🚀 启动多 Agent + MCP 协同'}
              </button>
              {loading && (
                <button className={styles.stopBtn} onClick={handleStop}>
                  ⏹ 停止
                </button>
              )}
            </div>

            <div className={styles.presetList}>
              <div className={styles.subTitle}>⚡ 主流企业级 AI 协同剧本（点击即跑）：</div>
              {PRESET_SCENARIOS.map((item, idx) => (
                <button
                  key={idx}
                  className={styles.presetBtn}
                  disabled={loading}
                  onClick={() => runWorkflow(item.question)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </section>

          {/* MCP 插件注册表与在线热插拔面板 */}
          <section className={styles.card}>
            <div className={styles.cardHeader}>
              <h3>🔌 MCP 插件总线（支持动态热插拔）</h3>
              <span className={styles.tip}>零 if/elif 字典路由</span>
            </div>
            <div className={styles.mcpList}>
              {mcpServers.map((srv) => (
                <div key={srv.server_id} className={`${styles.mcpItem} ${!srv.enabled ? styles.mcpDisabled : ''}`}>
                  <div className={styles.mcpTop}>
                    <div>
                      <div className={styles.mcpTitle}>{srv.title}</div>
                      <div className={styles.mcpMeta}>
                        <code>{srv.server_id}</code>
                        <span className={styles.transportBadge}>{srv.transport}</span>
                      </div>
                    </div>
                    <button
                      className={`${styles.toggleBtn} ${srv.enabled ? styles.toggleOn : styles.toggleOff}`}
                      onClick={() => handleToggleMcp(srv.server_id, !srv.enabled)}
                    >
                      {srv.enabled ? '已启用' : '已禁用'}
                    </button>
                  </div>
                  <p className={styles.mcpDesc}>{srv.description}</p>
                  <div className={styles.toolChips}>
                    {srv.tools.map((t) => (
                      <span key={t.name} className={styles.toolChip} title={t.description}>
                        🔧 {t.name}({t.parameters.join(', ')})
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* 在线 SOP 知识热更新 + 历史记录 */}
          <section className={styles.card}>
            <div className={styles.cardHeader}>
              <h3>📚 企业 SOP 知识库 ({sops.length} 篇)</h3>
              <button className={styles.ghostBtn} onClick={() => setShowIngestForm((v) => !v)}>
                {showIngestForm ? '收起' : '+ 热更新入库'}
              </button>
            </div>
            {showIngestForm && (
              <div className={styles.ingestBox}>
                <input
                  className={styles.textInput}
                  placeholder="新 SOP 标题（如：春节大促算力扩容审批规范）"
                  value={newSopTitle}
                  onChange={(e) => setNewSopTitle(e.target.value)}
                />
                <textarea
                  className={styles.smallArea}
                  placeholder="输入制度条款正文，入库后秒级重建 BM25 + 向量混合索引..."
                  value={newSopContent}
                  onChange={(e) => setNewSopContent(e.target.value)}
                />
                <button className={styles.primaryBtn} onClick={handleIngestSop}>
                  立即写入 SQLite 并重建 RAG 索引
                </button>
              </div>
            )}
            <div className={styles.sopMiniList}>
              {sops.map((d) => (
                <div key={d.doc_id} className={styles.sopMiniItem}>
                  <span className={styles.docBadge}>{d.doc_id}</span>
                  <span>{d.title}</span>
                </div>
              ))}
            </div>

            {history.length > 0 && (
              <div style={{ marginTop: 14 }}>
                <div className={styles.cardHeader}>
                  <span className={styles.subTitle}>🕒 最近协同历史</span>
                  <button className={styles.ghostBtn} onClick={() => dispatch(clearHistory())}>
                    清空
                  </button>
                </div>
                {history.slice(0, 4).map((h) => (
                  <div key={h.id} className={styles.histItem} onClick={() => runWorkflow(h.question)}>
                    <div className={styles.histQ}>{h.question}</div>
                    <div className={styles.histMeta}>
                      {h.timestamp} · 唤醒: {h.agentsUsed.join(', ') || 'Supervisor'}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </aside>

        {/* ==================== 右栏：多 Agent 拓扑 + HITL 人工审批 + 动态图表 + 引用报告 ==================== */}
        <div className={styles.rightCol}>
          {/* 1. Supervisor -> 3 专职 Agent 实时拓扑与 Scoped Tools 权限隔离展示 */}
          <section className={styles.card}>
            <div className={styles.cardHeader}>
              <h3>🧠 Supervisor 多专职 Agent 最小权限拓扑</h3>
              {planReasoning && <span className={styles.planReason}>{planReasoning}</span>}
            </div>
            <div className={styles.agentGrid}>
              {agents.map((ag) => {
                const st = agentStates[ag.id] || { status: 'idle', scopedTools: [] };
                return (
                  <div key={ag.id} className={`${styles.agentCard} ${styles[`st_${st.status}`]}`}>
                    <div className={styles.agentHeader}>
                      <span className={styles.agentName}>
                        {ag.icon} {ag.name}
                      </span>
                      <span className={styles.statusPill}>
                        {st.status === 'running'
                          ? '⚡ 并发执行中'
                          : st.status === 'done'
                          ? '✅ 已完成'
                          : st.status === 'disabled'
                          ? '🚫 MCP 已禁用'
                          : '待命'}
                      </span>
                    </div>
                    <div className={styles.scopeLine}>
                      授权域: {ag.allowed_servers.map((s) => <code key={s}>{s}</code>)}
                    </div>
                    {st.scopedTools.length > 0 && (
                      <div className={styles.scopedTools}>
                        可见工具 ({st.scopedTools.length}): {st.scopedTools.join(' / ')}
                      </div>
                    )}
                    {st.task && <div className={styles.agentTask}>子任务：{st.task}</div>}
                    {st.summary && <div className={styles.agentSummary}>{st.summary}</div>}
                  </div>
                );
              })}
            </div>

            {traces.length > 0 && (
              <div className={styles.traceBox}>
                {traces.map((t) => (
                  <div key={t.id} className={`${styles.traceRow} ${t.kind === 'error' ? styles.traceErr : ''}`}>
                    <div className={styles.traceHead}>
                      <strong>{t.title}</strong>
                      {t.serverId && (
                        <span className={styles.rpcTag}>
                          {t.serverId} · {t.transport}
                        </span>
                      )}
                    </div>
                    {t.detail && <div className={styles.traceDetail}>{t.detail}</div>}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 2. Human-in-the-Loop 高危业务动作人工审批中心 */}
          {approvals.length > 0 && (
            <section className={styles.card}>
              <div className={styles.cardHeader}>
                <h3>🛡️ Human-in-the-Loop 人工审批中心（高危写操作隔离闸门）</h3>
                <span className={styles.tip}>由 stdio MCP 子进程提交提案，人工确认后落库</span>
              </div>
              <div className={styles.approvalList}>
                {approvals.slice(0, 4).map((ap) => (
                  <div key={ap.id} className={`${styles.approvalCard} ${ap.status === 'PENDING' ? styles.apPending : ''}`}>
                    <div className={styles.apTop}>
                      <div>
                        <span className={styles.apId}>{ap.id}</span>
                        <strong className={styles.apTarget}>{ap.target}</strong>
                        <span className={styles.riskTag}>{ap.risk_level} RISK</span>
                      </div>
                      <span className={`${styles.apStatus} ${styles[`ap_${ap.status}`]}`}>{ap.status}</span>
                    </div>
                    <div className={styles.apReason}>
                      动作类型: <code>{ap.action_type}</code> · 数量/金额: <strong>{ap.amount_or_qty}</strong> — {ap.reason}
                    </div>
                    {ap.status === 'PENDING' && (
                      <div className={styles.apActions}>
                        <button className={styles.approveBtn} onClick={() => handleHitlDecision(ap.id, 'APPROVED')}>
                          ✅ 批准执行（真实联动写库）
                        </button>
                        <button className={styles.rejectBtn} onClick={() => handleHitlDecision(ap.id, 'REJECTED')}>
                          ❌ 驳回提案
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 3. Generative UI 动态图表 + Hybrid RAG 溯源原文双栏 */}
          {(chartSpec || ragHits.length > 0) && (
            <div className={styles.dualRow}>
              {chartSpec && (
                <section className={styles.card}>
                  <div className={styles.cardHeader}>
                    <h3>📊 {chartSpec.title}</h3>
                    <div className={styles.chartTabs}>
                      {(['bar', 'line', 'donut', 'table'] as ChartType[]).map((ct) => (
                        <button
                          key={ct}
                          className={`${styles.tabBtn} ${(overrideChartType || chartSpec.type) === ct ? styles.tabActive : ''}`}
                          onClick={() => setOverrideChartType(ct)}
                        >
                          {ct}
                        </button>
                      ))}
                    </div>
                  </div>
                  <ChartCanvas spec={chartSpec} rows={sqlRows} overrideType={overrideChartType} />
                  {lastSql && <pre className={styles.sqlPre}>{lastSql}</pre>}
                </section>
              )}

              {ragHits.length > 0 && (
                <section className={styles.card}>
                  <div className={styles.cardHeader}>
                    <h3>📚 Hybrid RAG 混合检索命中制度</h3>
                    <span className={styles.tip}>点击简报中 [DOC-xx] 高亮对照</span>
                  </div>
                  <div className={styles.ragList}>
                    {ragHits.map((h) => (
                      <div
                        key={h.doc_id}
                        className={`${styles.ragCard} ${highlightedDocId === h.doc_id ? styles.ragHighlight : ''}`}
                      >
                        <div className={styles.ragTop}>
                          <span>
                            <strong className={styles.docBadge}>{h.doc_id}</strong> {h.title}
                          </span>
                          <span className={styles.rrfScore}>
                            RRF {h.rrf_score} (BM25 #{h.bm25_rank} · Vec #{h.vector_rank})
                          </span>
                        </div>
                        <p className={styles.ragContent}>{h.content}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </div>
          )}

          {/* 4. 首席汇总流式决策报告 */}
          <section className={styles.card}>
            <div className={styles.cardHeader}>
              <h3>📑 首席运营决策官流式合成为简报（含可点击溯源角标）</h3>
              <span className={styles.tip}>{loading ? 'SSE 实时流式生成中...' : 'Ready'}</span>
            </div>
            <MarkdownWithCitations
              content={reportMd}
              streaming={loading}
              onSelectDoc={(docId) => setHighlightedDocId(docId)}
            />
          </section>
        </div>
      </div>
    </div>
  );
};

export default Home;

