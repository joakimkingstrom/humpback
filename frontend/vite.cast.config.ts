import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The games on a Chromecast (src/cast/games.tsx): the TV window's view of a game, built after the
// app as one script and one stylesheet beside the receiver (dist/cast/games.js, games.css). The
// font goes inside the stylesheet, so a copy of the receiver elsewhere (the website's) needs
// these two files and the receiver's own, nothing more.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  publicDir: false,
  build: {
    outDir: 'dist/cast',
    emptyOutDir: false,
    sourcemap: false,
    assetsInlineLimit: 1_000_000,
    lib: {
      entry: 'src/cast/games.tsx',
      name: 'humpbackGames',
      formats: ['iife'],
      fileName: () => 'games.js',
      cssFileName: 'games',
    },
  },
})
