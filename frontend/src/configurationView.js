import { candleInput, canonicalJson, contentHash } from './indicatorView.js'

const scopeFields = ['chart_key', 'source', 'data_mode', 'symbol', 'interval']
const colors = ['#1e6eaa', '#973d6e', '#386c2d', '#9a5b0a', '#4d5b9c', '#79513c']

export function configurationScope(context, chartKey) {
  return {
    chart_key: chartKey, source: context.source, data_mode: context.data_mode,
    symbol: context.symbol, interval: context.interval,
  }
}

export async function chartConfigurationKey(context, hash = contentHash) {
  const identity = Object.fromEntries(['source', 'data_mode', 'symbol', 'interval'].map(key => [key, context[key]]))
  return `primary-${(await hash(identity)).slice(0, 32)}`
}

export function validateConfiguration(draft, types) {
  const errors = { type: '', name: '', window: '' }
  const descriptor = types.find(item => item.type === draft.type)
  if (!descriptor) errors.type = 'Choose an available indicator type.'
  const name = draft.name.trim()
  if (!name || Array.from(name).length > 64 || Array.from(name).some(character => character !== ' ' && /[\p{C}\p{Z}]/u.test(character))) {
    errors.name = 'Enter a printable name from 1 to 64 characters.'
  }
  const text = String(draft.window)
  if (typeof draft.window === 'boolean' || !/^[1-9]\d{0,2}$/.test(text) || Number(text) > 500) {
    errors.window = 'Enter a whole number from 1 to 500.'
  }
  return { valid: !Object.values(errors).some(Boolean), errors, name, settings: { window: Number(text) } }
}

export function configurationColor(key, keys = []) {
  const orderedIndex = [...keys].sort().indexOf(key)
  const index = orderedIndex >= 0 ? orderedIndex % colors.length
    : Array.from(key).reduce((sum, character) => sum + character.codePointAt(0), 0) % colors.length
  return colors[index]
}

export function configuredSeriesPoints(result) {
  return result.rows.filter(row => row.is_complete && row.value !== null)
    .map(row => ({ time: Date.parse(row.timestamp) / 1000, value: row.value }))
}

function matchesScope(value, scope) {
  return scopeFields.every(field => value[field] === scope[field])
}

function validConfiguration(value, scope) {
  return matchesScope(value, scope) && typeof value.configuration_id === 'string'
    && typeof value.configuration_key === 'string' && Number.isInteger(value.configuration_version)
    && value.configuration_version > 0 && typeof value.name === 'string' && typeof value.enabled === 'boolean'
    && Number.isInteger(value.settings?.window) && value.settings.window >= 1 && value.settings.window <= 500
    && value.settings_version === 1 && typeof value.indicator_type === 'string' && value.indicator_type.length > 0
}

export function createConfigurationRequests({ fetcher = globalThis.fetch, receive, status, pending }) {
  let scope
  let generation = 0
  let listing
  let writing
  const requestIds = new Map()

  function retireWrite() {
    writing?.abort()
    writing = undefined
    pending(false)
  }

  function retire() {
    generation += 1
    listing?.abort()
    listing = undefined
    retireWrite()
    scope = undefined
    receive([])
  }

  async function load(nextScope) {
    retire()
    scope = nextScope
    const controller = new AbortController()
    listing = controller
    const selection = generation
    status('Loading saved indicators.')
    try {
      const query = new URLSearchParams({ ...nextScope, generation: selection })
      const response = await fetcher(`/api/indicators/configurations?${query}`, {
        cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
      })
      if (!response.ok) throw new Error('Storage unavailable.')
      const body = await response.json()
      if (listing !== controller || controller.signal.aborted) return
      if (!matchesScope(body, nextScope) || body.generation !== selection || !Array.isArray(body.configurations)
        || !body.configurations.every(item => validConfiguration(item, nextScope))) {
        throw new Error('Unexpected saved configurations.')
      }
      receive(body.configurations)
      status('')
    } catch {
      if (listing === controller && !controller.signal.aborted) status('Saved indicators are unavailable. Reload to try again.')
    }
  }

  async function save(payload, existing = null) {
    if (!scope || writing) return false
    const selectedScope = scope
    const selection = generation
    const body = existing ? { ...selectedScope, ...payload, expected_version: existing.configuration_version }
      : { ...selectedScope, ...payload }
    const route = existing ? `/api/indicators/configurations/${encodeURIComponent(existing.configuration_id)}`
      : '/api/indicators/configurations'
    const signature = canonicalJson({ route, body })
    const requestId = requestIds.get(signature) ?? globalThis.crypto.randomUUID()
    requestIds.set(signature, requestId)
    const controller = new AbortController()
    writing = controller
    pending(true)
    try {
      const response = await fetcher(route, {
        method: existing ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...body, request_id: requestId }),
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
      })
      if (writing !== controller || controller.signal.aborted || generation !== selection) return false
      if (!response.ok) {
        status(response.status === 409
          ? 'The name or saved version conflicts with current settings. Reload saved indicators and review the change.'
          : 'The indicator could not be saved. Check its settings and try again.')
        return false
      }
      const saved = await response.json()
      if (writing !== controller || controller.signal.aborted || generation !== selection) return false
      if (!validConfiguration(saved, selectedScope) || saved.request_id !== requestId
        || saved.name !== body.name || saved.enabled !== body.enabled
        || canonicalJson(saved.settings) !== canonicalJson(body.settings)
        || (existing && (saved.configuration_key !== existing.configuration_key
          || saved.configuration_version !== existing.configuration_version + 1
          || saved.configuration_id === existing.configuration_id || saved.indicator_type !== existing.indicator_type))
        || (!existing && (saved.configuration_version !== 1 || saved.indicator_type !== body.indicator_type))) {
        status('The save result does not match the active configuration. Reload saved indicators.')
        return false
      }
      requestIds.delete(signature)
      writing = undefined
      pending(false)
      await load(selectedScope)
      return generation === selection + 1 && scope === selectedScope
    } catch {
      if (writing === controller && !controller.signal.aborted) {
        status('The save outcome is unavailable. Retrying the same settings will reuse its request ID.')
      }
      return false
    } finally {
      if (writing === controller) {
        writing = undefined
        pending(false)
      }
    }
  }

  return { load, save, retire, retireWrite }
}

