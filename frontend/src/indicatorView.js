export const defaultWindows = Object.freeze({ short: 5, long: 20 })
export const indicatorColors = Object.freeze({ short: '#7258b3', long: '#b45612' })

export function validateWindows(short, long) {
  const errors = { short: '', long: '' }
  const values = { short, long }
  for (const field of ['short', 'long']) {
    const text = String(values[field])
    if (typeof values[field] === 'boolean' || !/^[1-9]\d{0,2}$/.test(text) || Number(text) > 500) {
      errors[field] = 'Enter a whole number from 1 to 500.'
    }
  }
  if (!errors.short && !errors.long && Number(short) >= Number(long)) {
    errors.long = 'Long window must be greater than short window.'
  }
  return { errors, valid: !errors.short && !errors.long, short: Number(short), long: Number(long) }
}

export function plainDecimal(value) {
  if (!Number.isFinite(value)) throw new Error('Invalid candle value.')
  if (value === 0) return '0'
  const [coefficient, exponent = '0'] = String(value).toLowerCase().split('e')
  const negative = coefficient.startsWith('-')
  const unsigned = negative ? coefficient.slice(1) : coefficient
  const [whole, fraction = ''] = unsigned.split('.')
  const digits = whole + fraction
  const position = whole.length + Number(exponent)
  let result
  if (position <= 0) result = `0.${'0'.repeat(-position)}${digits}`
  else if (position >= digits.length) result = digits + '0'.repeat(position - digits.length)
  else result = `${digits.slice(0, position)}.${digits.slice(position)}`
  if (result.includes('.')) result = result.replace(/0+$/, '').replace(/\.$/, '')
  return negative ? `-${result}` : result
}

export function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`
  if (value !== null && typeof value === 'object') {
    return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(',')}}`
  }
  return JSON.stringify(value)
}

export async function contentHash(value) {
  const bytes = new TextEncoder().encode(canonicalJson(value))
  const digest = await globalThis.crypto.subtle.digest('SHA-256', bytes)
  return [...new Uint8Array(digest)].map(byte => byte.toString(16).padStart(2, '0')).join('')
}

export function candleInput(candles) {
  const timestamp = value => new Date(value).toISOString().replace('.000Z', 'Z')
  return {
    candles: candles.map(row => ({
      timestamp: timestamp(row.timestamp),
      open: plainDecimal(row.open), high: plainDecimal(row.high), low: plainDecimal(row.low),
      close: plainDecimal(row.close), volume: row.volume === null ? null : plainDecimal(row.volume),
    })),
    metadata: candles.map(row => ({ ...row.metadata, timestamp: timestamp(row.metadata.timestamp) })),
  }
}

export function indicatorChartData(result) {
  const rows = result?.rows ?? []
  const completed = rows.filter(row => row.is_complete)
  const point = (row, field) => ({ time: Date.parse(row.timestamp) / 1000, value: row[field] })
  return {
    short: completed.filter(row => row.short_sma !== null).map(row => point(row, 'short_sma')),
    long: completed.filter(row => row.long_sma !== null).map(row => point(row, 'long_sma')),
    markers: completed.filter(row => ['upward', 'downward'].includes(row.crossover)).map(row => ({
      time: Date.parse(row.timestamp) / 1000,
      position: row.crossover === 'upward' ? 'belowBar' : 'aboveBar',
      color: row.crossover === 'upward' ? indicatorColors.short : indicatorColors.long,
      shape: row.crossover === 'upward' ? 'arrowUp' : 'arrowDown',
      text: row.crossover === 'upward' ? 'Upward' : 'Downward',
    })),
  }
}

export function indicatorValue(value) {
  return value === null ? 'Unavailable' : String(value)
}

function matchesContext(result, context, fingerprints, generation) {
  const same = ['symbol', 'interval', 'source', 'data_mode', 'as_of', 'short_window', 'long_window']
    .every(key => result[key] === context[key])
  const expectedReplay = context.mode === 'replay' ? {
    start: context.start, end: context.end, position: context.position,
    observation_id: context.observation_id ?? null,
  } : null
  return same && result.generation === generation && result.candle_fingerprint === fingerprints.candle
    && canonicalJson(result.replay) === canonicalJson(expectedReplay)
    && result.input_fingerprint === fingerprints.input && result.context_fingerprint === fingerprints.context
    && Array.isArray(result.rows) && result.rows.length === context.candles.length
    && result.rows.every((row, index) => Date.parse(row.timestamp) === Date.parse(context.candles[index].timestamp)
      && row.is_complete === context.candles[index].metadata.is_complete
      && row.coverage === context.candles[index].metadata.coverage
      && row.observed_minutes === context.candles[index].metadata.observed_minutes
      && row.expected_minutes === context.candles[index].metadata.expected_minutes
      && /^[a-f0-9]{64}$/.test(row.input_fingerprint)
      && row.short_window === context.short_window && row.long_window === context.long_window
      && [row.short_sma, row.long_sma].every(value => value === null || Number.isFinite(value))
      && ['unset', 'below', 'above'].includes(row.side)
      && ['none', 'upward', 'downward'].includes(row.crossover)
      && (row.is_complete || (row.short_sma === null && row.long_sma === null && row.crossover === 'none')))
}

export function createIndicatorRequests({ fetcher = globalThis.fetch, hash = contentHash, receive, status }) {
  let active
  let generation = 0

  function retire() {
    generation += 1
    active?.abort()
    active = undefined
    receive(null)
  }

  async function load(context) {
    retire()
    const controller = new AbortController()
    active = controller
    const requestGeneration = generation
    const current = () => active === controller && !controller.signal.aborted
    status('Loading confirmed SMA values.')
    try {
      const fingerprint = await hash(candleInput(context.candles))
      if (!current()) return
      const replay = context.mode === 'replay' ? {
        start: context.start, end: context.end, position: context.position,
        observation_id: context.observation_id ?? null,
      } : null
      const [input, contextFingerprint] = await Promise.all([
        hash({ candle_fingerprint: fingerprint, short_window: context.short_window, long_window: context.long_window }),
        hash({
          symbol: context.symbol, interval: context.interval, source: context.source, data_mode: context.data_mode,
          as_of: context.as_of, generation: requestGeneration, replay,
        }),
      ])
      if (!current()) return
      const query = new URLSearchParams({
        mode: context.mode, symbol: context.symbol, interval: context.interval,
        short_window: context.short_window, long_window: context.long_window,
        as_of: context.as_of, generation: requestGeneration,
      })
      if (context.mode === 'replay') {
        for (const key of ['source', 'start', 'end', 'position']) query.set(key, context[key])
        if (context.observation_id !== null && context.observation_id !== undefined) {
          query.set('observation_id', context.observation_id)
        }
      }
      const response = await fetcher(`/api/indicators/values?${query}`, {
        cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
      })
      if (!response.ok) throw new Error('Indicator values unavailable.')
      const result = await response.json()
      if (!current()) return
      if (!matchesContext(result, context, { candle: fingerprint, input, context: contextFingerprint }, requestGeneration)) {
        status('SMA values are unavailable for the current chart context.')
        return
      }
      receive(result)
      status('')
    } catch {
      if (current()) status('Confirmed SMA values are unavailable. Apply windows to try again.')
    }
  }

  return { load, retire }
}
