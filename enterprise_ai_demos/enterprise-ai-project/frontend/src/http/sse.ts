/**
 * 基于 Fetch + ReadableStream 的企业级 POST SSE 流式解析器
 * - 自动携带 Authorization JWT 与 RBAC 角色请求头
 * - 支持 AbortSignal 一键停止生成
 */
import { getAuthHeaders } from './request';

export interface SSECallbacks {
  onEvent: (event: string, data: any) => void;
  onError?: (err: Error) => void;
  onComplete?: () => void;
}

export async function postSSEStream(
  url: string,
  payload: Record<string, unknown>,
  callbacks: SSECallbacks,
  signal?: AbortSignal
): Promise<void> {
  const base = import.meta.env.PROD && import.meta.env.VITE_BASE_URL ? import.meta.env.VITE_BASE_URL : '';

  try {
    const resp = await fetch(`${base}${url}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeaders(),
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (!resp.ok || !resp.body) {
      throw new Error(`流式接口响应失败 (HTTP ${resp.status})`);
    }

    const reader = resp.body.getReader();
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
        let rawJson = '{}';

        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            rawJson = line.slice(5).trim();
          }
        }

        const data = JSON.parse(rawJson);
        if (eventName === 'error') {
          throw new Error(data.message || '后端流式处理异常');
        }
        callbacks.onEvent(eventName, data);
      }
    }

    callbacks.onComplete?.();
  } catch (err: any) {
    if (err?.name === 'AbortError') {
      callbacks.onComplete?.();
      return;
    }
    callbacks.onError?.(err instanceof Error ? err : new Error(String(err)));
  }
}
