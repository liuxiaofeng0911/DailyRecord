import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

const pkg = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf-8'))

export default defineConfig(({ mode }) => {
  // 本地调试的端口与后端地址优先取仓库根 .env（不入库），仓库内只保留通用默认值
  const rootEnv = loadEnv(mode, fileURLToPath(new URL('..', import.meta.url)), '')
  const devPort = Number(process.env.VITE_DEV_PORT || rootEnv.VITE_DEV_PORT || 5173)
  const apiTarget = process.env.VITE_API_TARGET || `http://localhost:${rootEnv.API_PORT || 8000}`
  const immichTarget = `http://localhost:${rootEnv.IMMICH_PORT || 2283}`
  const apiProxy = {
    '/api': {
      target: apiTarget,
      // 保留浏览器 Host，后端要拿它和 Origin 比对做同源校验（防 CSRF）
      changeOrigin: false,
      rewrite: (path) => path.replace(/^\/api/, ''),
    },
    '/immich': {
      target: immichTarget,
      changeOrigin: true,
      rewrite: (path) => path.replace(/^\/immich/, ''),
    },
  }

  return {
    plugins: [
      vue(),
      VitePWA({
        // 有新版本时先提示，用户确认后刷新，避免写记录中途被强制刷新
        registerType: 'prompt',
        injectRegister: 'auto',
        includeAssets: ['icons/apple-touch-icon-180.png'],
        manifest: {
          name: '每日记录',
          short_name: '每日记录',
          description: '给每天的照片写说明，让十年后还能找回那天。',
          lang: 'zh-CN',
          start_url: '/',
          scope: '/',
          display: 'standalone',
          background_color: '#0f1115',
          theme_color: '#0f1115',
          icons: [
            { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
            { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png' },
            {
              src: '/icons/icon-maskable-512.png',
              sizes: '512x512',
              type: 'image/png',
              purpose: 'maskable',
            },
          ],
        },
        workbox: {
          // 只预缓存前端静态资源；/api 与照片流一律走网络，不把私密数据写进缓存
          globPatterns: ['**/*.{js,css,html,png,svg,woff2}'],
          // 主包约 3MB（含 ECharts 等），放宽预缓存体积上限
          maximumFileSizeToCacheInBytes: 4 * 1024 * 1024,
          navigateFallback: '/index.html',
          navigateFallbackDenylist: [/^\/api\//, /^\/immich\//],
          cleanupOutdatedCaches: true,
          runtimeCaching: [],
        },
        devOptions: { enabled: false },
      }),
    ],
    define: {
      __APP_VERSION__: JSON.stringify(process.env.VITE_APP_VERSION || pkg.version),
    },
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    css: {
      preprocessorOptions: {
        less: { javascriptEnabled: true },
      },
    },
    server: {
      port: devPort,
      strictPort: true,
      proxy: apiProxy,
    },
    // 本地用生产构建验证（含 service worker）时同样代理到后端
    preview: {
      proxy: apiProxy,
    },
    build: {
      outDir: 'dist',
      chunkSizeWarningLimit: 1500,
    },
  }
})
