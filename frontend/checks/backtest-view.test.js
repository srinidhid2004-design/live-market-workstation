import assert from 'node:assert/strict'
import test from 'node:test'
import { backtestCurvePoints, backtestDatasetEvidence, backtestDisplay, backtestExact, backtestMarketChart, createBacktestRequests, defaultBacktestSettings, validateBacktestSettings } from '../src/backtestView.js'

const hash = 'a'.repeat(64)
const provenance = 'b'.repeat(64)
const requestId = '00000000-0000-4000-8000-000000000001'
const settings = { short_window: 2, long_window: 3, initial_cash_dec: '1000', entry_quantity: 4, fee_dec: '0', slippage_dec: '0' }
const draft = { short_window: '2', long_window: '3', initial_cash: '1000', entry_quantity: '4' }
const dataset = { dataset_id: '1', origin_type: 'constructed', source_name: 'constructed_backtest_test', symbol: 'AAPL', interval: '1m', candle_count: 11, content_hash: hash, provenance_hash: provenance }
const otherDataset = { ...dataset, dataset_id: '2', content_hash: 'c'.repeat(64) }
const saved = { run_id: '1', request_id: requestId, status: 'completed', dataset, settings, summary: {
  final_quantity: 4, display: { final_cash: '944.00', final_average_cost: '18', realized_pnl: '16.00', unrealized_pnl: '-68.00', total_pnl: '-52.00', final_equity: '948.00', absolute_return: '-52.00', percentage_return: '-5.2%', maximum_drawdown: '7.421875%' },
}, counts: { orders: 4, filled_orders: 3, fills: 3, unfilled_orders: 1 } }

const response = (body, status = 200) => ({ ok: status < 400, status, json: async () => body })
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done }); return { promise, resolve } }
const emptyPage = runId => ({ run_id: runId, items: [], next_cursor: null })
function client(fetcher) {
  const states = []
  const result = createBacktestRequests({ fetcher, receive: value => states.push(value), uuid: () => requestId })
  return { ...result, states, state: () => states.at(-1) }
}
function routes(override = () => undefined) {
  return async (url, options = {}) => {
    const value = await override(url, options)
    if (value !== undefined) return value
    const parsed = new URL(url, 'http://local')
    if (parsed.pathname === '/api/backtests/datasets') return response({ available: true, items: [dataset, otherDataset], next_cursor: null })
    if (parsed.pathname === '/api/backtests' && options.method === 'POST') return response(saved, 201)
    if (parsed.pathname === '/api/backtests') return response({ items: parsed.searchParams.get('dataset_id') === '2' ? [] : [saved], next_cursor: null })
    if (parsed.pathname === '/api/backtests/1') return response(saved)
    const match = parsed.pathname.match(/^\/api\/backtests\/(\d+)\/(candles|equity|decisions|orders|fills)$/)
    if (match) return response(emptyPage(match[1]))
    throw new Error('Unexpected local test request')
  }
}
async function selected(fetcher = routes()) {
  const view = client(fetcher)
  await view.loadDatasets()
  await view.selectDataset('1')
  return view
}

test('backtest defaults and strict bounded settings preserve canonical cash without financial calculations', () => {
  assert.deepEqual(defaultBacktestSettings, { short_window: '5', long_window: '20', initial_cash: '10000', entry_quantity: '10' })
  assert.equal(validateBacktestSettings(defaultBacktestSettings).valid, true)
  assert.equal(validateBacktestSettings({ ...draft, initial_cash: '1000.000' }).settings.initial_cash, '1000')
  assert.equal(validateBacktestSettings({ ...draft, initial_cash: '1000000000', entry_quantity: '1000000', short_window: '499', long_window: '500' }).valid, true)
  for (const value of [true, false, 0, -1, 2.5, 'NaN', 'Infinity', '1e2', '501', '']) {
    assert.equal(validateBacktestSettings({ ...draft, short_window: value }).valid, false)
  }
  for (const value of [true, '', '0', '-1', 'NaN', 'Infinity', '1000000000.01', '1000000001', '1e3', ' 1000', 1000]) {
    assert.equal(validateBacktestSettings({ ...draft, initial_cash: value }).valid, false)
  }
  for (const value of [true, 0, -1, 1.5, '1000001']) assert.equal(validateBacktestSettings({ ...draft, entry_quantity: value }).valid, false)
  assert.equal(validateBacktestSettings({ ...draft, short_window: '3' }).valid, false)
})

