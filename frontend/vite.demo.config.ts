import { renameSync, rmSync } from 'node:fs'
import { resolve } from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// The demo (demo/): the app with its API mocked in the browser, built on its own into
// dist-demo/ (`npm run build:demo`), with the app's public files (icons, fonts). Built from
// here (Tailwind finds the app's classes under the root), its page moved to the top after.
const pageToTop: Plugin = {
  name: 'demo-page-to-top',
  closeBundle() {
    const out = resolve(__dirname, 'dist-demo')
    renameSync(resolve(out, 'demo/index.html'), resolve(out, 'index.html'))
    rmSync(resolve(out, 'demo'), { recursive: true, force: true })
  },
}

export default defineConfig({
  mode: 'demo',
  plugins: [react(), tailwindcss(), pageToTop],
  build: {
    outDir: 'dist-demo',
    emptyOutDir: true,
    sourcemap: false,
    rollupOptions: { input: resolve(__dirname, 'demo/index.html') },
  },
})
