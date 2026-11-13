import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  plugins: [vue()],
  base: './',
  build: { outDir: 'dist', emptyOutDir: true },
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
