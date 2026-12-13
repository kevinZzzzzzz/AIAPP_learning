import http from '@/http/request';
import { postSSEStream, type SSECallbacks } from '@/http/sse';

export default {
  getMeta: () => http.get('/api/v1/chat/meta'),

  getSessionMessages: (sessionUid: string) =>
    http.get(`/api/v1/chat/sessions/${encodeURIComponent(sessionUid)}/messages`),

  submitFeedback: (message_uid: string, rating: 1 | -1 | 0, comment?: string) =>
    http.post('/api/v1/chat/feedback', { message_uid, rating, comment }),

  ingestDocument: (payload: { title: string; category: string; dept_id: string; content: string }) =>
    http.post('/api/v1/knowledge/ingest', payload),

  decideApproval: (approval_uid: string, decision: 'APPROVED' | 'REJECTED') =>
    http.post('/api/v1/hitl/decide', { approval_uid, decision }),

  streamChat: (
    question: string,
    session_uid: string | null,
    callbacks: SSECallbacks,
    signal?: AbortSignal
  ) => postSSEStream('/api/v1/chat/stream', { question, session_uid }, callbacks, signal),
};
