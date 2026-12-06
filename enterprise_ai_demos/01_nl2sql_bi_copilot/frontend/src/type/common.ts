/**
 * DataPulse BI 前后端接口契约与状态类型定义
 * 对应后端：01_nl2sql_bi_copilot/backend/app.py
 */

/** 电商数据库 4 张核心业务表的记录数统计 */
export interface BiTableCounts {
  customers: number;
  products: number;
  orders: number;
  order_items: number;
}

/** GET /api/meta 响应结构 */
export interface BiMetaResponse {
  model: string;
  counts: BiTableCounts;
}

/** Generative UI 支持的可视化图表形态 */
export type ChartType = 'bar' | 'line' | 'donut' | 'table';

/** 后端 execute_bi_sql 工具推送的图表规格协议 */
export interface ChartSpec {
  type: ChartType;
  title: string;
  x_key: string;
  y_key: string;
}

/** 左侧 Agent 思维链与 SQL 轨迹条目（含普通工具步骤与安全拦截/自愈告警） */
export interface TraceItem {
  id: string;
  kind: 'step' | 'error';
  step?: number;
  tool?: string;
  title: string;
  sql?: string;
  error?: string;
}

/** SSE event: sql_result 推送的数据集与图表配置 */
export interface SqlResultPayload {
  sql: string;
  columns: string[];
  rows: Record<string, string | number | null>[];
  chart: ChartSpec;
}

/** Redux 持久化的历史查询记录条目 */
export interface QueryHistoryItem {
  id: string;
  question: string;
  chartType?: ChartType;
  rowCount: number;
  timestamp: string;
}
