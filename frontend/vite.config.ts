import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { localWorker } from './bridge'

export default defineConfig({
  plugins: [react(), localWorker()],
  server: {
    host: '127.0.0.1',
    cors: false,
    fs: { strict: true, allow: ['.'] },
  },
})
