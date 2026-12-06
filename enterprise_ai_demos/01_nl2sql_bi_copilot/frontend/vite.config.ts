import { defineConfig, loadEnv, type ConfigEnv, type PluginOption } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { visualizer } from 'rollup-plugin-visualizer';

/**
 * Vite 构建与开发服务器配置（源自 kevinzzz-cli react-ts-vite 脚手架）
 * - 开发端口：8881
 * - 反向代理：将前端 /api/* 请求无缝转发至 Python 后端 (http://127.0.0.1:8001/api/*)
 *   注意：后端路由原生带有 `/api` 前缀（如 `/api/meta`、`/api/query_stream`），因此不做路径剥离 rewrite。
 */
export default ({ mode }: ConfigEnv) => {
  const env = loadEnv(mode, process.cwd());
  const targetBackend = env.VITE_BASE_URL || 'http://127.0.0.1:8001';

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
    // 注：在 Node 24+ 环境下 vite-plugin-webpackchunkname 依赖的旧版 CJS 解析会触发 ERR_PACKAGE_PATH_NOT_EXPORTED，
    // 此处直接使用 Vite 原生 Rollup manualChunks 完成拆包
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
      port: 8881,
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
