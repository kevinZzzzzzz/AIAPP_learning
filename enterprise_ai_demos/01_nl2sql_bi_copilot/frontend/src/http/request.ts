import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios';

/**
 * 基于 kevinzzz-cli 脚手架封装的 Axios HTTP 请求类
 * 用于处理常规 REST JSON 接口（如 GET /api/meta）
 * - 开发环境走 Vite Server Proxy（同源相对路径），生产环境可读取 VITE_BASE_URL
 * - 同时兼容标准 { code: 0, data } 包装结构与 Python 后端直接返回的扁平 JSON 结构
 */
class HttpRequest {
  /**
   * 发起 GET 请求
   * @param url 接口路径（例如 /api/meta）
   */
  async get<T = any>(url: string): Promise<T> {
    return await this.request<T>({ method: 'GET', url });
  }

  /**
   * 发起 POST JSON 请求
   * @param url 接口路径
   * @param data 请求体对象
   */
  async post<T = any>(url: string, data: Record<string, unknown> = {}): Promise<T> {
    return await this.request<T>({ method: 'POST', url, data });
  }

  /**
   * 创建独立 Axios 实例并挂载请求/响应拦截器
   */
  async request<T = any>(config: AxiosRequestConfig): Promise<T> {
    const instance = axios.create();
    this.interceptor(instance);
    return (await instance(config)) as T;
  }

  /**
   * 统一请求与响应拦截器
   */
  private interceptor(instance: AxiosInstance): void {
    instance.interceptors.request.use(
      (config) => {
        // 生产构建且配置了独立后端域名时使用 VITE_BASE_URL；本地开发走 Vite Proxy 同源转发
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
          // 若后端使用 { code: 0 } 包装则校验 code，否则直接透传业务 JSON（保持现有 Python 后端无需改动）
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
