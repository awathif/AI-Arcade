export default defineNuxtRouteMiddleware(async (to) => {
  if (to.path === '/login' || to.path === '/reset') return
  try {
    await useRequestFetch()('/api/me')
  } catch {
    return navigateTo('/login')
  }
})
