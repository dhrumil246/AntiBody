import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

// The same .env as the server, so both always agree on the ports.
const env = loadEnv('', fileURLToPath(new URL('..', import.meta.url)), 'ANTIBODY_')
const server = `http://127.0.0.1:${env.ANTIBODY_PORT || 8000}`
const ROUTES = ['/events', '/break', '/incidents', '/plant', '/config', '/stats', '/example', '/workspaces', '/auth']

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: fileURLToPath(new URL('../antibody/static', import.meta.url)),
    emptyOutDir: true,
    chunkSizeWarningLimit: 900, // the three.js scene is its own lazy chunk
  },
  server: {
    port: Number(env.ANTIBODY_DEV_PORT || 5173),
    strictPort: true,
    proxy: Object.fromEntries(ROUTES.map((r) => [r, server])),
  },
  test: { environment: 'node' },
})
