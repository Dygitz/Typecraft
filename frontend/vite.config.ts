import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { localWorker } from './bridge'

export default defineConfig({
  define: {
    __STUDIO_PROOF__: JSON.stringify(readFileSync(new URL('../desktop/worker/smoke.typecraft.b64', import.meta.url), 'utf8').trim()),
  },
  plugins: [react(), localWorker()],
  server: {
    host: '127.0.0.1',
    cors: false,
    fs: { strict: true, allow: ['.'] },
  },
})