test('presentation preserves server zero, unavailable and exact fractions', () => {
  assert.equal(backtestDisplay('0.00'), '0.00')
  assert.equal(backtestDisplay(0), '0')
  assert.equal(backtestDisplay(null), 'Unavailable')
  assert.equal(backtestExact({ short_sma_num: '52', short_sma_den: '3' }, 'short_sma'), '52/3')
  assert.equal(backtestExact({ short_sma: { numerator: '10', denominator: '1' } }, 'short_sma'), '10')
  assert.equal(backtestExact({}, 'short_sma'), 'Unavailable')
})

test('unavailable storage, no datasets and empty selection remain distinct and submit no request', async () => {
  const unavailable = client(async () => response({}, 503))
  await unavailable.loadDatasets()
  assert.equal(unavailable.state().available, false)
  const empty = client(async () => response({ items: [], next_cursor: null }))
  await empty.loadDatasets()
  assert.equal(empty.state().available, true)
  assert.match(empty.state().notice, /No saved immutable datasets/)
  await empty.run(draft)
  assert.match(empty.state().notice, /Choose a saved immutable dataset/)
})

test('run submission binds dataset hashes, explicit assumptions, exact settings and one stable UUID', async () => {
  const payloads = []
  const view = await selected(routes((url, options) => {
    if (options.method === 'POST') { payloads.push(JSON.parse(options.body)); return response(saved, 201) }
  }))
  assert.equal(await view.run(draft), true)
  assert.deepEqual(payloads[0], { dataset_id: '1', content_hash: hash, provenance_hash: provenance, short_window: 2, long_window: 3, initial_cash: '1000', entry_quantity: 4, fee: '0', slippage: '0', request_id: requestId })
  assert.equal(view.state().run.summary.display.final_equity, '948.00')
  await view.run(draft)
  assert.deepEqual(payloads[1], payloads[0])
})

test('the server five summary values and equity evidence are preserved without recomputing results', async () => {
  const values = ['1000.00', '1000.00', '1000.00', '1000.00', '1000.00', '996.00', '972.00', '1016.00', '1016.00', '1024.00', '948.00']
  const points = values.map((value, index) => ({ run_id: '1', dataset_id: '1', candle_index: index + 1, display: { equity: value }, chart_value: Number(value) }))
  const view = await selected(routes(url => url.startsWith('/api/backtests/1/equity?') ? response({ run_id: '1', items: points, next_cursor: null }) : undefined))
  await view.selectRun('1')
  assert.deepEqual(view.state().pages.equity, points)
  assert.deepEqual(view.state().run.summary, saved.summary)
})

test('a delayed retired run cannot replace the newly selected dataset even if fetch ignores abort', async () => {
  const held = deferred()
  let signal
  const view = await selected(routes((url, options) => {
    if (url === '/api/backtests/1') { signal = options.signal; return held.promise }
  }))
  const loading = view.selectRun('1')
  await view.selectDataset('2')
  assert.equal(signal.aborted, true)
  held.resolve(response(saved))
  await loading
  assert.equal(view.state().dataset.dataset_id, '2')
  assert.equal(view.state().run, null)
})

test('settings changes retire a delayed submission and resolving it cannot restore old results', async () => {
  const held = deferred()
  let signal
  const view = await selected(routes((url, options) => {
    if (options.method === 'POST') { signal = options.signal; return held.promise }
  }))
  const writing = view.run(draft)
  view.settingsChanged()
  assert.equal(signal.aborted, true)
  held.resolve(response(saved, 201))
  await writing
  assert.equal(view.state().run, null)
  assert.match(view.state().notice, /Settings changed/)
})

test('draft setting changes retire delayed history responses', async () => {
  const held = deferred()
  const view = await selected(routes(url => url.startsWith('/api/backtests/1/equity?') ? held.promise : undefined))
  const loading = view.selectRun('1')
  await Promise.resolve()
  await Promise.resolve()
  view.settingsChanged()
  held.resolve(response({ run_id: '1', items: [{ run_id: '1', candle_index: 1 }], next_cursor: null }))
  await loading
  assert.equal(view.state().run, null)
  assert.deepEqual(view.state().pages.equity, [])
})

