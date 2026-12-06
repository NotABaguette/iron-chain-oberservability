import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The backend (FastAPI) serves /api on 127.0.0.1:8000 during development.
// ORECHAIN_API overrides the proxy target, e.g. ORECHAIN_API=http://127.0.0.1:8001 npm run dev
const apiTarget = process.env.ORECHAIN_API || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target: apiTarget, changeOrigin: false },
    },
  },
  build: {
    outDir: 'dist',
    chunkSizeWarningLimit: 1200,
  },
});
