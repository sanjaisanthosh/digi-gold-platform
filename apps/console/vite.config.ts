import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

function resolveProxyTarget(rawTarget?: string): string {
  const value = rawTarget?.trim() || 'http://localhost:8000'
  try {
    return new URL(value).origin
  } catch {
    return value.replace(/\/+$/, '')
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiProxyTarget = resolveProxyTarget(env.VITE_API_PROXY_TARGET)

  return {
    plugins: [react(), tailwindcss()],
    // The shared React, router and antd chunk and the rich text editor (loaded only in the
    // page editor) are each just over the default 500 kB.
    build: { chunkSizeWarningLimit: 800 },
    server: {
      port: 5174,
      // In development the API runs separately; proxying keeps requests same-origin.
      proxy: {
        '/api': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        '/media': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
      },
    },
  }
})
