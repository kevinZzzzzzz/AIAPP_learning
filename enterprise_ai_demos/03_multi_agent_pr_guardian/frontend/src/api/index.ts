import http, { streamAgentSSE, type SSEHandlers } from '@/http';
import type { ChallengesResponse } from '@/type/common';

/**
 * CodeHelm 多智能体研发流水线 API 服务层
 */
export default {
  /**
   * 获取内置事故代码靶场（flash_sale 秒杀下单 / reconcile 财务对账）及对应红队单测套件
   */
  async getChallenges(): Promise<ChallengesResponse> {
    return await http.get<ChallengesResponse>('/api/challenges');
  },

  /**
   * 启动多智能体代码审查与沙箱自愈流水线（POST + SSE 流式推送）
   */
  async runPipeline(
    buggyCode: string,
    testCode: string,
    handlers: SSEHandlers,
    signal?: AbortSignal
  ): Promise<void> {
    return await streamAgentSSE(
      '/api/run_pipeline',
      { buggy_code: buggyCode, test_code: testCode },
      handlers,
      signal
    );
  },
};
