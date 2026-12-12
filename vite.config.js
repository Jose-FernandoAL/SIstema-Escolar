import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxy = {
    '/api': 'http://127.0.0.1:8000',
    '/realtime-live': {
      target: 'http://127.0.0.1:8001',
      rewrite: path => path.replace(/^\/realtime-live/, ''),
    },
  }

  return {
    plugins: [react()],
    define: {
      // The Realtime URL is public; NEON_REALTIME_SECRET stays on the server.
      'import.meta.env.VITE_NEON_REALTIME_URL': JSON.stringify(env.VITE_NEON_REALTIME_URL || env.NEON_REALTIME_URL),
    },
    server: { proxy },
    preview: {
      host: '0.0.0.0',
      port: 4173,
      strictPort: true,
      allowedHosts: ['.trycloudflare.com'],
      proxy,
    },
  }
})
