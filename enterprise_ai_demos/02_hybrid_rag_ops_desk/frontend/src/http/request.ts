import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios';

/**
 * 基于 kevinzzz-cli 脚手架封装的 Axios HTTP 请求类
 * 用于处理 GET /api/state 与 POST /api/add_doc 等常规 JSON 接口
 */
class HttpRequest {
  async get<T = any>(url: string): Promise<T> {
    return await this.request<T>({ method: 'GET', url });
  }

  async post<T = any>(url: string, data: Record<string, unknown> = {}): Promise<T> {
    return await this.request<T>({ method: 'POST', url, data });
  }

  async request<T = any>(config: AxiosRequestConfig): Promise<T> {
    const instance = axios.create();
    this.interceptor(instance);
    return (await instance(config)) as T;
  }

  private interceptor(instance: AxiosInstance): void {
    instance.interceptors.request.use(
      (config) => {
        const envBase = import.meta.env.VITE_BASE_URL;
        config.baseURL = import.meta.env.PROD && envBase ? envBase : window.location.origin;
        config.timeout = 30000;
        return config;
      },
      (error) => Promise.reject(error)
    );

    instance.interceptors.response.use(
      (response) => {
        const { status, data } = response;
        if (status >= 200 && status < 300) {
          if (data && typeof data === 'object' && 'code' in data) {
            return Number(data.code) === 0 ? data : Promise.reject(response);
          }
          return data;
        }
        return Promise.reject(response);
      },
      (error) => Promise.reject(error)
    );
  }
}

export default HttpRequest;
