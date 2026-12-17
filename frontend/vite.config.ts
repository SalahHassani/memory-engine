/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Dev server: localhost only; API calls are proxied to the backend on 127.0.0.1:8765.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8765', changeOrigin: false } },
  },
  preview: { host: '127.0.0.1', port: 4173 },
  // Fonts never inlined as data: URLs (the CSP allows fonts from 'self' only).
  build: { sourcemap: false, assetsInlineLimit: (file) => (/\.woff2?$/.test(file) ? false : undefined) },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'], include: ['src/**/*.test.{ts,tsx}'] },
})
