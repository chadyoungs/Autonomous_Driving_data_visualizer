import { defineConfig } from 'vite';

// Dev server proxies API calls to the FastAPI backend (same role as nginx.conf in production).
export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      }
    }
  }
});