import { execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtemp, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'

const accountLabel = 'Simulated account \u2014 no real orders'
const pnlLabel = 'Simulated P&L \u2014 no real orders'
const source = 'constructed_pnl_test'
const sourceFilename = 'constructed-source.sqlite'
const expectedRows = [
  ['600.00', '4', '100', '400.00', '0.00', '0.00', '1000.00', '0.00'],
  ['600.00', '4', '100', '440.00', '0.00', '40.00', '1040.00', '40.00'],
  ['710.00', '3', '100', '330.00', '10.00', '30.00', '1040.00', '40.00'],
  ['710.00', '3', '100', '285.00', '10.00', '-15.00', '995.00', '-5.00'],
  ['1025.00', '0', 'Unavailable', '0.00', '25.00', '0.00', '1025.00', '25.00'],
]

function evidence(action, database) {
  return JSON.parse(execFileSync(python, ['-B', '-m', 'tests.pnl_fixture', action, database], {
    cwd: backendDir, encoding: 'utf8', windowsHide: true, timeout: 8000,
  }))
}

const pnlTest = test.extend({
  pnlBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'pnl-smoke-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.pnl_fixture:create_pnl_test_app', ['--factory'], {
      PAPER_PNL_TEST_DB: database,
    })
    try {
      const initial = evidence('create', database)
      await service.startBackend()
      await use({ initial, inspect: () => evidence('inspect', database),
        restart: async () => { await service.stopBackend(); await service.startBackend() } })
    } finally {
      try {
        await service.stopBackend()
        await assertBackendPortClosed()
      } finally {
        await rm(database, { force: true })
        await rm(join(directory, sourceFilename), { force: true })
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

async function fields(page, label, expected) {
  const details = page.locator(`dl[aria-label="${label}"]`)
  for (const [name, value] of Object.entries(expected)) {
    await expect(details.locator('div').filter({ has: page.getByText(name, { exact: true }) }).locator('dd')).toHaveText(String(value))
  }
}

async function refresh(page) {
  await page.getByRole('button', { name: 'Refresh account', exact: true }).click()
}

async function state(page, cash, quantity, average, realized, position, version, accountState = 'Active') {
  await fields(page, 'Simulated account state', { 'Cash balance (USD)': cash, 'Shares held': quantity,
    'Average cost (exact USD)': average, 'Fill-realized P&L (exact USD)': realized,
    'Position version': position, 'State version': version, 'Account state': accountState })
}

async function totals(page, marketValue, realized, unrealized, equity, total) {
  await fields(page, 'Simulated current valuation', { 'Market value (USD)': marketValue,
    'Cumulative realized P&L (USD)': realized, 'Unrealized P&L (USD)': unrealized,
    'Equity (USD)': equity, 'Total P&L (USD)': total })
}

async function action(page, name) {
  const pending = page.waitForResponse(response => response.request().method() === 'POST'
    && /^\/api\/paper\/accounts\/[^/]+\/actions$/.test(new URL(response.url()).pathname))
  await page.getByRole('button', { name, exact: true }).click()
  const response = await pending
  expect(response.status()).toBe(200)
  return { body: await response.json(), payload: response.request().postDataJSON(), url: response.url() }
}

async function api(request, method, url, expectedStatus = 200, payload) {
  const response = await request[method](url, { data: payload, timeout: 6000 })
  try {
    expect(response.status()).toBe(expectedStatus)
    return await response.json()
  } finally { await response.dispose() }
}

async function deliver(request, step, observations, snapshots) {
  const result = await api(request, 'post', `http://127.0.0.1:8000/api/pnl-fixture/advance?step=${step}`, 202)
  expect(result).toEqual({ observation_count: observations, snapshot_count: snapshots })
}

async function history(page, rows = expectedRows) {
  const table = page.getByRole('table', { name: 'Simulated P&L history', exact: true })
  await expect(table.locator('tbody tr')).toHaveCount(rows.length)
  for (let index = 0; index < rows.length; index++) {
    const cells = table.locator('tbody tr').nth(index).locator('th, td')
    await expect(cells.first()).toContainText(`Snapshot ${index + 1}:`)
    await expect(cells.first()).toContainText(source)
    for (let column = 0; column < rows[index].length; column++) await expect(cells.nth(column + 1)).toHaveText(rows[index][column])
  }
}

function safeOutcome(body) {
  return { outcome: body.outcome, order_id: body.order?.order_id,
    fill_id: body.fill?.fill_id, observation_id: body.fill?.observation_id }
}

function expectFiveEvents(snapshot) {
  expect(snapshot).toMatchObject({ schema_version: 2, integrity: 'ok', foreign_key_errors: 0, sidecars: 0, observation_count: 6 })
  expect(snapshot.orders).toHaveLength(3)
  expect(snapshot.orders.every(order => order.status === 'filled')).toBe(true)
  expect(snapshot.fills).toHaveLength(3)
  expect(snapshot.snapshots).toHaveLength(5)
  expect(snapshot.snapshots.map(row => [row.snapshot_id, row.event_type, row.fill_id, row.observed_prefix_id, row.position_version])).toEqual([
    [1, 'fill', 1, 2, 1], [2, 'completed_candle', null, 3, 1], [3, 'fill', 2, 4, 2],
    [4, 'completed_candle', null, 5, 2], [5, 'fill', 3, 6, 3],
  ])
  expect(snapshot.fills.map(fill => [fill.quantity, fill.price_dec, fill.state_version_after,
    fill.position_version_before, fill.position_version_after])).toEqual([[4, '100', 2, 0, 1], [1, '110', 5, 1, 2], [3, '105', 8, 2, 3]])
  expect(snapshot.independent_history[0].events.map(row => [row.cash.numerator, row.quantity,
    row.average_cost?.numerator ?? null, row.market_value.numerator, row.realized.numerator,
    row.unrealized.numerator, row.equity.numerator, row.total.numerator])).toEqual([
    ['600', 4, '100', '400', '0', '0', '1000', '0'], ['600', 4, '100', '440', '0', '40', '1040', '40'],
    ['710', 3, '100', '330', '10', '30', '1040', '40'], ['710', 3, '100', '285', '10', '-15', '995', '-5'],
    ['1025', 0, null, '0', '25', '0', '1025', '25'],
  ])
}

pnlTest('five immutable simulated P&L events survive reset, retry and backend restart', async ({ page, context, request, pnlBackend }, testInfo) => {
  const errors = [], external = [], counts = {}
  collectErrors(page, errors, external, counts)
  expect(pnlBackend.initial).toMatchObject({ schema_version: 2, integrity: 'ok', foreign_key_errors: 0,
    sidecars: 0, observation_count: 1, accounts: [], orders: [], fills: [], snapshots: [] })
  await openAccount(page)
  await page.getByLabel('Account name', { exact: true }).fill('Constructed P&L original')
  const creating = page.waitForResponse(response => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/paper/accounts')
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  const created = await creating
  expect(created.status()).toBe(201)
  const oldAccount = await created.json()
  await state(page, '1000.00', 0, 'Unavailable', '0', 0, 0)
  await expect(page.getByRole('heading', { name: pnlLabel, exact: true })).toBeVisible()
  await totals(page, '0.00', '0.00', '0.00', '1000.00', '0.00')
  await expect(page.getByText('No simulated P&L snapshots yet.', { exact: true })).toBeVisible()

  await page.getByLabel('Quantity', { exact: true }).fill('4')
  const buy = await action(page, 'Buy')
  expect(safeOutcome(buy.body).outcome).toBe('pending')
  await deliver(request, 'buy', 2, 1)
  await refresh(page)
  await state(page, '600.00', 4, '100', '0', 1, 2)
  await totals(page, '400.00', '0.00', '0.00', '1000.00', '0.00')
  await history(page, expectedRows.slice(0, 1))
  await deliver(request, 'form110', 3, 1)
  await deliver(request, 'mark110', 3, 2)
  await refresh(page)
  await state(page, '600.00', 4, '100', '0', 1, 3)
  await totals(page, '440.00', '0.00', '40.00', '1040.00', '40.00')
  await history(page, expectedRows.slice(0, 2))

  await page.getByLabel('Quantity', { exact: true }).fill('1')
  await action(page, 'Sell')
  await deliver(request, 'sell', 4, 3)
  await refresh(page)
  await state(page, '710.00', 3, '100', '10', 2, 5)
  await totals(page, '330.00', '10.00', '30.00', '1040.00', '40.00')
  await history(page, expectedRows.slice(0, 3))
  await deliver(request, 'form95', 5, 3)
  await deliver(request, 'mark95', 5, 4)
  await refresh(page)
  await state(page, '710.00', 3, '100', '10', 2, 6)
  await totals(page, '285.00', '10.00', '-15.00', '995.00', '-5.00')
  await history(page, expectedRows.slice(0, 4))
  const close = await action(page, 'Close position')
  expect(Object.hasOwn(close.payload, 'quantity')).toBe(false)
  expect(close.body.order.requested_quantity).toBe(3)
  await deliver(request, 'close', 6, 5)
  await refresh(page)
  await state(page, '1025.00', 0, 'Unavailable', '25', 3, 8)
  await totals(page, '0.00', '25.00', '0.00', '1025.00', '25.00')
  await history(page)
  const fiveRows = pnlBackend.inspect()
  expectFiveEvents(fiveRows)
  expect(fiveRows.source_sha256).toBe(pnlBackend.initial.source_sha256)
  expect(fiveRows.baseline_sha256).toBe(pnlBackend.initial.baseline_sha256)
  const oldUrl = `http://127.0.0.1:8000/api/paper/accounts/${oldAccount.account_id}`
  const oldPnl = await api(request, 'get', `${oldUrl}/pnl?limit=100`)
  expect(oldPnl.items.map(row => [row.snapshot_id, row.event_type, row.cash_dec, row.position_quantity])).toEqual([
    ['1', 'fill', '600', 4], ['2', 'completed_candle', '600', 4], ['3', 'fill', '710', 3],
    ['4', 'completed_candle', '710', 3], ['5', 'fill', '1025', 0],
  ])
  const firstPage = await api(request, 'get', `${oldUrl}/pnl?limit=2`)
  const nextPage = await api(request, 'get', `${oldUrl}/pnl?limit=2&cursor=${firstPage.next_cursor}`)
  expect(firstPage.items.map(row => row.snapshot_id)).toEqual(['1', '2'])
  expect(nextPage.items.map(row => row.snapshot_id)).toEqual(['3', '4'])
  const firstNetwork = await api(request, 'get', 'http://127.0.0.1:8000/api/pnl-fixture/network')
  expect(firstNetwork).toEqual({ external_network_attempts: 0, source, data_mode: 'constructed' })

  await page.getByRole('button', { name: 'Reset simulated account', exact: true }).click()
  const resetButton = page.getByRole('button', { name: 'Archive and create simulated account', exact: true })
  await expect(resetButton).toBeDisabled()
  await page.getByLabel('New account name after reset', { exact: true }).fill('Constructed P&L reset')
  await expect(page.getByLabel('Reset starting cash (USD)', { exact: true })).toHaveValue('1000')
  await page.getByLabel('I confirm this archives the selected simulated account and preserves its history.', { exact: true }).check()
  const resetting = page.waitForResponse(response => response.request().method() === 'POST' && new URL(response.url()).pathname === `/api/paper/accounts/${oldAccount.account_id}/reset`)
  await resetButton.click()
  const resetResponse = await resetting
  expect(resetResponse.status()).toBe(200)
  const resetResult = await resetResponse.json()
  const resetPayload = resetResponse.request().postDataJSON()
  expect(resetPayload).toMatchObject({ confirm: 'archive_and_create', expected_state_version: 8, name: 'Constructed P&L reset' })
  expect(resetResult.old_account_id).toBe(oldAccount.account_id)
  const newAccount = resetResult.account
  expect(newAccount.account_id).not.toBe(oldAccount.account_id)
  expect(newAccount.context_id).not.toBe(oldAccount.context_id)
  await state(page, '1000.00', 0, 'Unavailable', '0', 0, 0)
  await totals(page, '0.00', '0.00', '0.00', '1000.00', '0.00')
  await expect(page.getByText('No simulated P&L snapshots yet.', { exact: true })).toBeVisible()
  await expect(page.getByLabel('Simulated reset result', { exact: true })).toContainText(`Account ${oldAccount.account_id} is archived. New account ${newAccount.account_id}`)
  await page.getByRole('button', { name: 'View archived account', exact: true }).click()
  await state(page, '1025.00', 0, 'Unavailable', '25', 3, 9, 'Archived')
  await history(page)
  for (const name of ['Buy', 'Sell', 'Close position', 'Hold', 'Wait']) await expect(page.getByRole('button', { name, exact: true })).toBeDisabled()
  await page.mouse.move(0, 0)
  await page.locator('section.paper-account').screenshot({ path: testInfo.outputPath('constructed-pnl.png') })

  const afterReset = pnlBackend.inspect()
  expectFiveEvents(afterReset)
  expect(afterReset.accounts.map(row => [row.account_id, row.state, row.supersedes_account_id, row.cash_dec, row.state_version])).toEqual([
    [Number(oldAccount.account_id), 'archived', null, '1025', 9], [Number(newAccount.account_id), 'active', Number(oldAccount.account_id), '1000', 0],
  ])
  expect(afterReset.snapshots).toEqual(fiveRows.snapshots)
  expect(afterReset.fills).toEqual(fiveRows.fills)
  expect(afterReset.orders).toEqual(fiveRows.orders)
  expect(afterReset.observations_sha256).toBe(fiveRows.observations_sha256)
  expect((await api(request, 'post', `${oldUrl}/reset`, 200, resetPayload)).account.account_id).toBe(newAccount.account_id)
  await api(request, 'post', `${oldUrl}/reset`, 409, { ...resetPayload, name: 'Conflicting reset' })
  await api(request, 'post', buy.url, 409, { ...buy.payload, request_id: randomUUID() })
  expect(safeOutcome(await api(request, 'post', buy.url, 200, buy.payload))).toEqual({ outcome: 'filled', order_id: '1', fill_id: '1', observation_id: '2' })
  expect(pnlBackend.inspect()).toEqual(afterReset)

  await page.close()
  await pnlBackend.restart()
  const restarted = await context.newPage()
  collectErrors(restarted, errors, external, counts)
  await openAccount(restarted)
  await restarted.getByRole('combobox', { name: 'Simulated account', exact: true }).selectOption(newAccount.account_id)
  await state(restarted, '1000.00', 0, 'Unavailable', '0', 0, 0)
  await totals(restarted, '0.00', '0.00', '0.00', '1000.00', '0.00')
  await fields(restarted, 'Simulated account state', { 'Replaces archived account': oldAccount.account_id })
  await expect(restarted.getByText('No simulated P&L snapshots yet.', { exact: true })).toBeVisible()
  await restarted.getByRole('combobox', { name: 'Simulated account', exact: true }).selectOption(oldAccount.account_id)
  await state(restarted, '1025.00', 0, 'Unavailable', '25', 3, 9, 'Archived')
  await history(restarted)
  expect(await api(request, 'get', `${oldUrl}/pnl?limit=100`)).toEqual(oldPnl)
  const resetLookup = await api(request, 'get', `http://127.0.0.1:8000/api/paper/accounts?creation_request_id=${encodeURIComponent(resetPayload.request_id)}`)
  expect(resetLookup.accounts.map(account => [account.account_id, account.supersedes_account_id])).toEqual([[newAccount.account_id, oldAccount.account_id]])
  expect((await api(request, 'post', `${oldUrl}/reset`, 200, resetPayload)).account.account_id).toBe(newAccount.account_id)
  expect(pnlBackend.inspect()).toEqual(afterReset)
  const secondNetwork = await api(request, 'get', 'http://127.0.0.1:8000/api/pnl-fixture/network')
  expect(secondNetwork).toEqual({ external_network_attempts: 0, source, data_mode: 'constructed' })
  expect(errors).toEqual([])
  expect(external).toEqual([])
  console.log('Constructed simulated P&L evidence:', JSON.stringify({
    old_account_id: oldAccount.account_id, new_account_id: newAccount.account_id,
    reset_request_id: resetPayload.request_id, observations_sha256: afterReset.observations_sha256,
    source_sha256: afterReset.source_sha256, snapshots: afterReset.independent_history[0].events,
    states: afterReset.accounts.map(account => ({ account_id: account.account_id, state: account.state,
      version: account.state_version, supersedes_account_id: account.supersedes_account_id })),
    observation_count: afterReset.observation_count, orders: afterReset.orders.length, fills: afterReset.fills.length,
    snapshots_count: afterReset.snapshots.length, restart_equal: true, browser_requests: counts,
    external_requests: external.length, application_errors: errors.length,
    python_external_attempts: [firstNetwork.external_network_attempts, secondNetwork.external_network_attempts],
  }))
})
