export const backtestLabel = 'Historical backtest \u2014 simulated'
export const defaultBacktestSettings = Object.freeze({ short_window: '5', long_window: '20', initial_cash: '10000', entry_quantity: '10' })
export const backtestPages = ['candles', 'equity', 'decisions', 'orders', 'fills']
const hashPattern = /^[a-f0-9]{64}$/
const idPattern = /^[1-9]\d{0,18}$/

function opaqueId(value) {
  return typeof value === 'string' && idPattern.test(value) && BigInt(value) <= 9223372036854775807n
}

function cashText(value) {
  if (typeof value !== 'string' || value.length > 128 || !/^(0|[1-9]\d{0,9})(\.\d+)?$/.test(value)) return null
  const [whole, fractional = ''] = value.split('.')
  if (!/[1-9]/.test(whole + fractional) || BigInt(whole) > 1000000000n || (whole === '1000000000' && /[1-9]/.test(fractional))) return null
  const tail = fractional.replace(/0+$/, '')
  return whole + (tail ? `.${tail}` : '')
}

export function validateBacktestSettings(draft) {
  const errors = { short_window: '', long_window: '', initial_cash: '', entry_quantity: '' }
  const integer = (value, maximum) => typeof value !== 'boolean' && /^[1-9]\d*$/.test(String(value)) && String(value).length <= 7 && Number(value) <= maximum
  for (const key of ['short_window', 'long_window']) {
    if (!integer(draft[key], 500)) errors[key] = 'Enter a whole number from 1 to 500.'
  }
  if (!errors.short_window && !errors.long_window && Number(draft.short_window) >= Number(draft.long_window)) {
    errors.long_window = 'The long SMA window must be larger than the short window.'
  }
  const cash = cashText(draft.initial_cash)
  if (cash === null) errors.initial_cash = 'Enter positive USD cash no greater than 1,000,000,000.'
  if (!integer(draft.entry_quantity, 1000000)) errors.entry_quantity = 'Enter whole shares from 1 to 1,000,000.'
  return { valid: !Object.values(errors).some(Boolean), errors, settings: {
    short_window: Number(draft.short_window), long_window: Number(draft.long_window),
    initial_cash: cash, entry_quantity: Number(draft.entry_quantity), fee: '0', slippage: '0',
  } }
}

export function backtestDisplay(value) {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : 'Unavailable'
}

export function backtestExact(row, field) {
  const value = row?.[field]
  const numerator = value?.numerator ?? row?.[`${field}_num`]
  const denominator = value?.denominator ?? row?.[`${field}_den`]
  if (numerator == null || denominator == null) return 'Unavailable'
  return denominator === '1' ? numerator : `${numerator}/${denominator}`
}

export function backtestDatasetEvidence(dataset) {
  const historical = dataset?.origin_type === 'historical_yahoo'
  const metadata = dataset?.metadata ?? {}
  return {
    historical,
    origin: historical ? 'Yahoo Finance historical snapshot' : 'Constructed',
    state: historical ? 'Static snapshot \u2014 not live' : 'Constructed test data',
    injectedFixture: historical && metadata.injected_fixture === true,
    libraryVersion: backtestDisplay(metadata.library_version),
    corporateActionPolicy: backtestDisplay(metadata.corporate_action_policy),
    corporateActionFields: Array.isArray(metadata.actions_columns_present) ? metadata.actions_columns_present.join(', ') || 'None returned' : 'Unavailable',
    corporateActionCount: Array.isArray(metadata.corporate_actions) ? String(metadata.corporate_actions.length) : 'Unavailable',
    missingBarPolicy: backtestDisplay(metadata.missing_bar_policy),
    missingSessions: Array.isArray(metadata.missing_sessions) ? metadata.missing_sessions.join(', ') || 'None' : 'Unavailable',
    snapshotLimitation: backtestDisplay(metadata.snapshot_limitation),
    volumePolicy: backtestDisplay(metadata.volume_policy),
  }
}

export function backtestCurvePoints(rows) {
  const equity = []
  const drawdown = []
  for (const row of rows) {
    const time = Date.parse(row.valuation_time_utc) / 1000
    if (!Number.isFinite(time) || !Number.isFinite(row.chart_value) || !Number.isFinite(row.chart_drawdown_value)
      || (equity.length && time <= equity.at(-1).time)) throw new Error('Curve data unavailable')
    equity.push({ time, value: row.chart_value })
    drawdown.push({ time, value: row.chart_drawdown_value })
  }
  return { equity, drawdown }
}