test('a delayed saved run cannot replace a different selected run in the same dataset', async () => {
  const held = deferred()
  const second = { ...saved, run_id: '2', request_id: '00000000-0000-4000-8000-000000000002' }
  const view = await selected(routes(url => {
    if (url === '/api/backtests/1') return held.promise
    if (url === '/api/backtests/2') return response(second)
    if (url.startsWith('/api/backtests?')) return response({ items: [saved, second], next_cursor: null })
  }))
  const old = view.selectRun('1')
  await view.selectRun('2')
  held.resolve(response(saved))
  await old
  assert.equal(view.state().run.run_id, '2')
  assert.equal(view.state().selectedRunId, '2')
})

test('a mismatched dataset fingerprint or run identity is rejected', async () => {
  for (const changed of [{ dataset: otherDataset }, { run_id: '2' }, { settings: { ...settings, entry_quantity: 999 } }, { settings: null }]) {
    const view = await selected(routes(url => url === '/api/backtests/1' ? response({ ...saved, ...changed }) : undefined))
    await view.selectRun('1')
    assert.equal(view.state().run, null)
    assert.match(view.state().notice, /could not be loaded/)
  }
})

test('lost submission lookup occurs before an explicit identical-payload retry', async () => {
  const payloads = []
  let lookup = false
  const view = await selected(routes((url, options) => {
    if (options.method === 'POST') {
      payloads.push(JSON.parse(options.body))
      if (payloads.length === 1) throw new Error('Response lost')
      assert.equal(lookup, true)
      return response(saved, 201)
    }
    if (new URL(url, 'http://local').searchParams.has('request_id')) { lookup = true; return response({ items: [], next_cursor: null }) }
  }))
  await view.run(draft)
  assert.ok(view.state().unresolved)
  assert.equal(await view.retryOriginal(), false)
  assert.equal(payloads.length, 1)
  await view.lookupOutcome()
  assert.equal(view.state().unresolved.checked, true)
  await view.retryOriginal()
  assert.equal(payloads.length, 2)
  assert.deepEqual(payloads[0], payloads[1])
  assert.equal(view.state().run.run_id, '1')
})

test('original result lookup returns persisted outcome without another POST', async () => {
  let writes = 0
  const view = await selected(routes((url, options) => {
    if (options.method === 'POST') { writes += 1; throw new Error('Response lost') }
  }))
  await view.run(draft)
  await view.lookupOutcome()
  assert.equal(writes, 1)
  assert.equal(view.state().run.run_id, '1')
  assert.equal(view.state().unresolved, null)
})

test('returning to an aborted submission checks its original request before reusing the same settings', async () => {
  const held = deferred()
  let writes = 0
  let lookups = 0
  const view = await selected(routes((url, options) => {
    if (options.method === 'POST') { writes += 1; return held.promise }
    if (new URL(url, 'http://local').searchParams.has('request_id')) { lookups += 1; return response({ items: [saved], next_cursor: null }) }
  }))
  const old = view.run(draft)
  view.settingsChanged()
  held.resolve(response(saved, 201))
  await old
  assert.equal(view.state().run, null)
  await view.run(draft)
  assert.equal(writes, 1)
  assert.equal(lookups, 1)
  assert.equal(view.state().run.run_id, '1')
})

test('an ambiguous request result with conflicting settings cannot become the selected run', async () => {
  const view = await selected(routes((url, options) => {
    if (options.method === 'POST') throw new Error('Response lost')
    if (new URL(url, 'http://local').searchParams.has('request_id')) return response({ items: [{ ...saved, settings: { ...settings, entry_quantity: 999 } }], next_cursor: null })
  }))
  await view.run(draft)
  await view.lookupOutcome()
  assert.equal(view.state().run, null)
  assert.ok(view.state().unresolved)
  assert.match(view.state().notice, /No retry was submitted/)
})

test('idempotency conflicts and failed runs never fabricate terminal metrics', async () => {
  const rejected = await selected(routes((url, options) => options.method === 'POST' ? response({}, 409) : undefined))
  await rejected.run(draft)
  assert.match(rejected.state().notice, /conflicts with a saved run/)
  assert.equal(rejected.state().run, null)
  const failed = await selected(routes(url => url === '/api/backtests/1' ? response({ ...saved, status: 'failed', summary: null, failure_code: 'execution_failed' }) : undefined))
  await failed.selectRun('1')
  assert.equal(failed.state().run.summary, null)
  assert.match(failed.state().notice, /failed safely/)
})

