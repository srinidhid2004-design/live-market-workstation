import { execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtemp, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'

const heading = 'Historical backtest \u2014 simulated'

function fixture(action, database) {
  return JSON.parse(execFileSync(python, ['-B', '-m', 'tests.historical_fixture', action, database], {
    cwd: backendDir, encoding: 'utf8', windowsHide: true, timeout: 15_000,
  }))
}

const historicalTest = test.extend({
  historicalBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'backtest-smoke-historical-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.historical_fixture:create_historical_test_app', ['--factory'], {
      HISTORICAL_TEST_DB: database,
    }, { startupTimeout: 15_000 })
    try {
      const started = performance.now()
      const initial = fixture('create', database)
      const seeded = performance.now()
      await service.startBackend()
      console.log('Injected historical fixture setup (milliseconds):', JSON.stringify({
        seed: Math.round(seeded - started), readiness: Math.round(performance.now() - seeded),
      }))
      await use({ initial, inspect: () => fixture('inspect', database),
        restart: async () => { await service.stopBackend(); await service.startBackend() } })
    } finally {
      try {
        await service.stopBackend()
        await assertBackendPortClosed()
      } finally {
        for (const name of ['constructed.sqlite', 'constructed-source.sqlite']) {
          for (const suffix of ['', '-journal', '-wal', '-shm']) await rm(join(directory, name + suffix), { force: true })
        }
        await rmdir(directory)
      }
    }
  // The two independently bounded 15-second phases need one setup budget plus overhead.
  }, { timeout: 35_000 }],
})

function collectErrors(page, errors, external) {
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
  page.on('request', request => {
    const url = new URL(request.url())
    if (['http:', 'https:'].includes(url.protocol) && url.hostname !== '127.0.0.1') external.push(url.hostname)
  })
  page.on('websocket', socket => {
    const url = new URL(socket.url())
    if (url.hostname !== '127.0.0.1') external.push(url.hostname)
  })
}

async function api(request, method, path, expectedStatus = 200, payload) {
  const response = await request[method](`http://127.0.0.1:8000${path}`, { data: payload, timeout: 8000 })
  try {
    expect(response.status()).toBe(expectedStatus)
    return await response.json()
  } finally { await response.dispose() }
}

async function openBacktest(page) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Open historical backtest', exact: true }).click()
  const region = page.getByRole('region', { name: heading, exact: true })
  await expect(region.getByRole('heading', { name: heading, exact: true })).toBeVisible()
  return region
}

async function detailFields(region, label, expected) {
  const details = region.locator(`dl[aria-label="${label}"]`)
  for (const [name, value] of Object.entries(expected)) {
    await expect(details.getByText(name, { exact: true }).locator('..').locator('dd')).toHaveText(String(value))
  }
}

async function result(region, equity, shares) {
  await detailFields(region, 'Simulated backtest result', { 'Final equity (USD)': equity, 'Open shares': shares })
}

function runPayload(dataset, historical = true) {
  return { request_id: randomUUID(), dataset_id: dataset.dataset_id,
    content_hash: dataset.content_hash, provenance_hash: dataset.provenance_hash,
    short_window: historical ? 5 : 2, long_window: historical ? 20 : 3,
    initial_cash: historical ? '10000' : '1000', entry_quantity: historical ? 10 : 4,
    fee: '0', slippage: '0' }
}

function verifyHistorical(snapshot, runId) {
  expect(snapshot).toMatchObject({ schema_version: 2, integrity: 'ok', foreign_key_errors: 0, sidecars: 0 })
  const independent = snapshot.independent.find(row => row.run_id === runId)
  expect(independent).toMatchObject({ cash: '9760', quantity: 0, average_cost: null,
    realized: '-240', unrealized: '0', total: '-240', equity_final: '9760',
    percentage_return: { numerator: '-12', denominator: '5' }, maximum_drawdown: { numerator: '41', denominator: '1017' } })
  expect(independent.fills.map(row => [row.signal_candle, row.execution_candle, row.side, row.quantity, row.price])).toEqual([
    [29, 30, 'buy', 10, '113'], [41, 42, 'sell', 10, '89'],
  ])
  expect(independent.decisions.filter(row => row.signal === 'up' || row.signal === 'down').map(row => [row.candle_index, row.signal])).toEqual([[29, 'up'], [41, 'down']])
  expect(snapshot.tables.backtest_decisions.filter(row => String(row.run_id) === runId)).toHaveLength(50)
  expect(snapshot.tables.backtest_equity_points.filter(row => String(row.run_id) === runId)).toHaveLength(50)
  expect(snapshot.tables.backtest_orders.filter(row => String(row.run_id) === runId)).toHaveLength(2)
  expect(snapshot.tables.backtest_fills.filter(row => String(row.run_id) === runId)).toHaveLength(2)
  return independent
}

