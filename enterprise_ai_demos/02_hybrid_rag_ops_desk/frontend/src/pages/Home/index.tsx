import React, { useEffect, useRef, useState } from 'react';
import api from '@/api';
import { useDispatch, useSelector } from '@/store';
import {
  incrementChunkCount,
  setHighlightedChunkId,
  syncWorkspaceState,
} from '@/store/slice';
import type { ActionLogItem, RagHitItem } from '@/type/common';
import ReplyWithCitations from './components/ReplyWithCitations';
import styles from './index.module.scss';

/** 4 大企业级客服高光测试剧本（覆盖常规价保、VIP黑金隐藏权益、超期防薅羊毛拦截与技术排查） */
const TEST_SCENES: { label: string; prompt: string }[] = [
  {
    label: '💰 场景 1：黄金会员 3 天前订单降价 → 检索15天价保SOP + 算2台差价 ¥800 + 自动建单',
    prompt:
      '你好，我的订单 ORD-20261129 买的推理盒子降价了，能帮我算下能退多少差价并直接提交价保工单吗？',
  },
  {
    label: '👑 场景 2：VIP黑金会员隐藏权益识别 → 跨文档发现黑金 30 天延长价保 + 自动建 P0 级工单',
    prompt:
      '我是王哲，订单 ORD-20261110 买了 22 天了，我看普通价保只有15天，我还能申请退差价吗？可以的话帮我建单！',
  },
  {
    label: '🛑 场景 3：超期拦截防薅羊毛（已买 58 天拒退差价）+ 引导 365 天只换不修质保',
    prompt:
      '订单 ORD-20261005 买的降噪麦也降价了100块，帮我退差价！另外如果麦坏了怎么换新？',
  },
  {
    label: '📖 场景 4：纯知识库多跳故障排查与技术参数问答（带精确 [SOP#] 引用角标）',
    prompt: '我的推理盒子指示灯一直红色闪烁怎么办？另外企业API年卡默认并发限制是多少？',
  },
];

/**
 * OpsMind 智能客服双栏工作台主页
 * 左栏：场景触发器 + 客户对话输入 + 带交互式角标的流式回复 + 在线热更新 SOP 表单
 * 右栏：Hybrid-RAG 融合检索命中切片抽屉 + 订单/工单工具轨迹 + 实时 SQLite 工单表与订单核对表
 */
