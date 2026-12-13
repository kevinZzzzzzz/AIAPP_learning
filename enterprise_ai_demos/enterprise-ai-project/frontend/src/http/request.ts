/**
 * 企业级 Axios 请求封装：自动从本地存储读取 JWT Token 与当前演示角色头（RBAC 校验）
 */
import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios';

export const AUTH_STORAGE_KEY = 'ent_ai_auth_state';

export function getAuthHeaders(): Record<string, string> {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    const role = parsed.role === 'analyst' ? 'analyst' : 'admin';
    const dept = role === 'admin' ? 'ALL' : 'OPS';
    const headers: Record<string, string> = {
      'X-User-Role': role,
      'X-Dept-Id': dept,
    };
    if (parsed.token) {
      headers['Authorization'] = `Bearer ${parsed.token}`;
    }
    return headers;
  } catch {
    return { 'X-User-Role': 'admin', 'X-Dept-Id': 'ALL' };
  }
}

class HttpRequest {
  private createInstance(): AxiosInstance {
    const instance = axios.create({
      baseURL: import.meta.env.PROD && import.meta.env.VITE_BASE_URL ? import.meta.env.VITE_BASE_URL : '',
      timeout: 30000,
    });

    instance.interceptors.request.use((config) => {
      Object.assign(config.headers, getAuthHeaders());
      return config;
    });

    instance.interceptors.response.use(
      (res) => res.data,
      (err) => {
        const detail = err?.response?.data?.detail || err?.message || '网络请求异常';
        return Promise.reject(new Error(String(detail)));
      }
    );
    return instance;
  }

  async get<T = any>(url: string, config?: AxiosRequestConfig): Promise<T> {
    return (await this.createInstance().get(url, config)) as T;
  }

  async post<T = any>(url: string, data?: Record<string, unknown>): Promise<T> {
    return (await this.createInstance().post(url, data)) as T;
  }
}

export default new HttpRequest();