historicalTest('injected historical snapshot keeps its provenance distinct and matches the independent daily reference after restart', async ({ historicalBackend, page, context, request }) => {
  const errors = [], external = []
  collectErrors(page, errors, external)
  const initial = historicalBackend.initial
  expect(initial.created.external_network_attempts).toBe(0)
  const dataset = initial.created.historical
  expect(dataset).toMatchObject({ origin_type: 'historical_yahoo', source_name: 'yahoo_finance',
    symbol: 'AAPL', interval: '1d', candle_count: 50, adjustment: 'unadjusted' })
  let region = await openBacktest(page)
  for (const [label, value] of [['Short SMA window', '5'], ['Long SMA window', '20'], ['Starting cash (USD)', '10000'], ['Entry quantity (whole shares)', '10']]) {
    await expect(region.getByLabel(label, { exact: true })).toHaveValue(value)
  }
  await region.getByLabel('Saved immutable dataset', { exact: true }).selectOption(dataset.dataset_id)
  await expect(region.getByText('Yahoo Finance historical snapshot', { exact: true })).toBeVisible()
  await expect(region.getByText('Static snapshot \u2014 not live', { exact: true })).toBeVisible()
  await expect(region.getByText('Injected provider fixture - not an actual Yahoo receipt.', { exact: true })).toBeVisible()
  await detailFields(region, 'Immutable backtest dataset', {
    Source: 'yahoo_finance', 'Symbol / interval': 'AAPL / 1d', 'Candle count': 50,
    'Requested start UTC': dataset.requested_start_utc, 'Requested end UTC': dataset.requested_end_utc,
    'First candle UTC': dataset.first_candle_utc, 'Last candle UTC': dataset.last_candle_utc,
    Adjustment: 'unadjusted', 'Source / normalized timezone': 'America/New_York / UTC',
    'Retrieved UTC': '2026-01-02T00:00:00.000000Z', 'yfinance version': '1.8.0',
    'Content fingerprint': dataset.content_hash, 'Provenance fingerprint': dataset.provenance_hash,
  })
  for (const label of ['Actual start UTC', 'Actual end UTC', 'Corporate-action policy', 'Corporate-action records', 'Missing-bar policy', 'Missing sessions', 'Snapshot limitation', 'Volume policy']) {
    await expect(region.locator('dl[aria-label="Immutable backtest dataset"]').getByText(label, { exact: true })).toBeVisible()
  }
  const pending = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === '/api/backtests')
  await region.getByRole('button', { name: 'Run backtest', exact: true }).click()
  const response = await pending
  expect(response.status()).toBe(201)
  const created = await response.json(), submitted = response.request().postDataJSON()
  expect(submitted).toMatchObject({ short_window: 5, long_window: 20, initial_cash: '10000', entry_quantity: 10, fee: '0', slippage: '0' })
  await detailFields(region, 'Simulated backtest result', {
    'Final cash (USD)': '9760.00', 'Open shares': 0, 'Average cost (USD)': 'Unavailable',
    'Realized P&L (USD)': '-240.00', 'Unrealized P&L (USD)': '0.00', 'Total P&L (USD)': '-240.00',
    'Final equity (USD)': '9760.00', 'Absolute return (USD)': '-240.00',
    'Percentage return': '-2.4%', 'Maximum drawdown': created.summary.display.maximum_drawdown,
    Orders: 2, 'Filled orders': 2, Fills: 2, 'Unfilled orders': 0,
  })
  await expect(region.getByText(/not financial advice.*future profitability/i)).toBeVisible()
  await expect(region.getByText('The final simulated position is flat.', { exact: true })).toBeVisible()
  const historicalChart = region.locator('.historical-chart-evidence')
  await expect(historicalChart.getByText('Yahoo Finance historical snapshot', { exact: true })).toBeVisible()
  await expect(historicalChart.getByText('Static snapshot — not live', { exact: true })).toBeVisible()
  await expect(historicalChart.getByText('SMA 5', { exact: true })).toBeVisible()
  await expect(historicalChart.getByText('SMA 20', { exact: true })).toBeVisible()
  await expect(historicalChart.getByText('▲ Upward crossover', { exact: true })).toBeVisible()
  await expect(historicalChart.getByText('▼ Downward crossover', { exact: true })).toBeVisible()
  await expect(historicalChart.getByText("Completed candles only. A crossover signal can fill only at a later candle's open — never on the signal candle or from future information.", { exact: true })).toBeVisible()
  await expect(historicalChart.getByText('Visible crossover markers: 1 upward / 1 downward.', { exact: true })).toBeVisible()
  await expect(historicalChart.locator('.historical-price-chart canvas').first()).toBeVisible()
  await expect(region.getByText(/^The saved historical price\/SMA chart is unavailable\./)).toHaveCount(0)
  await expect(region.getByText('Simulated close-equity and drawdown curves. Top pane: equity in USD, solid line. Bottom pane: drawdown in percent, dashed line. Equivalent values appear in the equity and drawdown table below.', { exact: true })).toBeVisible()
  await expect(region.locator('.equity-chart canvas').first()).toBeVisible()
  await expect(region.getByText('The equity/drawdown curves are unavailable. The equivalent equity/drawdown table remains readable.', { exact: true })).toHaveCount(0)
  const final = historicalBackend.inspect()
  const independent = verifyHistorical(final, created.run_id)
  expect(final.manual_sha256).toBe(initial.manual_sha256)
  expect(final.source_sha256).toBe(initial.source_sha256)
  expect(final.datasets_sha256).toBe(initial.datasets_sha256)
  const equities = region.getByRole('table', { name: 'Simulated backtest equity and drawdown', exact: true })
  await expect(equities.locator('tbody tr')).toHaveCount(50)
  for (let index = 0; index < independent.equity.length; index++) {
    await expect(equities.locator('tbody tr').nth(index).locator('th,td').nth(4)).toHaveText(`${independent.equity[index]}.00`)
  }
  const decisionDisclosure = region.locator('summary').filter({ hasText: /^Simulated backtest decision history$/ })
  await decisionDisclosure.focus()
  await decisionDisclosure.press('Enter')
  await expect(region.getByRole('table', { name: 'Simulated backtest decisions', exact: true }).locator('tbody tr')).toHaveCount(50)
  const fillsDisclosure = region.locator('summary').filter({ hasText: /^Simulated backtest fill history$/ })
  await fillsDisclosure.focus()
  await fillsDisclosure.press('Enter')
  const fills = region.getByRole('table', { name: 'Simulated backtest fills', exact: true }).locator('tbody tr')
  await expect(fills).toHaveCount(2)
  await expect(fills.nth(0).locator('th,td').nth(4)).toHaveText('113')
  await expect(fills.nth(1).locator('th,td').nth(4)).toHaveText('89')
  expect(await api(request, 'post', '/api/backtests', 201, submitted)).toEqual(created)
  await api(request, 'post', '/api/backtests', 409, { ...submitted, entry_quantity: 11 })
  expect(historicalBackend.inspect()).toEqual(final)
  expect((await api(request, 'get', '/api/historical-fixture/network')).external_network_attempts).toBe(0)
  await page.close()
  await historicalBackend.restart()
  const restarted = await context.newPage()
  collectErrors(restarted, errors, external)
  region = await openBacktest(restarted)
  await region.getByLabel('Saved immutable dataset', { exact: true }).selectOption(dataset.dataset_id)
  await region.getByLabel('Saved simulated run', { exact: true }).selectOption(created.run_id)
  await result(region, '9760.00', 0)
  expect(await api(request, 'post', '/api/backtests', 201, submitted)).toEqual(created)
  expect(historicalBackend.inspect()).toEqual(final)
  expect((await api(request, 'get', '/api/historical-fixture/network')).external_network_attempts).toBe(0)
  expect(errors).toEqual([])
  expect(external).toEqual([])
  console.log('Injected historical browser evidence (not an actual Yahoo receipt):', JSON.stringify({
    dataset_id: dataset.dataset_id, content_hash: dataset.content_hash, provenance_hash: dataset.provenance_hash,
    run_id: created.run_id, independent, database_sha256: final.database_sha256,
    manual_sha256: final.manual_sha256, source_sha256: final.source_sha256,
    restart_equal: true, application_errors: errors.length, external_requests: external.length,
    python_external_attempts: 0,
  }))
})