test('history pagination validates run identity, preserves prior rows and rejects duplicate cursor pages', async () => {
  let page = 0
  const original = { run_id: '1', candle_index: 1, display: { equity: '1000.00' } }
  const view = await selected(routes(url => {
    if (url.startsWith('/api/backtests/1/equity?')) {
      page += 1
      return response(page === 1 ? { run_id: '1', items: [original], next_cursor: '1' }
        : { run_id: '1', items: [original], next_cursor: null })
    }
  }))
  await view.selectRun('1')
  await view.loadPage('equity', true)
  assert.deepEqual(view.state().pages.equity, [original])
  assert.match(view.state().pageNotices.equity, /preserved/)
})

test('zero-based candle cursors remain usable without accepting zero dataset or run identities', async () => {
  const queried = []
  const view = await selected(routes(url => {
    if (url.startsWith('/api/backtests/1/equity?')) {
      queried.push(new URL(url, 'http://local').searchParams.get('cursor'))
      return response(queried.length === 1
        ? { run_id: '1', items: [{ run_id: '1', candle_index: 0 }], next_cursor: '0' }
        : { run_id: '1', items: [{ run_id: '1', candle_index: 1 }], next_cursor: null })
    }
  }))
  await view.selectRun('1')
  await view.loadPage('equity', true)
  assert.deepEqual(queried, [null, '0'])
  assert.deepEqual(view.state().pages.equity.map(row => row.candle_index), [0, 1])
  await view.selectRun('0')
  assert.equal(view.state().run, null)
})

test('unmount aborts readers and prevents late publication', async () => {
  const held = deferred()
  let signal
  const view = client((url, options) => { signal = options.signal; return held.promise })
  const loading = view.loadDatasets()
  view.dispose()
  const count = view.states.length
  assert.equal(signal.aborted, true)
  held.resolve(response({ items: [dataset], next_cursor: null }))
  await loading
  assert.equal(view.states.length, count)
})

const historicalDataset = { ...dataset, dataset_id: '3', origin_type: 'historical_yahoo', source_name: 'yahoo_finance',
  interval: '1d', requested_interval: '1d', adjustment: 'unadjusted', source_timezone: 'America/New_York', normalized_timezone: 'UTC',
  requested_start_utc: '2025-01-01T00:00:00.000000Z', requested_end_utc: '2026-01-01T00:00:00.000000Z',
  actual_start_utc: '2025-01-02T14:30:00.000000Z', actual_end_utc: '2025-01-17T21:00:00.000000Z',
  retrieved_at_utc: '2026-12-06T20:00:00.000000Z', imported_at_utc: '2026-12-06T20:01:00.000000Z',
  metadata: { injected_fixture: true, library_version: '1.8.0', actions_columns_present: ['Dividends', 'Stock Splits'],
    corporate_actions: [], corporate_action_policy: 'No dividend credits or split-adjusted holdings',
    missing_bar_policy: 'Keep gaps; no synthetic candles', missing_sessions: [],
    snapshot_limitation: 'Later vendor corrections may be present; not historical receipt reconstruction',
    volume_policy: 'Vendor daily interval shares; unknown volume remains unavailable and known zero remains zero' } }
const historicalSaved = { ...saved, run_id: '3', dataset: historicalDataset }

function mixedRoutes(override = () => undefined) {
  return async (url, options = {}) => {
    const parsed = new URL(url, 'http://local')
    const value = await override(url, options, parsed)
    if (value !== undefined) return value
    if (parsed.pathname === '/api/backtests/datasets') return response({ items: [dataset, historicalDataset], next_cursor: null })
    if (parsed.pathname === '/api/backtests' && options.method === 'POST') return response(JSON.parse(options.body).dataset_id === '3' ? historicalSaved : saved, 201)
    if (parsed.pathname === '/api/backtests') return response({ items: [parsed.searchParams.get('dataset_id') === '3' ? historicalSaved : saved], next_cursor: null })
    if (parsed.pathname === '/api/backtests/1') return response(saved)
    if (parsed.pathname === '/api/backtests/3') return response(historicalSaved)
    const match = parsed.pathname.match(/^\/api\/backtests\/(1|3)\/(candles|equity|decisions|orders|fills)$/)
    if (match) {
      const [runId, kind] = match.slice(1)
      const row = { run_id: runId, dataset_id: runId, candle_index: 0,
        decision_id: '1', order_id: '1', fill_id: '1', display: { equity: runId === '3' ? '10500.00' : '948.00' } }
      return response({ run_id: runId, items: [row], next_cursor: kind === 'equity' ? '0' : null })
    }
    throw new Error('Unexpected injected-fixture test request')
  }
}

