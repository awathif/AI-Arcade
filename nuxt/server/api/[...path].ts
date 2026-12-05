const readablePaths = [
  /^health$/,
  /^me$/,
  /^leaderboard\/(?:mystery|kitchen|quiz)$/,
  /^games\/(?:mystery|quiz)\/games\/[A-Za-z0-9_-]+$/,
  /^games\/kitchen\/orders\/[A-Za-z0-9_-]+(?:\/(?:progress|status))?$/,
]
const writablePaths = [
  /^auth\/(?:register|login|logout|logout-everywhere|forgot|reset|refresh|change-password|change-username)$/,
  /^games\/mystery\/games(?:\/[A-Za-z0-9_-]+\/(?:ask|search|files|accuse|confirm|stream|actions\/(?:interrogate(?:\/stream)?|search_room|consult_files|compare_alibis|accuse)))?$/,
  /^games\/kitchen\/orders$/,
  /^games\/quiz\/games(?:\/[A-Za-z0-9_-]+\/(?:next|answer|finish|finish-round))?$/,
]

export default defineEventHandler(async (event) => {
  setResponseHeader(event, 'cache-control', 'no-store')
  const path = String(event.context.params?.path || '').replace(/^\/+|\/+$/g, '')
  const method = getMethod(event)
  const allowed = (method === 'GET' && readablePaths.some(pattern => pattern.test(path)))
    || (method === 'POST' && writablePaths.some(pattern => pattern.test(path)))
    || (method === 'DELETE' && path === 'auth/account')
  if (!allowed) {
    setResponseStatus(event, 404)
    return { message: 'That route is not available.', code: 404 }
  }
  const config = useRuntimeConfig(event)
  const headers = new Headers()
  const contentType = getHeader(event, 'content-type')
  const cookie = getHeader(event, 'cookie')
  if (contentType) headers.set('content-type', contentType)
  if (cookie) headers.set('cookie', cookie)
  let body: BodyInit | undefined
  if (!['GET', 'HEAD'].includes(method)) body = await readRawBody(event, false) as BodyInit
  try {
    const upstream = await fetch(`${config.gatewayBaseURL}/api/${path}`, { method, headers, body, redirect: 'manual' })
    setResponseStatus(event, upstream.status)
    for (const name of ['content-type', 'cache-control', 'retry-after', 'x-request-id', 'strict-transport-security']) {
      const value = upstream.headers.get(name)
      if (value) setResponseHeader(event, name, value)
    }
    const cookies = upstream.headers.getSetCookie?.() || []
    if (cookies.length) setResponseHeader(event, 'set-cookie', cookies)
    if (upstream.headers.get('content-type')?.startsWith('text/event-stream') && upstream.body) {
      return sendStream(event, upstream.body)
    }
    const text = await upstream.text()
    if (upstream.headers.get('content-type')?.includes('application/json')) {
      try { return JSON.parse(text) } catch { return { message: 'Invalid gateway response.' } }
    }
    return text
  } catch (error) {
    if (error && typeof error === 'object' && 'statusCode' in error) throw error
    setResponseStatus(event, 503)
    return { message: 'The arcade gateway is not running.', code: 503 }
  }
})
