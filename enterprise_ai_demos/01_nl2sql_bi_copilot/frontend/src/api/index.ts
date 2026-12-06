import http, { streamAgentSSE, type SSEHandlers } from '@/http';
import type { BiMetaResponse } from '@/type/common';

/**
 * DataPulse BI 接口服务层（统一管理后端 REST 与 SSE 路由）
 */
export default {
  /**
   * 获取当前激活的大模型名称及电商 4 张核心表行数统计
   */
  async getMeta(): Promise<BiMetaResponse> {
    return await http.get<BiMetaResponse>('/api/meta');
  },

  /**
   * 发起自然语言 Text-to-SQL 流式查询与商业归因分析
   * @param question 用户输入的经营分析问题
   * @param handlers SSE 各阶段事件处理器（status / step / sql_error / sql_result / token / done）
   * @param signal 支持中断流式生成的 AbortSignal
   */
  async queryStream(question: string, handlers: SSEHandlers, signal?: AbortSignal): Promise<void> {
    return await streamAgentSSE('/api/query_stream', { question }, handlers, signal);
  },
};
