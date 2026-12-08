import { resolve } from 'node:path'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'electron-vite'

export default defineConfig({
  main: {
    build: {
      lib: { entry: resolve(import.meta.dirname, 'electron/main/index.ts') },
    },
  },
  preload: {
    build: {
      // Sandboxed preload scripts must be CommonJS.
      lib: { entry: resolve(import.meta.dirname, 'electron/preload/index.ts'), formats: ['cjs'] },
      rollupOptions: { output: { entryFileNames: '[name].cjs' } },
    },
  },
  renderer: {
    root: resolve(import.meta.dirname, 'src'),
    resolve: { alias: { '@': resolve(import.meta.dirname, 'src') } },
    plugins: [react(), tailwindcss()],
    // Unusual default port (see .env.example / `make ports`); WA_RENDERER_PORT overrides it.
    server: { port: Number(process.env['WA_RENDERER_PORT'] ?? 51730), strictPort: true },
    build: { rollupOptions: { input: resolve(import.meta.dirname, 'src/index.html') } },
  },
})
