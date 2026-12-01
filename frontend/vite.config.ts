import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

// Vite config — https://vitejs.dev/config/
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 3000,
    host: '0.0.0.0',
  },
  // MapLibre's tile worker (components/map/tiles.ts) is an ES module.
  worker: { format: 'es' },
  build: {
    // The vector map library is one ~300 kB (gzip) chunk, loaded only when a map is shown.
    chunkSizeWarningLimit: 1200,
  },
})
