// Cấu hình riêng cho chế độ preview trên trình duyệt (không dùng khi build app Electron).
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { resolve } from 'path';

export default defineConfig({
  plugins: [react()],
  base: './',
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    open: '/preview.html',
  },
  build: {
    outDir: 'dist-preview',
    assetsInlineLimit: 300000,
    emptyOutDir: true,
    rollupOptions: { input: { preview: resolve(__dirname, 'preview.html') } },
  },
});