export function backtestMarketChart(candles, decisions) {
  const price = []
  const short = []
  const long = []
  const markers = []
  const byIndex = new Map()
  for (const row of candles) {
    const time = Date.parse(row.timestamp_utc) / 1000
    const end = Date.parse(row.end_time_utc) / 1000
    const availableAt = Date.parse(row.available_at_utc) / 1000
    const values = [row.chart_open, row.chart_high, row.chart_low, row.chart_close]
    if (!Number.isInteger(row.candle_index) || row.candle_index < 0 || byIndex.has(row.candle_index) || ![1, true].includes(row.is_complete)
      || !Number.isFinite(time) || !Number.isFinite(end) || !Number.isFinite(availableAt) || !(time < end && end <= availableAt)
      || values.some(value => !Number.isFinite(value))
      || row.chart_low > Math.min(row.chart_open, row.chart_close)
      || row.chart_high < Math.max(row.chart_open, row.chart_close)
      || (price.length && time <= price.at(-1).time)) throw new Error('Historical price chart unavailable')
    byIndex.set(row.candle_index, { time, availableAt })
    price.push({ time, open: row.chart_open, high: row.chart_high, low: row.chart_low, close: row.chart_close })
  }
  let previousDecision = -1
  for (const row of decisions) {
    if (!Number.isInteger(row.candle_index) || row.candle_index <= previousDecision
      || !['none', 'up', 'down', 'warmup'].includes(row.signal)) throw new Error('Historical indicator chart unavailable')
    previousDecision = row.candle_index
    const candle = byIndex.get(row.candle_index)
    if (!candle) continue
    if (Date.parse(row.signal_time_utc) / 1000 !== candle.availableAt) throw new Error('Historical indicator chart unavailable')
    for (const [field, destination] of [['chart_short_sma', short], ['chart_long_sma', long]]) {
      if (row[field] !== null && row[field] !== undefined) {
        if (!Number.isFinite(row[field])) throw new Error('Historical indicator chart unavailable')
        destination.push({ time: candle.time, value: row[field] })
      }
    }
    if (row.signal === 'up' || row.signal === 'down') {
      const upward = row.signal === 'up'
      markers.push({ time: candle.time, position: upward ? 'belowBar' : 'aboveBar',
        color: upward ? '#7258b3' : '#b45612', shape: upward ? 'arrowUp' : 'arrowDown',
        text: upward ? 'Upward crossover' : 'Downward crossover' })
    }
  }
  return { price, short, long, markers }
}

export function initialBacktestView() {
  return { available: null, datasets: [], datasetCursor: null, dataset: null,
    runs: [], runCursor: null, selectedRunId: '', run: null,
    pages: Object.fromEntries(backtestPages.map(kind => [kind, []])),
    cursors: Object.fromEntries(backtestPages.map(kind => [kind, null])),
    pageBusy: {}, pageNotices: {}, reading: false, writing: false, listing: false,
    unresolved: null, notice: 'Loading saved immutable datasets.' }
}

function validDataset(dataset) {
  const valid = dataset && opaqueId(dataset.dataset_id)
    && dataset.symbol === 'AAPL' && ['1m', '5m', '15m', '1h', '1d'].includes(dataset.interval)
    && typeof dataset.source_name === 'string' && Number.isInteger(dataset.candle_count)
    && dataset.candle_count >= 1 && dataset.candle_count <= 10000
    && hashPattern.test(dataset.content_hash) && hashPattern.test(dataset.provenance_hash)
  return valid && (dataset.origin_type === 'constructed'
    || (dataset.origin_type === 'historical_yahoo' && dataset.source_name === 'yahoo_finance'
      && dataset.interval === '1d' && dataset.requested_interval === '1d'
      && dataset.adjustment === 'unadjusted' && dataset.normalized_timezone === 'UTC'))
}

function sameDataset(left, right) {
  return validDataset(left) && validDataset(right)
    && ['dataset_id', 'origin_type', 'content_hash', 'provenance_hash', 'source_name', 'symbol', 'interval'].every(key => left[key] === right[key])
}

function matchingSettings(settings, payload) {
  return settings && ['short_window', 'long_window', 'entry_quantity'].every(key => settings[key] === payload[key])
    && cashText(settings.initial_cash_dec ?? settings.initial_cash) === payload.initial_cash
    && String(settings.fee_dec ?? settings.fee) === '0' && String(settings.slippage_dec ?? settings.slippage) === '0'
}

