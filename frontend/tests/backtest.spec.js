import { execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtemp, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'

const heading = 'Historical backtest \u2014 simulated'
const source = 'constructed_backtest_test'
const expectedEquity = ['1000', '1000', '1000', '1000', '1000', '996', '972', '1016', '1016', '1024', '948']
const expectedActions = ['wait', 'wait', 'wait', 'wait', 'buy', 'hold', 'close', 'wait', 'buy', 'hold', 'close']
const expectedSignals = ['warmup', 'warmup', 'none', 'none', 'up', 'none', 'down', 'none', 'up', 'none', 'down']
const expectedShort = ['Unavailable', '11.5', '8.5', '10', '16', '13', '4', '7', '16', '19.5', '10.5']
const expectedLong = ['Unavailable', 'Unavailable', '10', '10', '13', '13', '9', '7', '11', '52/3', '40/3']

function fixture(action, database) {
  return JSON.parse(execFileSync(python, ['-B', '-m', 'tests.backtest_fixture', action, ...(database ? [database] : [])], {
    cwd: backendDir, encoding: 'utf8', windowsHide: true, timeout: 8000,
  }))
}

const backtestTest = test.extend({
  backtestBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'backtest-smoke-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.backtest_fixture:create_backtest_test_app', ['--factory'], {
      BACKTEST_TEST_DB: database,
    }, { startupTimeout: 15_000 })
    try {
      const initial = fixture('create', database)
      await service.startBackend()
      await use({ initial, inspect: () => fixture('inspect', database), payload: () => fixture('payload'),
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
  }, { timeout: 20_000 }],
})

function collectErrors(page, errors, external, counts) {
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
  page.on('request', request => {
    const url = new URL(request.url())
    if (['http:', 'https:'].includes(url.protocol) && url.hostname !== '127.0.0.1') external.push(url.hostname)
    if (url.pathname.startsWith('/api/')) {
      const key = `${request.method()} ${url.pathname}`
      counts[key] = (counts[key] ?? 0) + 1
    }
  })
  page.on('websocket', socket => {
    if (new URL(socket.url()).hostname !== '127.0.0.1') external.push(new URL(socket.url()).hostname)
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

async function settings(region, cash = '1000') {
  await region.getByLabel('Short SMA window', { exact: true }).fill('2')
  await region.getByLabel('Long SMA window', { exact: true }).fill('3')
  await region.getByLabel('Starting cash (USD)', { exact: true }).fill(cash)
  await region.getByLabel('Entry quantity (whole shares)', { exact: true }).fill('4')
}

async function runFromUi(page, region) {
  const pending = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === '/api/backtests')
  await region.getByRole('button', { name: 'Run backtest', exact: true }).click()
  const response = await pending
  expect(response.status()).toBe(201)
  return { run: await response.json(), payload: response.request().postDataJSON() }
}

async function fields(region, expected) {
  const details = region.locator('dl[aria-label="Simulated backtest result"]')
  for (const [name, value] of Object.entries(expected)) {
    await expect(details.getByText(name, { exact: true }).locator('..').locator('dd')).toHaveText(String(value))
  }
}

async function referenceResult(region, cash = '944.00', equity = '948.00') {
  await fields(region, { 'Final cash (USD)': cash, 'Open shares': '4', 'Average cost (USD)': '18',
    'Realized P&L (USD)': '16.00', 'Unrealized P&L (USD)': '-68.00', 'Total P&L (USD)': '-52.00',
    'Final equity (USD)': equity, 'Absolute return (USD)': '-52.00',
    Orders: '4', 'Filled orders': '3', Fills: '3', 'Unfilled orders': '1' })
}

function verifySql(snapshot) {
  expect(snapshot).toMatchObject({ schema_version: 2, integrity: 'ok', foreign_key_errors: 0, sidecars: 0 })
  expect(snapshot.tables.historical_datasets).toHaveLength(1)
  expect(snapshot.tables.historical_candles).toHaveLength(11)
  expect(snapshot.tables.backtest_runs).toHaveLength(1)
  expect(snapshot.tables.backtest_decisions).toHaveLength(11)
  expect(snapshot.tables.backtest_equity_points).toHaveLength(11)
  expect(snapshot.tables.backtest_orders).toHaveLength(4)
  expect(snapshot.tables.backtest_fills).toHaveLength(3)
  expect(snapshot.independent[0]).toMatchObject({ equity: expectedEquity, cash: '944', quantity: 4,
    average_cost: '18', realized: '16', unrealized: '-68', total: '-52', equity_final: '948',
    percentage_return: { numerator: '-26', denominator: '5' }, maximum_drawdown: { numerator: '19', denominator: '256' } })
  expect(snapshot.independent[0].decisions.map(row => row.action)).toEqual(expectedActions)
  expect(snapshot.independent[0].decisions.map(row => row.signal)).toEqual(expectedSignals)
  expect(snapshot.independent[0].fills.map(row => [row.signal_candle, row.execution_candle, row.side, row.quantity, row.price])).toEqual([
    [5, 6, 'buy', 4, '8'], [7, 8, 'sell', 4, '12'], [9, 10, 'buy', 4, '18'],
  ])
  expect(snapshot.tables.backtest_orders.map(row => [row.submitted_after_candle_index, row.action, row.requested_quantity, row.status, row.reason_code])).toEqual([
    [5, 'buy', 4, 'filled', null], [7, 'close', 4, 'filled', null],
    [9, 'buy', 4, 'filled', null], [11, 'close', 4, 'unfilled', 'no_next_candle'],
  ])
  expect(snapshot.tables.backtest_fills[0].price_dec).toBe('8')
  expect(snapshot.tables.backtest_fills[0].candle_index).toBe(6)
  expect(snapshot.tables.historical_candles[4].close_dec).toBe('19')
  expect(snapshot.tables.backtest_decisions.every(row => row.information_prefix_index === row.candle_index)).toBe(true)
}

backtestTest('constructed sequential SMA backtest preserves its immutable reference, open position and final unfilled close', async ({ page, context, request, backtestBackend }, testInfo) => {
  const errors = [], external = [], counts = {}
  collectErrors(page, errors, external, counts)
  expect(backtestBackend.initial.manual_counts).toEqual({ observations: 0, indicator_configurations: 0,
    paper_accounts: 0, paper_positions: 0, paper_orders: 0, paper_fills: 0, paper_pnl_snapshots: 0 })
  let region = await openBacktest(page)
  await expect(region.getByLabel('Short SMA window', { exact: true })).toHaveValue('5')
  await expect(region.getByLabel('Long SMA window', { exact: true })).toHaveValue('20')
  await expect(region.getByLabel('Starting cash (USD)', { exact: true })).toHaveValue('10000')
  await expect(region.getByLabel('Entry quantity (whole shares)', { exact: true })).toHaveValue('10')
  await expect(region.getByText(/No saved.*datasets|No immutable.*datasets|No constructed.*datasets/i)).toBeVisible()
  const input = backtestBackend.payload()
  const dataset = await api(request, 'post', '/api/backtests/datasets/import', 201, input)
  const duplicate = await api(request, 'post', '/api/backtests/datasets/import', 201, input)
  expect(duplicate).toEqual(dataset)
  await region.getByRole('button', { name: 'Reload saved datasets', exact: true }).click()
  await region.getByLabel('Saved immutable dataset', { exact: true }).selectOption(dataset.dataset_id)
  await expect(region.getByText('Constructed', { exact: true })).toBeVisible()
  await expect(region.getByText(source, { exact: true })).toBeVisible()
  await expect(region.getByText(dataset.content_hash, { exact: true })).toBeVisible()
  await settings(region)
  const created = await runFromUi(page, region)
  await referenceResult(region)
  await fields(region, { 'Percentage return': '-5.2%', 'Maximum drawdown': '7.421875%' })
  await expect(region.getByText('no_next_candle', { exact: false }).first()).toBeVisible()
  await expect(region.getByText(/final simulated position remains open/i)).toBeVisible()
  const equities = region.getByRole('table', { name: 'Simulated backtest equity and drawdown', exact: true })
  await expect(equities.locator('tbody tr')).toHaveCount(11)
  for (let index = 0; index < expectedEquity.length; index++) {
    await expect(equities.locator('tbody tr').nth(index).locator('th,td').nth(4)).toHaveText(`${expectedEquity[index]}.00`)
  }
  const decisionDisclosure = region.locator('summary').filter({ hasText: /^Simulated backtest decision history$/ })
  await decisionDisclosure.focus()
  await decisionDisclosure.press('Enter')
  const decisions = region.getByRole('table', { name: 'Simulated backtest decisions', exact: true })
  await expect(decisions.locator('tbody tr')).toHaveCount(11)
  for (let index = 0; index < expectedActions.length; index++) {
    const cells = decisions.locator('tbody tr').nth(index).locator('th,td')
    await expect(cells.nth(0)).toHaveText(String(index + 1))
    await expect(cells.nth(1)).toHaveText(String(index + 1))
    await expect(cells.nth(2)).toHaveText(expectedShort[index])
    await expect(cells.nth(3)).toHaveText(expectedLong[index])
    await expect(cells.nth(5)).toHaveText(expectedSignals[index])
    await expect(cells.nth(6)).toHaveText(expectedActions[index])
  }
  await expect(decisions.locator('tbody tr').nth(9)).toContainText('52/3')
  await expect(decisions.locator('tbody tr').nth(10)).toContainText('40/3')
  await expect(region.getByRole('table', { name: 'Simulated backtest orders', exact: true }).locator('tbody tr')).toHaveCount(4)
  const fillDisclosure = region.locator('summary').filter({ hasText: /^Simulated backtest fill history$/ })
  await fillDisclosure.focus()
  await fillDisclosure.press('Enter')
  const fillRows = region.getByRole('table', { name: 'Simulated backtest fills', exact: true }).locator('tbody tr')
  await expect(fillRows).toHaveCount(3)
  for (const [index, price, signal, available] of [[0, '8', '35', '36'], [1, '12', '37', '38'], [2, '18', '39', '40']]) {
    const cells = fillRows.nth(index).locator('th,td')
    await expect(cells.nth(4)).toHaveText(price)
    await expect(cells.nth(5)).toHaveText(`2026-11-09T14:${signal}:00.000000Z`)
    await expect(cells.nth(6)).toHaveText(`2026-11-09T14:${signal}:00.000000Z`)
    await expect(cells.nth(7)).toHaveText(`2026-11-09T14:${available}:00.000000Z`)
  }
  await expect(region.getByText(/not financial advice.*future profitability/i)).toBeVisible()
  const final = backtestBackend.inspect()
  verifySql(final)
  expect(final.manual_sha256).toBe(backtestBackend.initial.manual_sha256)
  expect(final.source_sha256).toBe(backtestBackend.initial.source_sha256)
  const sqlRun = final.tables.backtest_runs[0]
  expect(String(sqlRun.run_id)).toBe(created.run.run_id)
  expect(await api(request, 'post', '/api/backtests', 201, created.payload)).toEqual(created.run)
  await api(request, 'post', '/api/backtests', 409, { ...created.payload, initial_cash: '1001' })
  expect((await api(request, 'get', `/api/backtests?request_id=${created.payload.request_id}`)).items).toEqual([created.run])
  const firstPage = await api(request, 'get', `/api/backtests/${created.run.run_id}/decisions?limit=2`)
  const nextPage = await api(request, 'get', `/api/backtests/${created.run.run_id}/decisions?limit=2&cursor=${firstPage.next_cursor}`)
  expect(firstPage.items.map(row => row.candle_index)).toEqual([1, 2])
  expect(nextPage.items.map(row => row.candle_index)).toEqual([3, 4])
  expect(backtestBackend.inspect()).toEqual(final)
  const firstNetwork = await api(request, 'get', '/api/backtest-fixture/network')
  expect(firstNetwork.external_network_attempts).toBe(0)
  await page.mouse.move(0, 0)
  await region.screenshot({ path: testInfo.outputPath('constructed-backtest.png') })
  await page.close()
  await backtestBackend.restart()
  const restarted = await context.newPage()
  collectErrors(restarted, errors, external, counts)
  region = await openBacktest(restarted)
  await region.getByLabel('Saved immutable dataset', { exact: true }).selectOption(dataset.dataset_id)
  await region.getByLabel('Saved simulated run', { exact: true }).selectOption(created.run.run_id)
  await referenceResult(region)
  await fields(region, { 'Percentage return': '-5.2%', 'Maximum drawdown': '7.421875%' })
  expect(await api(request, 'post', '/api/backtests', 201, created.payload)).toEqual(created.run)
  expect((await api(request, 'get', `/api/backtests/${created.run.run_id}`))).toEqual(created.run)
  expect(backtestBackend.inspect()).toEqual(final)
  const secondNetwork = await api(request, 'get', '/api/backtest-fixture/network')
  expect(secondNetwork.external_network_attempts).toBe(0)
  expect(errors).toEqual([])
  expect(external).toEqual([])
  console.log('Constructed simulated backtest evidence:', JSON.stringify({ dataset_id: dataset.dataset_id,
    content_hash: dataset.content_hash, provenance_hash: dataset.provenance_hash, run_id: created.run.run_id,
    request_id: created.payload.request_id, independent: final.independent[0], source_sha256: final.source_sha256,
    manual_sha256: final.manual_sha256, datasets_sha256: final.datasets_sha256, database_sha256: final.database_sha256,
    restart_equal: true, browser_requests: counts, application_errors: errors.length,
    external_requests: external.length, python_external_attempts: [firstNetwork.external_network_attempts, secondNetwork.external_network_attempts] }))
})

backtestTest('retired backtest responses cannot replace another dataset, saved run or edited settings', async ({ page, request, backtestBackend }) => {
  const errors = [], external = [], counts = {}
  collectErrors(page, errors, external, counts)
  const input = backtestBackend.payload()
  const datasetA = await api(request, 'post', '/api/backtests/datasets/import', 201, input)
  const datasetB = await api(request, 'post', '/api/backtests/datasets/import', 201, {
    ...input, metadata: { ...input.metadata, description: 'Constructed second immutable selection' },
  })
  const body = (dataset, cash) => ({ request_id: randomUUID(), dataset_id: dataset.dataset_id,
    content_hash: dataset.content_hash, provenance_hash: dataset.provenance_hash,
    short_window: 2, long_window: 3, initial_cash: cash, entry_quantity: 4, fee: '0', slippage: '0' })
  const runA = await api(request, 'post', '/api/backtests', 201, body(datasetA, '1000'))
  const runB = await api(request, 'post', '/api/backtests', 201, body(datasetB, '2000'))
  const baseline = backtestBackend.inspect()
  const held = []
  let holdId = null
  await page.addInitScript(() => {
    const nativeFetch = window.fetch.bind(window)
    window.fetch = (input, options) => /^\/api\/backtests\/[0-9]+$/.test(new URL(input, location.href).pathname)
      ? nativeFetch(input, { ...options, signal: undefined }) : nativeFetch(input, options)
  })
  await page.route(url => /^\/api\/backtests\/[0-9]+$/.test(url.pathname), async route => {
    // This independent API request owns its copied JSON despite retirement of the page request.
    const upstream = await request.get(route.request().url())
    const status = upstream.status(), json = await upstream.json()
    await upstream.dispose()
    if (new URL(route.request().url()).pathname === `/api/backtests/${holdId}`) {
      holdId = null
      const ready = Promise.withResolvers(), finished = Promise.withResolvers()
      held.push({ ready, finished })
      try { await ready.promise; await route.fulfill({ status, json }) } finally { finished.resolve() }
    } else await route.fulfill({ status, json })
  })
  try {
    const region = await openBacktest(page)
    const datasets = region.getByLabel('Saved immutable dataset', { exact: true })
    const runs = region.getByLabel('Saved simulated run', { exact: true })
    await datasets.selectOption(datasetA.dataset_id)
    holdId = runA.run_id
    await runs.selectOption(runA.run_id)
    await expect.poll(() => held.length).toBe(1)
    await datasets.selectOption(datasetB.dataset_id)
    await runs.selectOption(runB.run_id)
    await referenceResult(region, '1944.00', '1948.00')
    held[0].ready.resolve()
    await held[0].finished.promise
    await expect(datasets).toHaveValue(datasetB.dataset_id)
    await expect(runs).toHaveValue(runB.run_id)
    await referenceResult(region, '1944.00', '1948.00')
    holdId = runB.run_id
    await runs.selectOption('')
    await runs.selectOption(runB.run_id)
    await expect.poll(() => held.length).toBe(2)
    await region.getByLabel('Starting cash (USD)', { exact: true }).fill('3000')
    held[1].ready.resolve()
    await held[1].finished.promise
    await expect(region.getByLabel('Starting cash (USD)', { exact: true })).toHaveValue('3000')
    await expect(region.locator('dl[aria-label="Simulated backtest result"]')).toHaveCount(0)
    await runs.selectOption(runB.run_id)
    await referenceResult(region, '1944.00', '1948.00')
    expect(backtestBackend.inspect()).toEqual(baseline)
    expect((await api(request, 'get', '/api/backtest-fixture/network')).external_network_attempts).toBe(0)
    expect(errors).toEqual([])
    expect(external).toEqual([])
  } finally {
    for (const item of held) item.ready.resolve()
    await page.unrouteAll({ behavior: 'wait' })
  }
})
