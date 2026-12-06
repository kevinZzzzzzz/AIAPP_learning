/**
 * 企业级通用 POST + SSE（Server-Sent Events）流式消费模块
 * ==========================================================
 * 为什么不用原生 EventSource？
 * - 浏览器原生 EventSource 仅支持 GET 请求，无法携带复杂 JSON 请求体或自定义 Header。
 * - 采用 fetch(POST) + ReadableStream.getReader() 流式解码，支持边执行 Agent 工具边推送步骤卡片，
 *   并原生支持通过 AbortSignal 实现前端“停止生成”按钮。
 */

export interface SSEHandlers {
  /** 每次收到完整 SSE 事件帧（event + data）时触发 */
  onEvent: (eventName: string, payload: any) => void;
  /** 网络异常或后端返回 error 事件时触发 */
  onError?: (err: Error) => void;
  /** 流正常读取结束时触发 */
  onComplete?: () => void;
}

/**
 * 解析并消费后端推送的 POST SSE 事件流
 * @param url 接口相对路径（如 /api/query_stream）
 * @param body POST 请求 JSON 参数
 * @param handlers 事件回调集合
 * @param signal 可选的 AbortSignal，用于用户主动中断流式生成
 */
export async function streamAgentSSE(
  url: string,
  body: Record<string, unknown>,
  handlers: SSEHandlers,
  signal?: AbortSignal
): Promise<void> {
  const envBase = import.meta.env.VITE_BASE_URL;
  const fullUrl = import.meta.env.PROD && envBase ? `${envBase}${url}` : url;

  try {
    const response = await fetch(fullUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });

    if (!response.ok || !response.body) {
      throw new Error(`HTTP 请求失败 (状态码: ${response.status})`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      // stream: true 确保多字节中文字符跨 TCP 分片时不会出现乱码
      buffer += decoder.decode(value, { stream: true });

      // SSE 标准以双换行 \n\n 分隔事件帧；最后一段可能尚未收完整，保留在 buffer 中等待下一块拼接
      const frames = buffer.split('\n\n');
      buffer = frames.pop() ?? '';

      for (const frame of frames) {
        if (!frame.trim()) continue;

        let eventName = 'message';
        let dataRaw = '{}';

        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            dataRaw = line.slice(5).trim();
          }
        }

        const parsed = JSON.parse(dataRaw);
        if (eventName === 'error') {
          throw new Error(parsed.message || '后端 Agent 执行异常');
        }
        handlers.onEvent(eventName, parsed);
      }
    }

    handlers.onComplete?.();
  } catch (err: any) {
    // 用户点击“停止”按钮触发的 AbortError 属于正常主动取消，不作报错处理
    if (err?.name === 'AbortError') {
      handlers.onComplete?.();
      return;
    }
    handlers.onError?.(err instanceof Error ? err : new Error(String(err)));
  }
}
