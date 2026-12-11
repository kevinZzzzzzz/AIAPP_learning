/**
 * NexusFlow 前后端接口契约与多 Agent / MCP / HITL 状态类型定义
 */

export interface NexusCounts {
  regional_orders: number;
  warehouse_inventory: number;
  sop_documents: number;
  hitl_approvals: number;
}

export interface MCPToolInfo {
  name: string;
  description: string;
  parameters: string[];
}

export interface MCPServerInfo {
  server_id: string;
  title: string;
  description: string;
  transport: string;
  enabled: boolean;
  tools: MCPToolInfo[];
}

export interface AgentProfileInfo {
  id: string;
  name: string;
  icon: string;
  allowed_servers: string[];
}

export interface HitlApprovalItem {
  id: string;
  action_type: string;
  target: string;
  amount_or_qty: number;
  reason: string;
  risk_level: 'MEDIUM' | 'HIGH' | string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | string;
  created_at: string;
  decided_at?: string | null;
}

export interface SopDocItem {
  doc_id: string;
  title: string;
  category: string;
  content: string;
  updated_at?: string;
}

export interface RagHitItem {
  doc_id: string;
  title: string;
  category: string;
  content: string;
  rrf_score: number;
  bm25_rank: number;
  vector_rank: number;
}

export type ChartType = 'bar' | 'line' | 'donut' | 'table';

export interface ChartSpec {
  type: ChartType;
  title: string;
  x_key: string;
  y_key: string;
}

export interface SqlResultPayload {
  sql: string;
  columns: string[];
  rows: Record<string, string | number | null>[];
  chart: ChartSpec;
}

export interface NexusMetaResponse {
  model: string;
  counts: NexusCounts;
  mcp_servers: MCPServerInfo[];
  agents: AgentProfileInfo[];
  approvals: HitlApprovalItem[];
  sops: SopDocItem[];
}

export interface AgentLiveState {
  status: 'idle' | 'running' | 'done' | 'disabled';
  task?: string;
  scopedTools: string[];
  summary?: string;
}

export interface TelemetryTraceItem {
  id: string;
  kind: 'plan' | 'tool' | 'error';
  agentName?: string;
  serverId?: string;
  transport?: string;
  tool?: string;
  title: string;
  detail?: string;
}

export interface SessionHistoryItem {
  id: string;
  question: string;
  agentsUsed: string[];
  timestamp: string;
}

