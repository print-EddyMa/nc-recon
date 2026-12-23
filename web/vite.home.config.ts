// The public home page (web/home/), served at /. Built by deploy/home/build_front.py.
// Kept apart from the app: none of its libraries or styles reach /app/.
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const here = new URL('.', import.meta.url).pathname

export default defineConfig({
  root: `${here}home`,
  base: '/',
  publicDir: false,
  plugins: [
    react(),
    {
      name: 'p5-quiet',
      enforce: 'pre',
      resolveId: (id) => (/\/fes-[\w-]+\.js$/.test(id) ? `${here}home/p5-quiet.js` : null),
    },
  ],
  build: {
    outDir: `${here}dist-home`,
    emptyOutDir: false,
    assetsDir: 'assets/home', // the Worker lets browsers keep these for good
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 900,
  },
})
