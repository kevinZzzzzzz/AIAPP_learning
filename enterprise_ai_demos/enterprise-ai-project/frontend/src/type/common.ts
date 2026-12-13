/// <reference types="vite/client" />

export type UserRole = 'admin' | 'analyst';

export interface MySQLHealthInfo {
  connected: boolean;
  mysql_version: string;
  database: string;
  current_user: string;
  port: number;
  readonly_tx_isolated: boolean;
  ping_ms: number;
}

export interface SessionSummary {
  session_uid: string;
  title: string;
  updated_at: string;
}

export interface KBDocItem {
  doc_uid: string;
  title: string;
  category: string;
  dept_id: string;
  chunk_count: number;
  accessible: boolean;
}

export interface HitlApprovalItem {
  approval_uid: string;
  action_type: string;
  target: string;
  amount_or_qty: number;
  reason: string;
  risk_level: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  effect_log?: string;
  created_at: string;
}

export interface SqlChartPayload {
  sql: string;
  columns: string[];
  rows: Record<string, any>[];
  chart: {
    type: 'bar' | 'line' | 'donut' | 'table';
    title: string;
    x_key: string;
    y_key: string;
  };
}

export interface RagHitItem {
  chunk_uid: string;
  doc_uid: string;
  parent_chunk_uid?: string;
  title: string;
  dept_id: string;
  section_path: string;
  content: string;
  parent_excerpt?: string;
  rrf_score: number;
}

export interface ToolSpanItem {
  agent_id?: string;
  agent_name?: string;
  step?: number;
  tool: string;
  server_id?: string;
  transport?: string;
  args: Record<string, any>;
  ok: boolean;
  cost_ms: number;
  error?: string;
}

export interface McpServerInfo {
  server_id: string;
  title: string;
  description: string;
  scope: string;
  transport: string;
  enabled: boolean;
  runtime: {
    pid?: number | null;
    protocol: string;
  };
  tools: {
    name: string;
    description: string;
    parameters: Record<string, any>;
  }[];
  resources: {
    uri: string;
    name: string;
    description: string;
  }[];
}

export interface McpAuditLogItem {
  id: number;
  trace_id: string;
  server_id: string;
  transport: string;
  tool_name: string;
  caller_agent: string;
  user_role: string;
  arguments_json: Record<string, any>;
  result_preview: string;
  is_success: boolean;
  cost_ms: number;
  created_at: string;
}
