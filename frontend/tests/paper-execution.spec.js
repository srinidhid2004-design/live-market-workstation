import { execFileSync } from 'node:child_process'
import { mkdtemp, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'

const accountLabel = 'Simulated account — no real orders'

function evidence(action, database) {
  return JSON.parse(execFileSync(python, ['-B', '-m', 'tests.paper_fixture', action, database], {
    cwd: backendDir, encoding: 'utf8', windowsHide: true, timeout: 8000,
  }))
}

const paperTest = test.extend({
  paperBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'paper-smoke-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.paper_fixture:create_paper_test_app', ['--factory'], {
      PAPER_TEST_DB: database,
    })
    try {
      const initial = evidence('create', database)
      await service.startBackend()
      await use({
        initial, inspect: () => evidence('inspect', database),
        restart: async () => { await service.stopBackend(); await service.startBackend() },
      })
    } finally {
      try {
        await service.stopBackend()
        await assertBackendPortClosed()
      } finally {
        await rm(database, { force: true })
        await rmdir(directory)
      }
    }
  }, { timeout: 15_000 }],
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

async function openAccount(page) {
  await page.goto('/')
  await expect(page.locator('dl[aria-label="Market feed"] div').filter({ hasText: 'WebSocket' }).locator('dd')).toHaveText('Connected')
  await page.getByRole('button', { name: 'Open simulated account', exact: true }).click()
  await expect(page.getByRole('heading', { name: accountLabel, exact: true })).toBeVisible()
}

