export function apiMessage(error: any): string {
  const retry = Number(error?.response?.headers?.get?.('retry-after') || error?.data?.retry_after || 0)
  const message = error?.data?.message || error?.data?.detail || 'The game could not complete that action.'
  return error?.statusCode === 429 || error?.status === 429
    ? `${message} Try again in ${Math.max(1, retry)} seconds.`
    : message
}

export function safeKey(game: string): string {
  return `ai-arcade:${game}:current`
}