test('historical provenance labels preserve the static/injected distinction and server metadata', () => {
  const evidence = backtestDatasetEvidence(historicalDataset)
  assert.equal(evidence.origin, 'Yahoo Finance historical snapshot')
  assert.equal(evidence.state, 'Static snapshot \u2014 not live')
  assert.equal(evidence.injectedFixture, true)
  assert.equal(evidence.libraryVersion, '1.8.0')
  assert.equal(evidence.corporateActionFields, 'Dividends, Stock Splits')
  assert.equal(evidence.corporateActionCount, '0')
  assert.equal(evidence.corporateActionPolicy, historicalDataset.metadata.corporate_action_policy)
  assert.equal(evidence.missingBarPolicy, historicalDataset.metadata.missing_bar_policy)
  assert.equal(evidence.missingSessions, 'None')
  assert.equal(evidence.snapshotLimitation, historicalDataset.metadata.snapshot_limitation)
  assert.equal(evidence.volumePolicy, historicalDataset.metadata.volume_policy)
  assert.equal(backtestDatasetEvidence({ ...historicalDataset, metadata: {} }).libraryVersion, 'Unavailable')
  assert.equal(backtestDatasetEvidence({ ...historicalDataset, metadata: {} }).injectedFixture, false)
  assert.equal(backtestDatasetEvidence(dataset).origin, 'Constructed')
  assert.equal(backtestDatasetEvidence(dataset).historical, false)
})

test('mixed saved datasets accept only the bounded historical Yahoo identity', async () => {
  const view = client(mixedRoutes())
  assert.equal(await view.loadDatasets(), true)
  assert.deepEqual(view.state().datasets.map(row => row.origin_type), ['constructed', 'historical_yahoo'])
  await view.selectDataset('3')
  await view.selectRun('3')
  assert.deepEqual(view.state().run.summary, historicalSaved.summary)
  for (const changed of [{ source_name: 'other_provider' }, { interval: '1m' }, { requested_interval: '1m' }, { adjustment: 'adjusted' }, { normalized_timezone: 'America/New_York' }, { origin_type: 'live' }]) {
    const invalid = client(async () => response({ items: [{ ...historicalDataset, ...changed }], next_cursor: null }))
    assert.equal(await invalid.loadDatasets(), false)
    assert.deepEqual(invalid.state().datasets, [])
  }
})

test('a constructed run cannot be relabeled as the active historical origin even with matching IDs and hashes', async () => {
  const view = client(mixedRoutes(url => url === '/api/backtests/3'
    ? response({ ...historicalSaved, dataset: { ...historicalDataset, origin_type: 'constructed' } }) : undefined))
  await view.loadDatasets()
  await view.selectDataset('3')
  assert.equal(await view.selectRun('3'), false)
  assert.equal(view.state().run, null)
  assert.match(view.state().notice, /could not be loaded/)
})

test('delayed run responses retire across historical and constructed selections in both directions', async () => {
  for (const [sourceId, targetId] of [['3', '1'], ['1', '3']]) {
    const held = deferred()
    let signal
    const sourceRun = sourceId === '3' ? historicalSaved : saved
    const view = client(mixedRoutes((url, options) => {
      if (url === `/api/backtests/${sourceId}`) { signal = options.signal; return held.promise }
    }))
    await view.loadDatasets()
    await view.selectDataset(sourceId)
    const old = view.selectRun(sourceId)
    await view.selectDataset(targetId)
    await view.selectRun(targetId)
    assert.equal(signal.aborted, true)
    held.resolve(response(sourceRun))
    await old
    assert.equal(view.state().dataset.dataset_id, targetId)
    assert.equal(view.state().run.run_id, targetId)
    assert.equal(view.state().run.dataset.origin_type, targetId === '3' ? 'historical_yahoo' : 'constructed')
    assert.ok(view.state().pages.equity.every(row => row.run_id === targetId))
  }
})