async function expectState(page, cash, quantity, average, realized, position, state, pending = 'None') {
  const details = page.locator('dl[aria-label="Simulated account state"]')
  const fields = {
    'Cash balance (USD)': cash, 'Shares held': String(quantity),
    'Average cost (exact USD)': average, 'Fill-realized P&L (exact USD)': realized,
    'Position version': String(position), 'State version': String(state), 'Pending order': pending,
  }
  for (const [label, value] of Object.entries(fields)) {
    await expect(details.locator('div').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')).toHaveText(value)
  }
}

async function action(page, name) {
  const pending = page.waitForResponse(response => response.request().method() === 'POST'
    && /^\/api\/paper\/accounts\/[^/]+\/actions$/.test(new URL(response.url()).pathname))
  await page.getByRole('button', { name, exact: true }).click()
  const response = await pending
  expect(response.status()).toBe(200)
  return { body: await response.json(), payload: response.request().postDataJSON(), url: response.url() }
}

function publicOutcome(body) {
  const pick = (value, fields) => value === null || value === undefined ? value
    : Object.fromEntries(fields.map(field => [field, value[field]]))
  return {
    outcome: body.outcome, action: body.action,
    order: pick(body.order, ['order_id', 'request_id', 'action', 'requested_quantity', 'status',
      'submitted_after_observation_id', 'expected_position_version', 'rejection_code']),
    fill: pick(body.fill, ['fill_id', 'order_id', 'observation_id', 'price_dec', 'quantity']),
  }
}

async function cookieHeaders(context, url) {
  const cookies = await context.cookies(url)
  return cookies.length ? { Cookie: cookies.map(cookie => `${cookie.name}=${cookie.value}`).join('; ') } : {}
}

async function retryRequest(request, context, original) {
  const response = await request.post(original.url, {
    data: original.payload, headers: await cookieHeaders(context, original.url), timeout: 5000,
  })
  try {
    expect(response.status()).toBe(200)
    return await response.json()
  } finally {
    await response.dispose()
  }
}

async function deliver(request, step) {
  const response = await request.post(`http://127.0.0.1:8000/api/paper-fixture/advance?step=${step}`, { timeout: 6000 })
  try {
    expect(response.status()).toBe(202)
    return await response.json()
  } finally {
    await response.dispose()
  }
}

async function networkEvidence(request) {
  const response = await request.get('http://127.0.0.1:8000/api/paper-fixture/network', { timeout: 5000 })
  try {
    expect(response.status()).toBe(200)
    const result = await response.json()
    expect(result).toEqual({ external_network_attempts: 0, source: 'constructed_test', data_mode: 'constructed' })
    return result.external_network_attempts
  } finally { await response.dispose() }
}

function expectLedger(snapshot, count, cash, quantity, average, realized, position, state) {
  expect(snapshot).toMatchObject({ schema_version: 2, integrity: 'ok', foreign_key_errors: 0, sidecars: 0 })
  expect(snapshot.fills).toHaveLength(count)
  expect(snapshot.snapshots).toHaveLength(count)
  expect(snapshot.accounts).toHaveLength(1)
  expect(snapshot.positions).toHaveLength(1)
  expect(snapshot.accounts[0]).toMatchObject({ cash_dec: cash, state_version: state })
  expect(snapshot.positions[0]).toMatchObject({ quantity, position_version: position,
    average_cost_num: average, average_cost_den: average === null ? null : '1' })
  expect(snapshot.independent_ledger[0]).toMatchObject({
    cash: { numerator: cash, denominator: '1' }, quantity,
    average_cost: average === null ? null : { numerator: average, denominator: '1' },
    realized_pnl: { numerator: realized, denominator: '1' },
  })
}

paperTest('atomic simulated orders fill once and retain the exact ledger after backend restart', async ({ page, context, request, paperBackend }, testInfo) => {
  const errors = []
  const external = []
  const counts = {}
  collectErrors(page, errors, external, counts)
  expect(paperBackend.initial).toMatchObject({ schema_version: 2, integrity: 'ok', foreign_key_errors: 0,
    sidecars: 0, observation_count: 1, accounts: [], positions: [], orders: [], fills: [], snapshots: [] })
  await openAccount(page)
  await expect(page.getByLabel('Starting cash (USD)', { exact: true })).toHaveValue('1000')
  await page.getByLabel('Account name', { exact: true }).fill('Constructed AAPL account')
  const creating = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === '/api/paper/accounts')
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  const created = await creating
  expect(created.status()).toBe(201)
  const account = await created.json()
  expect({ simulated: account.simulated, cash_dec: account.cash_dec, quantity: account.quantity,
    position_version: account.position_version, state_version: account.state_version })
    .toEqual({ simulated: true, cash_dec: '1000', quantity: 0, position_version: 0, state_version: 0 })
  await expectState(page, '1000.00', 0, 'Unavailable', '0', 0, 0)

  await page.getByLabel('Quantity', { exact: true }).fill('4')
  const buy = await action(page, 'Buy')
  expect(publicOutcome(buy.body)).toMatchObject({ outcome: 'pending', order: { requested_quantity: 4, status: 'pending', submitted_after_observation_id: '1' } })
  await expectState(page, '1000.00', 0, 'Unavailable', '0', 0, 1, `Pending buy 4 shares (order ${buy.body.order.order_id})`)
  for (const name of ['Buy', 'Sell', 'Close position']) await expect(page.getByRole('button', { name, exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Hold', exact: true })).toBeEnabled()
  await expect(page.getByRole('button', { name: 'Wait', exact: true })).toBeEnabled()
  expect(paperBackend.inspect().fills).toHaveLength(0)
  expect(await deliver(request, 'buy')).toEqual({ observation_id: 2, price: 100 })
  await page.getByRole('button', { name: 'Refresh account', exact: true }).click()
  await expectState(page, '600.00', 4, '100', '0', 1, 2)
  const afterBuy = paperBackend.inspect()
  expectLedger(afterBuy, 1, '600', 4, '100', '0', 1, 2)
  const retriedBuy = await retryRequest(request, context, buy)
  expect(publicOutcome(retriedBuy)).toMatchObject({ outcome: 'filled', order: { order_id: buy.body.order.order_id,
    request_id: buy.payload.request_id }, fill: { fill_id: '1', observation_id: '2' } })
  expect(paperBackend.inspect()).toEqual(afterBuy)

  await page.getByLabel('Quantity', { exact: true }).fill('1')
  const sell = await action(page, 'Sell')
  expect(publicOutcome(sell.body)).toMatchObject({ outcome: 'pending', order: { requested_quantity: 1, expected_position_version: 1 } })
  expect(await deliver(request, 'sell')).toEqual({ observation_id: 3, price: 110 })
  await page.getByRole('button', { name: 'Refresh account', exact: true }).click()
  await expectState(page, '710.00', 3, '100', '10', 2, 4)
  expectLedger(paperBackend.inspect(), 2, '710', 3, '100', '10', 2, 4)

  const close = await action(page, 'Close position')
  expect(Object.hasOwn(close.payload, 'quantity')).toBe(false)
  expect(publicOutcome(close.body)).toMatchObject({ outcome: 'pending', order: { action: 'close', requested_quantity: 3, expected_position_version: 2 } })
  expect(paperBackend.inspect().orders[2]).toMatchObject({ action: 'close', requested_quantity: 3, status: 'pending' })
  expect(await deliver(request, 'close')).toEqual({ observation_id: 4, price: 105 })
  await page.getByRole('button', { name: 'Refresh account', exact: true }).click()
  await expectState(page, '1025.00', 0, 'Unavailable', '25', 3, 6)
  expectLedger(paperBackend.inspect(), 3, '1025', 0, null, '25', 3, 6)

  const rejected = await action(page, 'Sell')
  expect(publicOutcome(rejected.body)).toMatchObject({ outcome: 'rejected', order: { status: 'rejected', requested_quantity: 1 } })
  expect(rejected.body.order.rejection_code).toBe('position_quantity_unavailable')
  await expectState(page, '1025.00', 0, 'Unavailable', '25', 3, 7)
  await expect(page.getByLabel('Quantity', { exact: true })).toHaveValue('1')
  const beforeNoops = paperBackend.inspect()
  for (const name of ['Hold', 'Wait']) {
    const result = await action(page, name)
    expect(publicOutcome(result.body)).toMatchObject({ outcome: 'unchanged', action: name.toLowerCase(), order: null, fill: null })
    expect(paperBackend.inspect()).toEqual(beforeNoops)
  }
  const beforeRestart = paperBackend.inspect()
  expectLedger(beforeRestart, 3, '1025', 0, null, '25', 3, 7)
  expect(beforeRestart.orders.map(row => [row.order_id, row.action, row.requested_quantity, row.status])).toEqual([
    [1, 'buy', 4, 'filled'], [2, 'sell', 1, 'filled'], [3, 'close', 3, 'filled'], [4, 'sell', 1, 'rejected'],
  ])
  expect(beforeRestart.fills.map(row => [row.fill_id, row.observation_id, row.price_dec, row.state_version_after,
    row.position_version_before, row.position_version_after])).toEqual([
    [1, 2, '100', 2, 0, 1], [2, 3, '110', 4, 1, 2], [3, 4, '105', 6, 2, 3],
  ])
  expect(beforeRestart.fills.map(row => [row.fees_dec, row.source_time_utc, row.receipt_time_utc, row.executed_at_utc])).toEqual([
    ['0', '2026-11-09T14:30:10.000000Z', '2026-11-09T14:30:11.000000Z', '2026-11-09T14:30:11.000000Z'],
    ['0', '2026-11-09T14:30:20.000000Z', '2026-11-09T14:30:21.000000Z', '2026-11-09T14:30:21.000000Z'],
    ['0', '2026-11-09T14:30:30.000000Z', '2026-11-09T14:30:31.000000Z', '2026-11-09T14:30:31.000000Z'],
  ])
  expect(beforeRestart.snapshots.map(row => [row.snapshot_id, row.fill_id, row.observed_prefix_id, row.position_version])).toEqual([
    [1, 1, 2, 1], [2, 2, 3, 2], [3, 3, 4, 3],
  ])
  expect(beforeRestart.observations.map(row => [row.observation_id, row.price])).toEqual([[1, 99], [2, 100], [3, 110], [4, 105]])
  expect(beforeRestart.baseline_sha256).toBe(paperBackend.initial.baseline_sha256)
  const firstProcessNetworkAttempts = await networkEvidence(request)

  await page.close()
  await paperBackend.restart()
  const restarted = await context.newPage()
  collectErrors(restarted, errors, external, counts)
  await openAccount(restarted)
  await restarted.getByRole('combobox', { name: 'Simulated account', exact: true }).selectOption(account.account_id)
  await expectState(restarted, '1025.00', 0, 'Unavailable', '25', 3, 7)
  const orderTable = restarted.getByRole('table', { name: 'Simulated order history', exact: true })
  const fillTable = restarted.getByRole('table', { name: 'Simulated fill history', exact: true })
  await expect(orderTable.locator('tbody tr')).toHaveCount(4)
  await expect(fillTable.locator('tbody tr')).toHaveCount(3)
  for (const order of beforeRestart.orders) {
    const row = orderTable.getByRole('row').filter({ has: restarted.getByRole('rowheader', { name: String(order.order_id), exact: true }) })
    const cells = row.locator('th, td')
    await expect(cells.nth(1)).toHaveText(order.request_id)
    await expect(cells.nth(2)).toHaveText(order.action)
    await expect(cells.nth(3)).toHaveText(String(order.requested_quantity))
    await expect(cells.nth(4)).toHaveText(order.status)
    await expect(cells.nth(5)).toHaveText(order.rejection_code ?? 'None')
  }
  for (const [id, observation, price] of [['1', '2', '100.00'], ['2', '3', '110.00'], ['3', '4', '105.00']]) {
    const row = fillTable.getByRole('row').filter({ has: restarted.getByRole('rowheader', { name: id, exact: true }) })
    const cells = row.locator('th, td')
    const stored = beforeRestart.fills.find(fill => fill.fill_id === Number(id))
    await expect(cells.nth(1)).toHaveText(String(stored.order_id))
    await expect(cells.nth(2)).toHaveText(observation)
    await expect(cells.nth(4)).toHaveText(String(stored.quantity))
    await expect(cells.nth(5)).toHaveText(price)
    await expect(cells.nth(6)).toHaveText(/^0(?:\.00)?$/)
    await expect(cells.nth(7)).toHaveText(stored.source_time_utc)
    await expect(cells.nth(8)).toHaveText(stored.receipt_time_utc)
    await expect(cells.nth(9)).toHaveText(stored.executed_at_utc)
  }
  const lookupUrl = `${buy.url.slice(0, buy.url.lastIndexOf('/'))}/orders/by-request/${encodeURIComponent(buy.payload.request_id)}`
  const lookup = await request.get(lookupUrl, { headers: await cookieHeaders(context, lookupUrl), timeout: 5000 })
  try {
    expect(lookup.status()).toBe(200)
    expect(publicOutcome(await lookup.json())).toMatchObject({ order: { order_id: buy.body.order.order_id, status: 'filled' }, fill: { fill_id: '1' } })
  } finally { await lookup.dispose() }
  expect(publicOutcome(await retryRequest(request, context, buy))).toMatchObject({ outcome: 'filled', order: { order_id: buy.body.order.order_id }, fill: { fill_id: '1' } })
  expect(paperBackend.inspect()).toEqual(beforeRestart)
  const restartedProcessNetworkAttempts = await networkEvidence(request)
  await expectState(restarted, '1025.00', 0, 'Unavailable', '25', 3, 7)
  await restarted.mouse.move(0, 0)
  await restarted.screenshot({ path: testInfo.outputPath('constructed-paper-account.png'), fullPage: true })
  expect(errors).toEqual([])
  expect(external).toEqual([])
  console.log('Constructed simulated execution evidence:', JSON.stringify({
    account_id: account.account_id, request_ids: beforeRestart.orders.map(row => row.request_id),
    orders: beforeRestart.orders.map(row => ({ order_id: row.order_id, action: row.action, quantity: row.requested_quantity, status: row.status, reason: row.rejection_code })),
    ledger: beforeRestart.independent_ledger[0], baseline_sha256: beforeRestart.baseline_sha256,
    observations_sha256: beforeRestart.observations_sha256, observation_count: beforeRestart.observation_count,
    browser_requests: counts, fixture_advances: 3, identical_retries: 2, historical_lookups: 1,
    restart_equal: true, application_errors: errors.length, external_requests: external.length,
    python_external_attempts: [firstProcessNetworkAttempts, restartedProcessNetworkAttempts],
  }))
})
