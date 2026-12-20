import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: fileURLToPath(new URL('../antibody/static', import.meta.url)),
    emptyOutDir: true,
    chunkSizeWarningLimit: 900, // the three.js scene is its own lazy chunk
  },
  server: {
    port: 5173,
    proxy: {
      '/events': 'http://127.0.0.1:8000',
      '/break': 'http://127.0.0.1:8000',
      '/incidents': 'http://127.0.0.1:8000',
      '/plant': 'http://127.0.0.1:8000',
      '/config': 'http://127.0.0.1:8000',
      '/workspaces': 'http://127.0.0.1:8000',
      '/auth': 'http://127.0.0.1:8000',
    },
  },
  test: { environment: 'node' },
})
