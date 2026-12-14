import react from '@vitejs/plugin-react'
import { readdirSync, writeFileSync } from 'node:fs'
import { defineConfig } from 'vite'

// Dev: `npm run dev` serves the UI on :5173 and proxies /api to the Python server on :8642.
// Build: output goes into the Python package so `quanta serve` ships the UI.
// offline.json: what the service worker keeps so that the app opens without the hub. The heavy parts only used with the lab at hand stay out.
const leaveOut = /3Dmol|three\.|pdf\.worker|Network-|jsQR|\.(ttf|woff)$/
const offline = { name: 'quanta-offline', writeBundle({ dir }: { dir?: string }) {
  const files = readdirSync(`${dir}/assets`).filter((f) => !leaveOut.test(f)).map((f) => `/assets/${f}`)
  writeFileSync(`${dir}/offline.json`, JSON.stringify(files))
} }

export default defineConfig({
  plugins: [react(), offline],
  server: {
    proxy: { '/api': { target: 'http://127.0.0.1:8642', ws: true } },
  },
  build: {
    outDir: '../src/quanta/static/dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500,
  },
})