historicalTest('retired historical and constructed dataset, run and equity responses cannot cross the active boundary', async ({ historicalBackend, page, request }) => {
  const errors = [], external = []
  collectErrors(page, errors, external)
  const historical = historicalBackend.initial.created.historical
  const constructed = historicalBackend.initial.created.constructed
  const historicalRun = await api(request, 'post', '/api/backtests', 201, runPayload(historical))
  const constructedRun = await api(request, 'post', '/api/backtests', 201, runPayload(constructed, false))
  const baseline = historicalBackend.inspect()
  verifyHistorical(baseline, historicalRun.run_id)
  const held = []
  let holdPath = null
  let staleListingDataset = null
  await page.addInitScript(() => {
    const matches = path => /^\/api\/backtests\/(?:datasets|[0-9]+(?:\/equity)?)$/.test(path)
    const nativeFetch = window.fetch.bind(window)
    window.__historicalDelivered = {}
    window.fetch = (input, options) => {
      const path = new URL(input, location.href).pathname
      if (!matches(path)) return nativeFetch(input, options)
      return new Promise((resolve, reject) => {
        nativeFetch(input, { ...options, signal: undefined }).then(async response => {
          // Own the body before delivering the response, regardless of page retirement.
          const body = await response.clone().json()
          response.json = () => Promise.resolve(structuredClone(body))
          resolve(response)
          // Resolve first so the application checks its generation and any copied JSON
          // before delivery is acknowledged, even when retirement skips json() entirely.
          queueMicrotask(() => queueMicrotask(() => {
            window.__historicalDelivered[path] = (window.__historicalDelivered[path] ?? 0) + 1
          }))
        }).catch(reject)
      })
    }
  })
  await page.route(url => /^\/api\/backtests\/(?:datasets|[0-9]+(?:\/equity)?)$/.test(url.pathname), async route => {
    // This independently owned payload survives the page retiring its original request.
    const upstream = await request.get(route.request().url())
    const status = upstream.status()
    let json = await upstream.json()
    await upstream.dispose()
    const path = new URL(route.request().url()).pathname
    if (path === holdPath) {
      holdPath = null
      if (path === '/api/backtests/datasets') {
        // A valid earlier page omits the newly active origin; retirement must reject it.
        json = { ...json, items: json.items.filter(row => row.dataset_id === staleListingDataset), next_cursor: null }
        staleListingDataset = null
      }
      const ready = Promise.withResolvers(), finished = Promise.withResolvers()
      held.push({ ready, finished, path })
      try { await ready.promise; await route.fulfill({ status, json }) } finally { finished.resolve() }
    } else await route.fulfill({ status, json })
  })
  try {
    const region = await openBacktest(page)
    const datasets = region.getByLabel('Saved immutable dataset', { exact: true })
    const runs = region.getByLabel('Saved simulated run', { exact: true })
    const delivered = path => page.evaluate(key => window.__historicalDelivered[key] ?? 0, path)
    async function release(item) {
      const before = await delivered(item.path)
      item.ready.resolve()
      await item.finished.promise
      await expect.poll(() => delivered(item.path)).toBeGreaterThan(before)
    }
    const combinations = [
      [historical, historicalRun, constructed, constructedRun, '948.00', 4, 'dataset'],
      [constructed, constructedRun, historical, historicalRun, '9760.00', 0, 'dataset'],
      [historical, historicalRun, constructed, constructedRun, '948.00', 4, 'run'],
      [constructed, constructedRun, historical, historicalRun, '9760.00', 0, 'run'],
      [historical, historicalRun, constructed, constructedRun, '948.00', 4, 'equity'],
      [constructed, constructedRun, historical, historicalRun, '9760.00', 0, 'equity'],
    ]
    for (const [oldDataset, oldRun, activeDataset, activeRun, equity, shares, kind] of combinations) {
      await datasets.selectOption(oldDataset.dataset_id)
      holdPath = kind === 'dataset' ? '/api/backtests/datasets' : `/api/backtests/${oldRun.run_id}${kind === 'equity' ? '/equity' : ''}`
      const expectedHeld = held.length + 1
      if (kind === 'dataset') {
        staleListingDataset = oldDataset.dataset_id
        await region.getByRole('button', { name: 'Reload saved datasets', exact: true }).click()
      } else await runs.selectOption(oldRun.run_id)
      await expect.poll(() => held.length).toBe(expectedHeld)
      await datasets.selectOption(activeDataset.dataset_id)
      await runs.selectOption(activeRun.run_id)
      await result(region, equity, shares)
      const table = region.getByRole('table', { name: 'Simulated backtest equity and drawdown', exact: true })
      await expect(table.locator('tbody tr')).toHaveCount(activeDataset.candle_count)
      await release(held.at(-1))
      await expect(datasets).toHaveValue(activeDataset.dataset_id)
      await expect(runs).toHaveValue(activeRun.run_id)
      await result(region, equity, shares)
      await expect(table.locator('tbody tr')).toHaveCount(activeDataset.candle_count)
      await expect(table.locator('tbody tr').last().locator('th,td').nth(4)).toHaveText(equity)
      await expect(region.locator('dl[aria-label="Immutable backtest dataset"]')
        .getByText(activeDataset.origin_type === 'historical_yahoo' ? 'Yahoo Finance historical snapshot' : 'Constructed', { exact: true })).toBeVisible()
      const historicalChart = region.locator('.historical-chart-evidence')
      if (activeDataset.origin_type === 'historical_yahoo') {
        await expect(historicalChart).toBeVisible()
        await expect(historicalChart.locator('.historical-price-chart canvas').first()).toBeVisible()
      } else await expect(historicalChart).toHaveCount(0)
    }
    expect(historicalBackend.inspect()).toEqual(baseline)
    expect((await api(request, 'get', '/api/historical-fixture/network')).external_network_attempts).toBe(0)
    expect(errors).toEqual([])
    expect(external).toEqual([])
  } finally {
    for (const item of held) item.ready.resolve()
    await page.unrouteAll({ behavior: 'wait' })
  }
})
