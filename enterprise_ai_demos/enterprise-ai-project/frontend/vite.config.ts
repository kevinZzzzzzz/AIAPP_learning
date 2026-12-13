import { defineConfig, loadEnv, type ConfigEnv } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

/**
 * 企业级 AI 前端 Vite 配置
 * - 前端开发端口：8885
 * - 接口反向代理：/api/* -> FastAPI 后端 http://127.0.0.1:8005/api/*
 */
export default ({ mode }: ConfigEnv) => {
  const env = loadEnv(mode, process.cwd());
  const targetBackend = env.VITE_BASE_URL || 'http://127.0.0.1:8005';

  return defineConfig({
    plugins: [react()],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },
    server: {
      port: 8885,
      host: true,
      proxy: {
        '/api': {
          target: targetBackend,
          changeOrigin: true,
          secure: false,
        },
      },
    },
    css: {
      preprocessorOptions: {
        scss: {
          silenceDeprecations: ['legacy-js-api'],
        } as Record<string, unknown>,
      },
    },
  });
};