export function createConfiguredValueRequests({ fetcher = globalThis.fetch, hash = contentHash, receive, status }) {
  let active
  let generation = 0

  function retire() {
    generation += 1
    active?.abort()
    active = undefined
    receive([])
    status('')
  }

  async function load(context, configurations) {
    retire()
    const selected = configurations.filter(item => item.enabled)
    if (!selected.length) return
    const scope = configurationScope(context, context.chart_key ?? selected[0].chart_key)
    if (!selected.every(configuration => matchesScope(configuration, scope))) {
      status('Saved indicator settings do not match the current chart context.')
      return
    }
    const controller = new AbortController()
    active = controller
    const selection = generation
    const current = () => active === controller && !controller.signal.aborted
    const results = new Map()
    try {
      const candleFingerprint = await hash(candleInput(context.candles))
      if (!current()) return
      await Promise.all(selected.map(async configuration => {
        const replay = context.mode === 'replay' ? {
          start: context.start, end: context.end, position: context.position,
          observation_id: context.observation_id ?? null,
        } : null
        const publicContext = {
          symbol: context.symbol, interval: context.interval, source: context.source, data_mode: context.data_mode,
          as_of: context.as_of, generation: selection, replay,
          chart_key: configuration.chart_key, configuration_id: configuration.configuration_id,
          configuration_key: configuration.configuration_key, configuration_version: configuration.configuration_version,
        }
        const [inputFingerprint, contextFingerprint] = await Promise.all([
          hash({
            candle_fingerprint: candleFingerprint, type: configuration.indicator_type, type_version: 1,
            calculation_version: 1, settings_version: configuration.settings_version, settings: configuration.settings,
          }),
          hash(publicContext),
        ])
        if (!current()) return
        const query = new URLSearchParams({
          mode: context.mode, symbol: context.symbol, interval: context.interval,
          source: context.source, data_mode: context.data_mode, as_of: context.as_of, generation: selection,
          chart_key: configuration.chart_key, configuration_id: configuration.configuration_id,
          configuration_version: configuration.configuration_version,
        })
        if (replay) {
          for (const field of ['start', 'end', 'position']) query.set(field, replay[field])
          if (replay.observation_id !== null) query.set('observation_id', replay.observation_id)
        }
        const response = await fetcher(`/api/indicators/values?${query}`, {
          cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
        })
        if (!response.ok) throw new Error('Indicator values unavailable.')
        const result = await response.json()
        if (!current()) return
        const matches = Object.entries(publicContext).every(([key, value]) => canonicalJson(result[key]) === canonicalJson(value))
          && result.type === configuration.indicator_type && result.type_version === 1
          && result.calculation_version === 1 && result.settings_version === configuration.settings_version
          && canonicalJson(result.settings) === canonicalJson(configuration.settings)
          && result.units === 'price' && result.candle_fingerprint === candleFingerprint
          && result.input_fingerprint === inputFingerprint && result.context_fingerprint === contextFingerprint
          && Array.isArray(result.rows) && result.rows.length === context.candles.length
          && result.rows.every((row, index) => Date.parse(row.timestamp) === Date.parse(context.candles[index].timestamp)
            && ['is_complete', 'coverage', 'observed_minutes', 'expected_minutes']
              .every(field => row[field] === context.candles[index].metadata[field])
            && (row.value === null || Number.isFinite(row.value))
            && (row.is_complete || row.value === null) && /^[a-f0-9]{64}$/.test(row.input_fingerprint))
        if (!matches) throw new Error('Indicator context changed.')
        results.set(configuration.configuration_key, { ...result, configuration })
        receive(selected.map(item => results.get(item.configuration_key)).filter(Boolean))
      }))
      if (current()) status('')
    } catch {
      if (current()) status('Some saved indicator values are unavailable for the current chart context.')
    }
  }

  return { load, retire }
}