const Home: React.FC = () => {
  const dispatch = useDispatch();
  const { orders, tickets, highlightedChunkId } = useSelector((state) => state.ops);

  const [message, setMessage] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [replyText, setReplyText] = useState<string>('');
  const [ragQuery, setRagQuery] = useState<string>('');
  const [ragHits, setRagHits] = useState<RagHitItem[]>([]);
  const [actionLogs, setActionLogs] = useState<ActionLogItem[]>([]);
  const [toastMsg, setToastMsg] = useState<string>('');
  const [connError, setConnError] = useState<string>('');

  // 在线热更新 SOP 表单状态
  const [docTitle, setDocTitle] = useState<string>('');
  const [docContent, setDocContent] = useState<string>('');
  const [addingDoc, setAddingDoc] = useState<boolean>(false);

  const abortRef = useRef<AbortController | null>(null);

  /** 初始化拉取订单列表、历史工单列表与知识切片统计 */
  const fetchWorkspaceState = async () => {
    try {
      const res = await api.getState();
      setConnError('');
      dispatch(
        syncWorkspaceState({
          model: res.model,
          chunkCount: res.chunk_count,
          orders: res.state.orders,
          tickets: res.state.tickets,
        })
      );
    } catch {
      setConnError('尚未检测到后端服务，请先运行 python3 02_hybrid_rag_ops_desk/backend/app.py (端口 8002)');
    }
  };

  useEffect(() => {
    fetchWorkspaceState();
  }, []);

  /** 弹出右上角轻量反馈提示（建单成功或热更新知识库成功） */
  const showToast = (msg: string) => {
    setToastMsg(msg);
    setTimeout(() => setToastMsg(''), 4000);
  };

  /** 发送客户咨询并消费 SSE 实时业务流 */
  const handleSendChat = async (presetText?: string) => {
    const targetMsg = (presetText ?? message).trim();
    if (!targetMsg || loading) return;

    if (presetText !== undefined) {
      setMessage(presetText);
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setConnError('');
    setReplyText('');
    setRagQuery('');
    setRagHits([]);
    setActionLogs([]);
    dispatch(setHighlightedChunkId(''));

    await api.chatStream(
      targetMsg,
      {
        onEvent(event, data) {
          switch (event) {
            case 'rag_hits':
              setRagQuery(data.query || '');
              setRagHits((prev) => {
                // 多跳检索时合并去重，保留最高分切片
                const existingIds = new Set(prev.map((h) => h.chunk_id));
                const nextHits = (data.hits || []).filter(
                  (h: RagHitItem) => !existingIds.has(h.chunk_id)
                );
                return [...prev, ...nextHits];
              });
              break;

            case 'tool_call':
              setActionLogs((prev) => [
                ...prev,
                {
                  id: `tc-${Date.now()}-${prev.length}`,
                  kind: 'order_query',
                  orderId: data.args?.order_id,
                  orderResult: data.result,
                },
              ]);
              break;

            case 'ticket_created':
              setActionLogs((prev) => [
                ...prev,
                {
                  id: `tk-${Date.now()}-${prev.length}`,
                  kind: 'ticket_created',
                  ticket: data,
                },
              ]);
              showToast(`🎫 已自动创建 ${data.priority} 级售后工单 ${data.ticket_id}（退差额 ¥${data.refund_amount}）`);
              break;

            case 'token':
              setReplyText((prev) => prev + (data.text || ''));
              break;

            case 'done':
              dispatch(
                syncWorkspaceState({
                  model: data.model,
                  orders: data.state?.orders,
                  tickets: data.state?.tickets,
                })
              );
              break;
          }
        },
        onError(err) {
          setConnError(`对话执行失败：${err.message}`);
          setLoading(false);
        },
        onComplete() {
          setLoading(false);
        },
      },
      controller.signal
    );
  };

  /** 点击回复中的 [SOP-01#P2] 角标时，高亮并平滑滚动至右侧对应知识卡片 */
  const handleLocateCitation = (chunkId: string) => {
    dispatch(setHighlightedChunkId(chunkId));
    const el = document.getElementById(`rag-chunk-${chunkId}`);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  };

  /** 提交新规文档热入库（无需重启后端进程即刻生效） */
  const handleAddDocument = async () => {
    if (!docTitle.trim() || !docContent.trim() || addingDoc) return;
    setAddingDoc(true);
    try {
      const res = await api.addDocument(docTitle.trim(), docContent.trim());
      dispatch(incrementChunkCount(res.chunks_added));
      showToast(`✅ 新制度 ${res.doc_id} 已入库（新增 ${res.chunks_added} 个混合检索切片）！`);
      setDocTitle('');
      setDocContent('');
    } catch (err: any) {
      setConnError(`入库失败：${err?.message || '请确认后端 8002 端口已启动'}`);
    } finally {
      setAddingDoc(false);
    }
  };

  return (
    <div className={styles.workspaceWrap}>
      {toastMsg && <div className={styles.toastBanner}>{toastMsg}</div>}

      <div className={styles.dualGrid}>
        {/* ==================== 左栏：场景按钮 + 聊天输入 + 引用角标回复 + 热更新知识库 ==================== */}
        <div className={styles.colStack}>
          <section className={styles.card}>
            <h3>🎯 典型企业客服测试剧本（点击即跑完整 RAG + 核单建单链路）</h3>
            <div className={styles.sceneList}>
              {TEST_SCENES.map((scene) => (
                <button
                  key={scene.label}
                  disabled={loading}
                  className={styles.sceneBtn}
                  onClick={() => handleSendChat(scene.prompt)}
                >
                  {scene.label}
                </button>
              ))}
            </div>
          </section>

          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>💬 客户诉求输入</h3>
              <span className={styles.tipText}>点击右侧订单号可一键填入</span>
            </div>
            <textarea
              className={styles.textArea}
              rows={3}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                  handleSendChat();
                }
              }}
              placeholder="输入客户咨询内容（可包含订单号如 ORD-20261129，或测试刚添加的新制度暗号）..."
            />
            <div className={styles.btnRow}>
              <button
                className={styles.primaryBtn}
                disabled={loading || !message.trim()}
                onClick={() => handleSendChat()}
              >
                {loading ? '⏳ Agent 正在检索 SOP 并核查业务库...' : '🚀 发送给 OpsMind Agent 处理'}
              </button>
              {loading && (
                <button
                  className={styles.stopBtn}
                  onClick={() => {
                    abortRef.current?.abort();
                    setLoading(false);
                  }}
                >
                  ⏹ 停止
                </button>
              )}
            </div>
            {connError && <div className={styles.errorAlert}>{connError}</div>}
          </section>

          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>🤖 Agent 最终回复（点击 [SOP#] 角标定位右侧政策原文）</h3>
            </div>
            <div className={styles.replyBox}>
              <ReplyWithCitations
                text={replyText}
                streaming={loading && Boolean(replyText)}
                onClickCitation={handleLocateCitation}
              />
            </div>
          </section>

          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>➕ 在线热更新企业 SOP 知识库（秒级重建 BM25 + 向量索引）</h3>
              <button
                type="button"
                className={styles.fillDemoLink}
                onClick={() => {
                  setDocTitle('双十二特别补贴政策');
                  setDocContent(
                    '凡在双十二期间咨询的老客户，只要报出暗号“AI全栈起飞”，客服可额外赠送一张 200 元算力代金券。'
                  );
                }}
              >
                填入测试新规示例
              </button>
            </div>
            <input
              className={styles.inputField}
              value={docTitle}
              onChange={(e) => setDocTitle(e.target.value)}
              placeholder="新制度标题，例如：双十二特别补贴政策"
            />
            <textarea
              className={styles.textArea}
              rows={2}
              value={docContent}
              onChange={(e) => setDocContent(e.target.value)}
              placeholder="输入新规正文（按换行自动分段切片），点击入库后无需重启即可向 Agent 提问验证！"
            />
            <button
              className={styles.secondaryBtn}
              disabled={addingDoc || !docTitle.trim() || !docContent.trim()}
              onClick={handleAddDocument}
            >
              {addingDoc ? '⏳ 正在切分并重建索引...' : '📥 切片并写入混合检索索引'}
            </button>
          </section>
        </div>

        {/* ==================== 右栏：RAG 命中抽屉 + 工具调用回执 + 实时工单表 + 订单表 ==================== */}
        <div className={styles.colStack}>
          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>🔍 Hybrid-RAG 混合检索命中切片（RRF 倒数排名融合）</h3>
              {ragQuery && <span className={styles.queryTag}>检索词: {ragQuery.slice(0, 18)}</span>}
            </div>
            {ragHits.length === 0 ? (
              <div className={styles.emptyBox}>尚未触发知识检索</div>
            ) : (
              <div className={styles.hitList}>
                {ragHits.map((hit) => {
                  const isHighlighted = highlightedChunkId === hit.chunk_id;
                  return (
                    <div
                      key={hit.chunk_id}
                      id={`rag-chunk-${hit.chunk_id}`}
                      className={`${styles.hitCard} ${isHighlighted ? styles.hitHighlighted : ''}`}
                    >
                      <div className={styles.hitHeader}>
                        <strong>
                          [{hit.chunk_id}] {hit.title}
                        </strong>
                        <span className={styles.scoreBadges}>
                          RRF: {hit.rrf_score} · BM25: {hit.bm25_score} · Cos: {hit.cosine_score}
                        </span>
                      </div>
                      <div className={styles.hitContent}>{hit.content}</div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <section className={styles.card}>
            <h3>⚡ 业务系统工具调用与工单执行轨迹</h3>
            {actionLogs.length === 0 ? (
              <div className={styles.emptyBox}>尚未调用订单查询或建单工具</div>
            ) : (
              <div className={styles.hitList}>
                {actionLogs.map((log) => {
                  if (log.kind === 'order_query') {
                    const ord = log.orderResult?.order;
                    return (
                      <div key={log.id} className={styles.orderToolCard}>
                        <div className={styles.toolTitle}>
                          📦 调用 <code>get_order_detail</code> 核验订单 <b>{log.orderId}</b>
                        </div>
                        {ord ? (
                          <div className={styles.toolDetail}>
                            客户：{ord.customer_name}（<b>{ord.vip_tier}</b>）｜商品：{ord.product_name}{' '}
                            ×{ord.quantity}｜实付 ¥{ord.paid_unit_price} vs 现价 ¥
                            {ord.current_mall_price}｜已购 <b>{ord.days_since_order} 天</b>
                          </div>
                        ) : (
                          <div className={styles.toolDetail}>{log.orderResult?.message}</div>
                        )}
                      </div>
                    );
                  }

                  const tk = log.ticket!;
                  return (
                    <div key={log.id} className={styles.ticketReceiptCard}>
                      <div className={styles.toolTitle}>
                        ✅ 已落库创建售后工单 <b>{tk.ticket_id}</b>{' '}
                        <span
                          className={
                            tk.priority === 'P0' ? styles.p0Badge : styles.normalPriorityBadge
                          }
                        >
                          {tk.priority}
                        </span>
                      </div>
                      <div className={styles.toolDetail}>
                        类型：{tk.ticket_type} ｜ 退差/退款总额：
                        <strong style={{ color: '#34d399' }}>¥{tk.refund_amount}</strong>
                        <br />
                        摘要：{tk.summary}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>🎫 SQLite 实时售后工单表（AI 建单后自动刷新）</h3>
              <button className={styles.refreshBtn} onClick={fetchWorkspaceState}>
                ↻ 刷新
              </button>
            </div>
            {tickets.length === 0 ? (
              <div className={styles.emptyBox}>
                暂无售后工单，点击左上角【场景 1】或【场景 2】体验 AI 自动核单落库！
              </div>
            ) : (
              <div className={styles.tableWrap}>
                <table className={styles.bizTable}>
                  <thead>
                    <tr>
                      <th>工单号</th>
                      <th>关联订单</th>
                      <th>类型</th>
                      <th>优先级</th>
                      <th>退差额</th>
                      <th>处理摘要</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tickets.map((t) => (
                      <tr key={t.ticket_id}>
                        <td>
                          <b>{t.ticket_id}</b>
                        </td>
                        <td>{t.order_id}</td>
                        <td>{t.ticket_type}</td>
                        <td>
                          <span
                            className={
                              t.priority === 'P0' ? styles.p0Badge : styles.normalPriorityBadge
                            }
                          >
                            {t.priority}
                          </span>
                        </td>
                        <td style={{ color: '#34d399', fontWeight: 600 }}>¥{t.refund_amount}</td>
                        <td>{t.summary}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className={styles.card}>
            <h3>📦 系统内置测试订单表（点击单号可带入输入框）</h3>
            <div className={styles.tableWrap}>
              <table className={styles.bizTable}>
                <thead>
                  <tr>
                    <th>订单号</th>
                    <th>客户(等级)</th>
                    <th>购买商品×数量</th>
                    <th>实付 / 商城现价</th>
                    <th>距今天数</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o) => (
                    <tr key={o.order_id}>
                      <td>
                        <button
                          type="button"
                          className={styles.orderLinkBtn}
                          onClick={() =>
                            setMessage((prev) =>
                              prev ? `${prev} ${o.order_id}` : `请帮我核查订单 ${o.order_id} 是否支持退差价？`
                            )
                          }
                        >
                          {o.order_id}
                        </button>
                      </td>
                      <td>
                        {o.customer_name}
                        <div className={styles.vipSub}>{o.vip_tier}</div>
                      </td>
                      <td>
                        {o.product_name} ×{o.quantity}
                      </td>
                      <td>
                        ¥{o.paid_unit_price} /{' '}
                        <span style={{ color: '#38bdf8' }}>¥{o.current_mall_price}</span>
                      </td>
                      <td>{o.days_since_order} 天</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};

export default Home;
