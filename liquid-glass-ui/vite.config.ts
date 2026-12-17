import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type ProxyOptions } from 'vite'

// Two pages, two backends, one dev server.
//
//   /            the ARGUS web UI   → proxied to `python run.py`        (argus/web/app.py,  :8000)
//   /demo.html   the ARGUS demo UI  → proxied to `python demo/run.py`   (demo/backend.py,   :7860)
//
// The backends are used exactly as they ship: no CORS changes, no new endpoints. The browser
// only ever talks to this origin, and Vite forwards `/api/*` and `/demo-api/*` (rewritten to
// `/api/*`) to the right server. The same proxy is used by `vite preview` for the built app.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const argusTarget = env.ARGUS_API_TARGET || 'http://127.0.0.1:8000'
  const demoTarget = env.ARGUS_DEMO_API_TARGET || 'http://127.0.0.1:7860'

  const proxy: Record<string, ProxyOptions> = {
    '/api': { target: argusTarget, changeOrigin: true },
    '/demo-api': {
      target: demoTarget,
      changeOrigin: true,
      rewrite: (path) => path.replace(/^\/demo-api/, '/api'),
    },
  }

  return {
    plugins: [tailwindcss(), react()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: { host: '127.0.0.1', port: Number(env.PORT || 5173), proxy },
    preview: { host: '127.0.0.1', port: Number(env.PREVIEW_PORT || 4173), proxy },
    build: {
      rollupOptions: {
        input: {
          main: fileURLToPath(new URL('./index.html', import.meta.url)),
          demo: fileURLToPath(new URL('./demo.html', import.meta.url)),
        },
      },
    },
  }
})
