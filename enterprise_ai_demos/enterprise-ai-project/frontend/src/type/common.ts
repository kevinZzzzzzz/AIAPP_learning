/// <reference types="vite/client" />

export type UserRole = 'admin' | 'analyst';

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
  title: string;
  dept_id: string;
  section_path: string;
  content: string;
  rrf_score: number;
}

export interface ToolSpanItem {
  agent_name?: string;
  step?: number;
  tool: string;
  args: Record<string, any>;
  ok: boolean;
  cost_ms: number;
  error?: string;
}
