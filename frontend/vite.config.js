import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: fileURLToPath(new URL('../antibody/static', import.meta.url)),
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      '/events': 'http://127.0.0.1:8000',
      '/break': 'http://127.0.0.1:8000',
      '/incidents': 'http://127.0.0.1:8000',
    },
  },
  test: { environment: 'node' },
})
