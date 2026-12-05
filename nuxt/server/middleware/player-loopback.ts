export default defineEventHandler((event) => {
  if (process.env.ARCADE_PLAYER !== '1') return

  const host = '127.0.0.1:' + process.env.NITRO_PORT
  const origin = getHeader(event, 'origin')
  if (getHeader(event, 'host') !== host
    || (origin && origin !== 'http://' + host)
    || getHeader(event, 'sec-fetch-site') === 'cross-site') {
    throw createError({ statusCode: 403, statusMessage: 'Open AI Arcade from the launcher.' })
  }
})

