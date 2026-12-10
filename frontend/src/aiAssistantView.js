const timeout = 15000

export function selectionFromContext(prepared) {
  const account = prepared?.context?.simulated_account
  const market = prepared?.context?.market
  if (!prepared?.context_version || !account?.account_id || !market?.run_id
    || !Number.isInteger(market?.candle_index)) throw new Error('invalid_assistant_context')
  return {
    account_id: account.account_id,
    run_id: market.run_id,
    candle_index: market.candle_index,
  }
}

export function captureRenderedChart(chart, metadata) {
  if (!chart || typeof chart.takeScreenshot !== 'function') throw new Error('chart_unavailable')
  const canvas = chart.takeScreenshot(true, false)
  const dataUrl = canvas?.toDataURL?.('image/png')
  if (typeof dataUrl !== 'string' || !dataUrl.startsWith('data:image/png;base64,') || dataUrl.length < 64) {
    throw new Error('chart_capture_failed')
  }
  return { image_data_url: dataUrl, metadata: { ...metadata } }
}

export function boundedTranscript(value) {
  if (typeof value !== 'string') return null
  const text = value.trim()
  if (!text || text.length > 2000 || /[\p{C}]/u.test(text)) return null
  return text
}

export function transcriptFromRealtimeEvent(value) {
  let event
  try {
    event = typeof value === 'string' ? JSON.parse(value) : value
  } catch {
    return null
  }
  if (!event || typeof event !== 'object') return null
  const text = boundedTranscript(event.transcript)
  if (event.type === 'conversation.item.input_audio_transcription.completed' && text) {
    return { role: 'user', text }
  }
  if (['response.audio_transcript.done', 'response.output_audio_transcript.done'].includes(event.type)
    && text) return { role: 'assistant', text }
  return null
}

async function jsonRequest(path, options = {}) {
  let response
  try {
    response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(timeout), ...options })
  } catch {
    throw new Error('assistant_unavailable')
  }
  let result
  try {
    result = await response.json()
  } catch {
    throw new Error('assistant_unavailable')
  }
  if (!response.ok) {
    const code = result?.detail?.code
    throw new Error(typeof code === 'string' ? code : 'assistant_unavailable')
  }
  return result
}

export const assistantApi = {
  status: () => jsonRequest('/api/ai/status'),
  context: () => jsonRequest('/api/ai/context'),
  decision: selection => jsonRequest('/api/ai/decision', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(selection),
  }),
  cycle: (prepared, requestId) => jsonRequest('/api/ai/bot-cycles', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...selectionFromContext(prepared), request_id: requestId,
      context_version: prepared.context_version }),
  }),
  chat: (prepared, question) => jsonRequest('/api/ai/chat', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...selectionFromContext(prepared), question }),
  }),
  vision: (prepared, capture) => jsonRequest('/api/ai/vision', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...selectionFromContext(prepared), ...capture }),
  }),
  audio: (prepared, sdp) => jsonRequest('/api/ai/audio/session', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...selectionFromContext(prepared), sdp }),
  }),
}
