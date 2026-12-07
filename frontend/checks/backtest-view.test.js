import assert from 'node:assert/strict'
import test from 'node:test'
import { backtestDisplay, backtestExact, createBacktestRequests, defaultBacktestSettings, validateBacktestSettings } from '../src/backtestView.js'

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
    const match = parsed.pathname.match(/^\/api\/backtests\/(\d+)\/(equity|decisions|orders|fills)$/)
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
