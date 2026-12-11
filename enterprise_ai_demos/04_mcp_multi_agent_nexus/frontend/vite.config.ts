import { defineConfig, loadEnv, type ConfigEnv } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

/**
 * NexusFlow 前端开发与构建配置
 * - 开发端口：8884
 * - 反向代理：将 /api/* 无缝转发至 Python 后端 (http://127.0.0.1:8004/api/*)
 */
export default ({ mode }: ConfigEnv) => {
  const env = loadEnv(mode, process.cwd());
  const targetBackend = env.VITE_BASE_URL || 'http://127.0.0.1:8004';

  return defineConfig({
    plugins: [react()],
    build: {
      emptyOutDir: true,
      sourcemap: false,
      rollupOptions: {
        output: {
          chunkFileNames: 'static/js/[name].[hash].js',
          entryFileNames: 'static/js/[name].[hash].js',
          assetFileNames: 'static/[ext]/[name].[hash].[ext]',
          manualChunks(id: string) {
            if (id.includes('node_modules')) {
              return 'vendor';
            }
          },
        },
      },
    },
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },
    server: {
      port: 8884,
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
          additionalData: `@use "@/assets/styles/global.scss" as *;`,
        } as Record<string, unknown>,
      },
    },
  });
};

