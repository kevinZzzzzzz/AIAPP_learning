/**
 * OpsMind 混合检索 RAG + 智能工单系统类型定义
 * 对应后端：02_hybrid_rag_ops_desk/backend/app.py
 */

/** SQLite customer_orders 表订单记录 */
export interface CustomerOrder {
  order_id: string;
  customer_name: string;
  vip_tier: string;
  product_name: string;
  category: string;
  quantity: number;
  paid_unit_price: number;
  current_mall_price: number;
  order_date: string;
  days_since_order: number;
  activated: number;
}

/** SQLite support_tickets 表售后工单记录 */
export interface SupportTicket {
  ticket_id: string;
  order_id: string;
  ticket_type: 'price_protect' | 'hardware_replace' | 'refund' | 'quota_upgrade' | string;
  priority: 'P0' | 'P1' | 'P2' | string;
  refund_amount: number;
  summary: string;
  status: string;
  created_at: string;
}

/** GET /api/state 接口返回体 */
export interface OpsStateResponse {
  model: string;
  chunk_count: number;
  state: {
    orders: CustomerOrder[];
    tickets: SupportTicket[];
  };
}

/** POST /api/add_doc 在线热更新知识库返回体 */
export interface AddDocResponse {
  ok: boolean;
  doc_id: string;
  chunks_added: number;
}

/** Hybrid-RAG 混合检索命中的单条文档切片及多路召回得分 */
export interface RagHitItem {
  chunk_id: string;
  doc_id: string;
  title: string;
  content: string;
  rrf_score: number;
  bm25_score: number;
  cosine_score: number;
}

/** 右侧业务系统工具调用与建单回执卡片 */
export interface ActionLogItem {
  id: string;
  kind: 'order_query' | 'ticket_created';
  orderId?: string;
  orderResult?: { found: boolean; order?: CustomerOrder; message?: string };
  ticket?: {
    ticket_id: string;
    order_id: string;
    ticket_type: string;
    priority: string;
    refund_amount: number;
    summary: string;
    created_at?: string;
  };
}
