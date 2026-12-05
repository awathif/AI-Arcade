import { apiMessage } from './arcade'

export async function streamSuspectReply(
  url: string,
  body: { suspect_id: string, question: string },
  onToken: (token: string) => void,
  signal: AbortSignal,
) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(apiMessage({ statusCode: response.status, response, data }))
  }
  if (!response.body)
    throw new Error('The suspect did not send a reply.')

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    do {
      const { value, done } = await reader.read()
      if (done)
        throw new Error('The suspect reply ended early. Open the saved case to check the last turn.')
      buffer += value
      let boundary: RegExpExecArray | null
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const lines = buffer.slice(0, boundary.index).split(/\r?\n/)
        buffer = buffer.slice(boundary.index + boundary[0].length)
        const event = lines.find(line => line.startsWith('event:'))?.slice(6).trim()
        const data = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5)).join('\n')
        if (event === 'done')
          return
        if (!data)
          continue
        const payload = JSON.parse(data)
        if (event === 'error')
          throw new Error(apiMessage({ statusCode: payload.code, data: payload }))
        if (typeof payload.token === 'string')
          onToken(payload.token)
      }
    } while (true)
  } finally {
    await reader.cancel().catch(() => {})
  }
}