test('retired history pagination cannot cross either historical/constructed dataset boundary', async () => {
  for (const [sourceId, targetId] of [['3', '1'], ['1', '3']]) {
    const held = deferred()
    let signal
    const view = client(mixedRoutes((url, options, parsed) => {
      if (parsed.pathname === `/api/backtests/${sourceId}/equity` && parsed.searchParams.get('cursor') === '0') {
        signal = options.signal
        return held.promise
      }
    }))
    await view.loadDatasets()
    await view.selectDataset(sourceId)
    await view.selectRun(sourceId)
    const old = view.loadPage('equity', true)
    await view.selectDataset(targetId)
    await view.selectRun(targetId)
    assert.equal(signal.aborted, true)
    held.resolve(response({ run_id: sourceId, items: [{ run_id: sourceId, dataset_id: sourceId, candle_index: 1 }], next_cursor: null }))
    await old
    assert.equal(view.state().run.run_id, targetId)
    assert.equal(view.state().pages.equity.length, 1)
    assert.equal(view.state().pages.equity[0].run_id, targetId)
    assert.equal(view.state().pages.equity[0].candle_index, 0)
  }
})

test('historical settings changes retire delayed writes without replacing server-owned results', async () => {
  const held = deferred()
  let signal
  const view = client(mixedRoutes((url, options) => {
    if (options.method === 'POST') { signal = options.signal; return held.promise }
  }))
  await view.loadDatasets()
  await view.selectDataset('3')
  const old = view.run(draft)
  view.settingsChanged()
  assert.equal(signal.aborted, true)
  held.resolve(response(historicalSaved, 201))
  await old
  assert.equal(view.state().dataset.origin_type, 'historical_yahoo')
  assert.equal(view.state().run, null)
  assert.deepEqual(view.state().pages.equity, [])
  assert.match(view.state().notice, /Settings changed/)
})

test('a dataset page started before a cross-origin selection cannot clear the current cached selection', async () => {
  for (const [sourceId, targetId] of [['3', '1'], ['1', '3']]) {
    const held = deferred()
    let signal
    let listings = 0
    const view = client(mixedRoutes((url, options, parsed) => {
      if (parsed.pathname === '/api/backtests/datasets' && ++listings > 1) { signal = options.signal; return held.promise }
    }))
    await view.loadDatasets()
    await view.selectDataset(sourceId)
    const old = view.loadDatasets()
    await view.selectDataset(targetId)
    await view.selectRun(targetId)
    assert.equal(signal.aborted, true)
    held.resolve(response({ items: [sourceId === '3' ? historicalDataset : dataset], next_cursor: null }))
    await old
    assert.equal(view.state().dataset.dataset_id, targetId)
    assert.equal(view.state().run.run_id, targetId)
    assert.equal(view.state().datasets.length, 2)
    assert.equal(view.state().listing, false)
  }
})

test('changing historical settings retires saved-run listings as well as result readers', async () => {
  const held = deferred()
  let listings = 0
  let signal
  const view = client(mixedRoutes((url, options, parsed) => {
    if (parsed.pathname === '/api/backtests' && options.method !== 'POST' && ++listings > 1) { signal = options.signal; return held.promise }
  }))
  await view.loadDatasets()
  await view.selectDataset('3')
  const old = view.loadRuns()
  view.settingsChanged()
  assert.equal(signal.aborted, true)
  held.resolve(response({ items: [{ ...historicalSaved, run_id: '4' }], next_cursor: null }))
  await old
  assert.deepEqual(view.state().runs.map(row => row.run_id), ['3'])
  assert.equal(view.state().run, null)
  assert.match(view.state().notice, /Settings changed/)
})

test('equity/drawdown curves render server-owned coordinates without deriving financial ratios', () => {
  const rows = [
    { valuation_time_utc: '2025-01-02T21:00:00Z', chart_value: 1000, chart_drawdown_value: 0 },
    { valuation_time_utc: '2025-01-03T21:00:00Z', chart_value: 948, chart_drawdown_value: 7.421875 },
  ]
  const points = backtestCurvePoints(rows)
  assert.deepEqual(points.equity, rows.map(row => ({ time: Date.parse(row.valuation_time_utc) / 1000, value: row.chart_value })))
  assert.deepEqual(points.drawdown, rows.map(row => ({ time: Date.parse(row.valuation_time_utc) / 1000, value: row.chart_drawdown_value })))
  assert.deepEqual(backtestCurvePoints([]), { equity: [], drawdown: [] })
  for (const changed of [{ chart_value: NaN }, { chart_drawdown_value: null }, { chart_drawdown_value: '7.421875' }, { chart_drawdown_value: Infinity }, { valuation_time_utc: 'invalid' }]) {
    assert.throws(() => backtestCurvePoints([{ ...rows[0], ...changed }]), /Curve data unavailable/)
  }
  assert.throws(() => backtestCurvePoints([rows[1], rows[0]]), /Curve data unavailable/)
  assert.throws(() => backtestCurvePoints([rows[0], rows[0]]), /Curve data unavailable/)
})

