import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: `npm run dev` serves the UI on :5173 and proxies /api to the Python server on :8642.
// Build: output goes into the Python package so `quanta serve` ships the UI.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': { target: 'http://127.0.0.1:8642', ws: true } },
  },
  build: {
    outDir: '../src/quanta/static/dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500,
  },
})
