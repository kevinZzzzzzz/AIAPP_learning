import http, { streamAgentSSE, type SSEHandlers } from '@/http';
import type { AddDocResponse, OpsStateResponse } from '@/type/common';

/**
 * OpsMind 智能客服工作台 API 服务层
 */
export default {
  /**
   * 获取初始业务数据：测试订单表、已创建的售后工单表与知识库总切片数
   */
  async getState(): Promise<OpsStateResponse> {
    return await http.get<OpsStateResponse>('/api/state');
  },

  /**
   * 在线热更新企业 SOP 制度文档（秒级分段切片并写入 BM25 + 向量混合索引）
   */
  async addDocument(title: string, content: string): Promise<AddDocResponse> {
    return await http.post<AddDocResponse>('/api/add_doc', { title, content });
  },

  /**
   * 发起客服对话与自动核单/建单 SSE 流式请求
   */
  async chatStream(message: string, handlers: SSEHandlers, signal?: AbortSignal): Promise<void> {
    return await streamAgentSSE('/api/chat_stream', { message }, handlers, signal);
  },
};
