/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development the API runs separately (`humpback web` on :8080); Vite proxies /api to it.
// Set APP_URL=http://localhost:5173 for the backend so Plex redirects back to Vite.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8080', changeOrigin: false },
      // (The Subsonic API, for other apps.)
      '/rest': { target: 'http://127.0.0.1:8080', changeOrigin: false },
    },
  },
  build: {
    sourcemap: true,
    // The app, and the API docs page (served at /api/docs).
    rolldownOptions: { input: { index: 'index.html', apiDocs: 'api-docs.html' } },
  },
  test: {
    environment: 'jsdom',
    // One jsdom per worker, not one per test file (each file still runs in a context of its
    // own): making 152 of them was nearly half of the run. Worker processes, not threads:
    // threads of one process share BroadcastChannel, and the TV tests heard each other.
    pool: 'vmForks',
    setupFiles: ['./src/test/setup.ts'],
    // (Many files run at once: on a busy machine, a page can take seconds to settle.)
    testTimeout: 20_000,
    // (Stylesheets are empty in the tests, but for the styles' own: accent.test.ts reads them.)
    css: { include: [/themes\/(chart|receiver)\.css/] },
  },
})
