import { defineConfig, loadEnv, type ConfigEnv, type PluginOption } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { visualizer } from 'rollup-plugin-visualizer';

/**
 * Vite 构建与开发服务器配置（源自 kevinzzz-cli react-ts-vite 脚手架）
 * - 开发端口：8882（与项目一 8881、项目三 8883 互不冲突，支持三套前端同时运行）
 * - 反向代理：将 /api/* 转发至 OpsMind Python 后端 (http://127.0.0.1:8002)
 */
export default ({ mode }: ConfigEnv) => {
  const env = loadEnv(mode, process.cwd());
  const targetBackend = env.VITE_BASE_URL || 'http://127.0.0.1:8002';

  const analysPlugins: PluginOption[] =
    mode === 'analys'
      ? [
          visualizer({
            emitFile: false,
            filename: 'stats.html',
            gzipSize: true,
            open: true,
          }) as unknown as PluginOption,
        ]
      : [];

  return defineConfig({
    plugins: [react(), ...analysPlugins],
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
      port: 8882,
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