test('saved historical candles and saved run decisions project exact server-owned chart coordinates', () => {
  const candles = [
    { candle_index: 0, timestamp_utc: '2025-01-02T14:30:00Z', end_time_utc: '2025-01-02T21:00:00Z', available_at_utc: '2025-01-02T21:00:00Z', is_complete: 1, chart_open: 100, chart_high: 103, chart_low: 99, chart_close: 102 },
    { candle_index: 1, timestamp_utc: '2025-01-03T14:30:00Z', end_time_utc: '2025-01-03T21:00:00Z', available_at_utc: '2025-01-03T21:00:00Z', is_complete: 1, chart_open: 102, chart_high: 105, chart_low: 101, chart_close: 104 },
    { candle_index: 2, timestamp_utc: '2025-01-06T14:30:00Z', end_time_utc: '2025-01-06T21:00:00Z', available_at_utc: '2025-01-06T21:00:00Z', is_complete: 1, chart_open: 104, chart_high: 105, chart_low: 97, chart_close: 98 },
  ]
  const decisions = [
    { candle_index: 0, signal_time_utc: candles[0].available_at_utc, chart_short_sma: null, chart_long_sma: null, signal: 'warmup' },
    { candle_index: 1, signal_time_utc: candles[1].available_at_utc, chart_short_sma: 103, chart_long_sma: 102, signal: 'up' },
    { candle_index: 2, signal_time_utc: candles[2].available_at_utc, chart_short_sma: 101, chart_long_sma: 102, signal: 'down' },
  ]
  const projected = backtestMarketChart(candles, decisions)
  const times = candles.map(row => Date.parse(row.timestamp_utc) / 1000)
  assert.deepEqual(projected.price, candles.map((row, index) => ({ time: times[index], open: row.chart_open, high: row.chart_high, low: row.chart_low, close: row.chart_close })))
  assert.deepEqual(projected.short, [{ time: times[1], value: 103 }, { time: times[2], value: 101 }])
  assert.deepEqual(projected.long, [{ time: times[1], value: 102 }, { time: times[2], value: 102 }])
  assert.deepEqual(projected.markers.map(row => [row.time, row.position, row.shape, row.text]), [
    [times[1], 'belowBar', 'arrowUp', 'Upward crossover'],
    [times[2], 'aboveBar', 'arrowDown', 'Downward crossover'],
  ])
  assert.deepEqual(backtestMarketChart([], decisions), { price: [], short: [], long: [], markers: [] })
  assert.deepEqual(backtestMarketChart(candles.slice(0, 2), decisions).markers.map(row => row.text), ['Upward crossover'])
  assert.throws(() => backtestMarketChart([{ ...candles[0], chart_open: '100' }], []), /price chart unavailable/)
  assert.throws(() => backtestMarketChart([{ ...candles[0], is_complete: 0 }], []), /price chart unavailable/)
  assert.throws(() => backtestMarketChart([{ ...candles[0], end_time_utc: candles[0].timestamp_utc }], []), /price chart unavailable/)
  assert.throws(() => backtestMarketChart([{ ...candles[0], available_at_utc: '2025-01-02T20:59:59Z' }], []), /price chart unavailable/)
  assert.throws(() => backtestMarketChart([{ ...candles[0], chart_low: 103 }], []), /price chart unavailable/)
  assert.throws(() => backtestMarketChart(candles, [{ ...decisions[1], signal_time_utc: candles[0].available_at_utc }]), /indicator chart unavailable/)
  assert.throws(() => backtestMarketChart(candles, [{ ...decisions[1], chart_short_sma: '103' }]), /indicator chart unavailable/)
  assert.throws(() => backtestMarketChart(candles, [decisions[1], decisions[1]]), /indicator chart unavailable/)
})
