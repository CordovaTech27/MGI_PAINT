import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    // Listen on IPv6 and IPv4. Windows resolves `localhost` to ::1 first, and an
    // IPv4-only bind makes each new page load wait for that connection to fail.
    host: true,
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        // Prefer IPv4 — `localhost` can resolve to ::1 and break the proxy on Windows.
        target: 'http://127.0.0.1:3001',
        changeOrigin: true,
        ws: true,
      },
    },
  },
});