function validRun(run, dataset, expected = null) {
  const settings = run?.settings
  const settingsValid = settings && validateBacktestSettings({ ...settings, initial_cash: settings.initial_cash_dec ?? settings.initial_cash }).valid
    && String(settings.fee_dec ?? settings.fee) === '0' && String(settings.slippage_dec ?? settings.slippage) === '0'
  return run && opaqueId(run.run_id) && sameDataset(run.dataset, dataset)
    && settingsValid
    && ['running', 'completed', 'failed'].includes(run.status) && typeof run.request_id === 'string'
    && (!expected || (run.request_id === expected.request_id && matchingSettings(run.settings, expected)))
    && (run.status !== 'completed' || (run.summary && run.summary.display && Number.isInteger(run.summary.final_quantity)))
    && (run.status === 'completed' || run.summary == null)
}

function pageCursor(value) {
  return value === null || value === '0' || opaqueId(value)
}

export function createBacktestRequests({ fetcher = globalThis.fetch, receive = () => {}, uuid = () => globalThis.crypto.randomUUID() } = {}) {
  let state = initialBacktestView()
  let active = true
  let generation = 0
  let datasetListing
  let runListing
  const running = new Set()
  const requestRecords = new Map()
  const emit = changes => {
    if (!active) return
    state = { ...state, ...changes }
    receive(state)
  }
  const current = (controller, selection) => active && !controller.signal.aborted && selection === generation
  function controller() { const value = new AbortController(); running.add(value); return value }
  function options(value, extra = {}) {
    return { cache: 'no-store', ...extra, signal: AbortSignal.any([value.signal, AbortSignal.timeout(30000)]) }
  }
  function retireRun(notice = '', preserveDatasetListing = false) {
    generation += 1
    if (!preserveDatasetListing) datasetListing?.abort()
    runListing?.abort()
    for (const item of running) item.abort()
    running.clear()
    emit({ selectedRunId: '', run: null, pages: initialBacktestView().pages, cursors: initialBacktestView().cursors,
      pageBusy: {}, pageNotices: {}, reading: false, writing: false, listing: false, unresolved: null, notice })
  }

  async function loadDatasets(more = false) {
    datasetListing?.abort()
    const item = new AbortController()
    datasetListing = item
    const cursor = more ? state.datasetCursor : null
    if (more && !cursor) return false
    emit({ listing: true })
    try {
      const query = new URLSearchParams({ limit: '100', ...(cursor ? { cursor } : {}) })
      const response = await fetcher(`/api/backtests/datasets?${query}`, options(item))
      if (!active || datasetListing !== item || item.signal.aborted) return false
      if (!response.ok) {
        emit({ available: response.status === 503 ? false : state.available, notice: 'Backtest storage is unavailable. Reload saved datasets to try again.' })
        return false
      }
      const body = await response.json()
      if (!active || datasetListing !== item || item.signal.aborted) return false
      if (!Array.isArray(body.items) || body.items.length > 100 || !body.items.every(validDataset) || !pageCursor(body.next_cursor)) throw new Error('Invalid dataset page')
      const datasets = more ? [...state.datasets, ...body.items] : body.items
      if (new Set(datasets.map(row => row.dataset_id)).size !== datasets.length) throw new Error('Duplicate dataset')
      if (state.dataset && !datasets.some(row => sameDataset(row, state.dataset))) {
        retireRun('The saved dataset selection changed. Select a dataset again.', true)
        emit({ dataset: null, runs: [], runCursor: null })
      }
      emit({ available: true, datasets, datasetCursor: body.next_cursor,
        notice: !datasets.length ? 'No saved immutable datasets are available.' : state.dataset ? state.notice : 'Choose a saved immutable dataset.' })
      return true
    } catch {
      if (active && datasetListing === item && !item.signal.aborted) emit({ notice: 'Saved datasets could not be loaded. Existing valid selections are preserved.' })
      return false
    } finally { if (active && datasetListing === item) emit({ listing: false }) }
  }

  async function loadRuns(more = false) {
    runListing?.abort()
    if (!state.dataset) return false
    const dataset = state.dataset
    const cursor = more ? state.runCursor : null
    if (more && !cursor) return false
    const item = new AbortController()
    runListing = item
    try {
      const query = new URLSearchParams({ dataset_id: dataset.dataset_id, limit: '100', ...(cursor ? { cursor } : {}) })
      const response = await fetcher(`/api/backtests?${query}`, options(item))
      if (!response.ok) throw new Error('Saved runs unavailable')
      const body = await response.json()
      if (!active || item.signal.aborted || runListing !== item || !sameDataset(state.dataset, dataset)) return false
      if (!Array.isArray(body.items) || body.items.length > 100 || !body.items.every(run => validRun(run, dataset)) || !pageCursor(body.next_cursor)) throw new Error('Invalid run page')
      const runs = more ? [...state.runs, ...body.items] : body.items
      if (new Set(runs.map(run => run.run_id)).size !== runs.length) throw new Error('Duplicate run')
      emit({ runs, runCursor: body.next_cursor })
      return true
    } catch {
      if (active && runListing === item && !item.signal.aborted && sameDataset(state.dataset, dataset)) emit({ notice: 'Saved runs could not be loaded. Reload saved runs to try again.' })
      return false
    }
  }

  async function selectDataset(id) {
    runListing?.abort()
    retireRun()
    const dataset = state.datasets.find(row => row.dataset_id === id) ?? null
    emit({ dataset, runs: [], runCursor: null, notice: dataset ? 'Choose settings or select a saved simulated run.' : 'Choose a saved immutable dataset.' })
    if (dataset) await loadRuns()
  }

  async function loadPage(kind, more = false) {
    if (!backtestPages.includes(kind) || !state.run || state.pageBusy[kind]) return false
    const run = state.run
    const cursor = more ? state.cursors[kind] : null
    if (more && !cursor) return false
    const selection = generation
    const item = controller()
    emit({ pageBusy: { ...state.pageBusy, [kind]: true } })
    try {
      const query = new URLSearchParams({ limit: '100', ...(cursor ? { cursor } : {}) })
      const response = await fetcher(`/api/backtests/${encodeURIComponent(run.run_id)}/${kind}?${query}`, options(item))
      if (!response.ok) throw new Error('History unavailable')
      const body = await response.json()
      if (!current(item, selection) || state.run?.run_id !== run.run_id) return false
      if (body.run_id !== run.run_id || !Array.isArray(body.items) || body.items.length > 100 || !pageCursor(body.next_cursor)
        || body.items.some(row => row.run_id !== run.run_id || (row.dataset_id != null && row.dataset_id !== run.dataset.dataset_id))) throw new Error('Mismatched history')
      const items = more ? [...state.pages[kind], ...body.items] : body.items
      const key = ['candles', 'equity'].includes(kind) ? 'candle_index' : kind === 'decisions' ? 'decision_id' : kind === 'orders' ? 'order_id' : 'fill_id'
      if (items.length > 10000 || new Set(items.map(row => row[key])).size !== items.length || (cursor && body.next_cursor === cursor)) throw new Error('Invalid history cursor')
      emit({ pages: { ...state.pages, [kind]: items }, cursors: { ...state.cursors, [kind]: body.next_cursor },
        pageNotices: { ...state.pageNotices, [kind]: '' } })
      return true
    } catch {
      if (current(item, selection) && state.run?.run_id === run.run_id) emit({ pageNotices: { ...state.pageNotices, [kind]: 'This saved history page is unavailable. Previously loaded rows are preserved.' } })
      return false
    } finally {
      running.delete(item)
      if (current(item, selection)) emit({ pageBusy: { ...state.pageBusy, [kind]: false } })
    }
  }

  async function showRun(run, dataset, expected = null) {
    if (!validRun(run, dataset, expected)) throw new Error('Mismatched run')
    emit({ selectedRunId: run.run_id, run, reading: false, writing: false, unresolved: null,
      notice: run.status === 'completed' ? 'Simulated backtest completed.' : run.status === 'failed' ? 'The simulated run failed safely. Valid committed history remains readable.' : 'Simulated backtest is running.' })
    await Promise.all(backtestPages.map(kind => loadPage(kind)))
  }

  async function selectRun(id) {
    retireRun()
    if (!state.dataset || !opaqueId(id)) { emit({ notice: 'Select a saved simulated run.' }); return false }
    const dataset = state.dataset
    const listed = state.runs.find(run => run.run_id === id)
    const expected = listed ? { ...listed.settings, initial_cash: cashText(listed.settings.initial_cash_dec ?? listed.settings.initial_cash), request_id: listed.request_id } : null
    const selection = generation
    const item = controller()
    emit({ selectedRunId: id, reading: true, notice: 'Loading the saved simulated run.' })
    try {
      const response = await fetcher(`/api/backtests/${encodeURIComponent(id)}`, options(item))
      if (!response.ok) throw new Error('Run unavailable')
      const body = await response.json()
      if (!current(item, selection)) return false
      if (body.run_id !== id) throw new Error('Mismatched run')
      await showRun(body, dataset, expected)
      return true
    } catch {
      if (current(item, selection)) emit({ notice: 'The saved run could not be loaded for this dataset.' })
      return false
    } finally { running.delete(item); if (current(item, selection)) emit({ reading: false }) }
  }

  async function submit(record) {
    const dataset = state.dataset
    const selection = generation
    const item = controller()
    record.ambiguous = true
    record.checked = false
    emit({ writing: true, notice: 'Running the simulated backtest.' })
    try {
      const response = await fetcher('/api/backtests', options(item, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(record.payload) }))
      if (!current(item, selection)) return false
      if (!response.ok) {
        if (response.status >= 500) throw new Error('Ambiguous write')
        record.ambiguous = false
        emit({ notice: response.status === 409 ? 'The request conflicts with a saved run. Review its original identity and settings.' : 'The backtest settings were rejected. Review the inputs.' })
        return false
      }
      const body = await response.json()
      if (!current(item, selection)) return false
      await showRun(body, dataset, record.payload)
      record.ambiguous = false
      await loadRuns()
      return true
    } catch {
      record.ambiguous = true
      record.checked = false
      if (current(item, selection)) emit({ unresolved: record, notice: 'The run outcome is unavailable. Check the original request before any retry.' })
      return false
    } finally { running.delete(item); if (current(item, selection)) emit({ writing: false }) }
  }

  async function run(draft) {
    if (state.writing || state.reading || !state.dataset) { emit({ notice: 'Choose a saved immutable dataset before running.' }); return false }
    const checked = validateBacktestSettings(draft)
    if (!checked.valid) return false
    const dataset = state.dataset
    const payload = { dataset_id: dataset.dataset_id, content_hash: dataset.content_hash, provenance_hash: dataset.provenance_hash, ...checked.settings }
    const identity = JSON.stringify(payload)
    let record = requestRecords.get(identity)
    if (!record) { record = { payload: { ...payload, request_id: uuid() }, ambiguous: false, checked: false }; requestRecords.set(identity, record) }
    retireRun()
    if (record.ambiguous) {
      emit({ unresolved: record, notice: 'Check the original request before any retry.' })
      return lookupOutcome()
    }
    return submit(record)
  }

  async function lookupOutcome() {
    const record = state.unresolved
    if (!record || state.writing || !state.dataset) return false
    const dataset = state.dataset
    const selection = generation
    const item = controller()
    emit({ reading: true })
    try {
      const query = new URLSearchParams({ request_id: record.payload.request_id, dataset_id: record.payload.dataset_id, limit: '100' })
      const response = await fetcher(`/api/backtests?${query}`, options(item))
      if (!response.ok) throw new Error('Lookup unavailable')
      const body = await response.json()
      if (!current(item, selection)) return false
      if (!Array.isArray(body.items) || body.items.length > 1 || body.next_cursor !== null) throw new Error('Invalid lookup')
      if (!body.items.length) {
        record.checked = true
        emit({ unresolved: record, notice: 'The original request was not found. An explicit retry will reuse the same request ID and settings.' })
        return false
      }
      await showRun(body.items[0], dataset, record.payload)
      record.ambiguous = false
      return true
    } catch {
      if (current(item, selection)) emit({ notice: 'The original request lookup is unavailable. No retry was submitted.' })
      return false
    } finally { running.delete(item); if (current(item, selection)) emit({ reading: false }) }
  }

  async function retryOriginal() {
    const record = state.unresolved
    if (!record?.checked || state.reading || state.writing) return false
    return submit(record)
  }

  function settingsChanged() { retireRun('Settings changed. Run the backtest or select a saved run to review its original settings.') }
  function dispose() {
    retireRun()
    datasetListing?.abort()
    runListing?.abort()
    active = false
  }
  emit({})
  return { loadDatasets, loadRuns, selectDataset, selectRun, loadPage, run, lookupOutcome, retryOriginal, settingsChanged, dispose }
}
