/**
 * 企业级通用 POST + SSE（Server-Sent Events）流式消费模块
 * 支持接收 rag_hits / tool_call / ticket_created / token / done 多模态业务事件流
 */

export interface SSEHandlers {
  onEvent: (eventName: string, payload: any) => void;
  onError?: (err: Error) => void;
  onComplete?: () => void;
}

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

      buffer += decoder.decode(value, { stream: true });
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
          throw new Error(parsed.message || 'OpsMind Agent 执行异常');
        }
        handlers.onEvent(eventName, parsed);
      }
    }

    handlers.onComplete?.();
  } catch (err: any) {
    if (err?.name === 'AbortError') {
      handlers.onComplete?.();
      return;
    }
    handlers.onError?.(err instanceof Error ? err : new Error(String(err)));
  }
}
