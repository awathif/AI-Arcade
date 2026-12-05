export default defineNuxtConfig({
  compatibilityDate: '2026-12-04',
  devtools: { enabled: false },
  css: ['~/assets/main.css'],
  runtimeConfig: {
    gatewayBaseURL: process.env.GATEWAY_URL || 'http://127.0.0.1:8000',
  },
  app: {
    head: {
      title: 'AI Arcade — three worlds, one player',
      meta: [{ name: 'viewport', content: 'width=device-width, initial-scale=1' }],
    },
  },
})
