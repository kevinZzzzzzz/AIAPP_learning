import HttpRequest from './request';
export { streamAgentSSE, type SSEHandlers } from './sse';

/** 导出全局单例 HTTP 客户端 */
export default new HttpRequest();
