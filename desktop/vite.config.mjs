import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  plugins: [vue()],
  base: './',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    // element-plus 单库约 820 kB，已独立成可缓存 chunk；Electron 本地加载，放宽该阈值
    chunkSizeWarningLimit: 900,
    // 依赖域拆包：Electron 更新业务代码时，第三方库 chunk 可复用缓存
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined;
          if (id.includes('element-plus') || id.includes('@element-plus')) {
            return 'element-plus';
          }
          if (id.includes('marked') || id.includes('dompurify')) return 'markdown';
          return 'vendor';
        }
      }
    }
  },
  // dev 端口 5174：5173 已被容器化 desktop-web（nginx）占用，strictPort 防止 vite 悄悄换端口
  server: {
    port: 5174,
    host: '127.0.0.1',
    strictPort: true,
    // 纯浏览器 dev 模式没有 Electron preload，接口请求走 Vite 代理到 BFF
    proxy: {
      '/api': { target: 'http://127.0.0.1:8080', changeOrigin: true }
    }
  }
});
