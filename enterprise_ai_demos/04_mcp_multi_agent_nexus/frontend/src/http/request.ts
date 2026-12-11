import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios';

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
          return data;
        }
        return Promise.reject(response);
      },
      (error) => Promise.reject(error)
    );
  }
}

export default HttpRequest;

