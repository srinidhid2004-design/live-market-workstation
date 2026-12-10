import { execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtemp, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'


function seed(database) {
  execFileSync(python, ['-B', '-m', 'tests.ai_fixture', database], {
    cwd: backendDir, encoding: 'utf8', windowsHide: true, timeout: 20_000,
  })
}

const aiTest = test.extend({
  aiBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'backtest-smoke-ai-browser-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.ai_fixture:create_ai_test_app', ['--factory'], {
      AI_TEST_DB: database,
    }, { startupTimeout: 15_000 })
    try {
      seed(database)
      await service.startBackend()
      await use({ database })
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
  }, { timeout: 35_000 }],
})

function collect(page, errors, external) {
  page.on('pageerror', value => errors.push(value.message))
  page.on('console', value => { if (value.type() === 'error') errors.push(value.text()) })
  page.on('request', request => {
    const url = new URL(request.url())
    if (['http:', 'https:'].includes(url.protocol) && !['127.0.0.1', 'localhost'].includes(url.hostname)) {
      external.push(url.hostname)
    }
  })
  page.on('websocket', socket => {
    const url = new URL(socket.url())
    if (!['127.0.0.1', 'localhost'].includes(url.hostname)) external.push(url.hostname)
  })
}

async function api(request, method, path, data, expected = 200) {
  const response = await request[method](`http://127.0.0.1:8000${path}`, { data, timeout: 8000 })
  try {
    expect(response.status()).toBe(expected)
    return await response.json()
  } finally { await response.dispose() }
}

aiTest('mocked decision, checked skip, grounded chat, actual chart vision, and audio failure stay simulated', async ({ aiBackend: _fixture, page, request }) => {
  const errors = [], external = []
  collect(page, errors, external)
  await page.addInitScript(() => {
    window.__lmwsTrackStops = 0
    window.__lmwsDelayMicrophone = false
    window.__lmwsResolveMicrophone = null
    Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
      getUserMedia: async () => {
        if (window.__lmwsDelayMicrophone) await new Promise(resolve => { window.__lmwsResolveMicrophone = resolve })
        return { getTracks: () => [{ stop: () => { window.__lmwsTrackStops += 1 } }] }
      },
    } })
  })
  const account = await api(request, 'post', '/api/paper/accounts', {
    request_id: `ai-browser-${randomUUID()}`, name: 'AI browser account', initial_cash: '1000',
    source: 'constructed_ai_execution', data_mode: 'constructed', symbol: 'AAPL',
  }, 201)
  await api(request, 'post', '/api/ai-fixture/advance')
  const initial = await api(request, 'get', `/api/paper/accounts/${account.account_id}`)

  await page.goto('/')
  const assistant = page.getByRole('region', { name: 'AI Trading Assistant' })
  await expect(assistant.getByRole('heading', { name: 'AI Trading Assistant', exact: true })).toBeVisible()
  await expect(assistant.getByText('Simulated only — no broker or real money.', { exact: true })).toBeVisible()
  await expect(page.locator('.chart canvas').first()).toBeVisible()
  await expect(page.getByRole('table', { name: 'Confirmed SMA evidence', exact: true })).toBeVisible()

  await assistant.getByRole('button', { name: 'Run checked AI bot cycle', exact: true }).click()
  await expect(assistant.getByText('mocked', { exact: true }).first()).toBeVisible()
  const bot = assistant.locator('dl[aria-label="Checked AI bot result"]')
  await expect(bot.getByText('hold', { exact: true })).toBeVisible()
  await expect(bot.getByText('Action', { exact: true }).locator('..').locator('dd')).toHaveText('skipped')
  await expect(bot.getByText('model_hold', { exact: true })).toBeVisible()
  await expect(bot.getByText('1000.00', { exact: true })).toBeVisible()

  await assistant.getByLabel('Question about saved workstation evidence').fill('What do the saved SMA and account show?')
  await assistant.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(assistant.getByText(/Mocked grounded reply for AAPL/)).toBeVisible()

  await assistant.getByRole('button', { name: 'Interpret chart', exact: true }).click()
  const preview = assistant.getByAltText('Captured AAPL candlestick chart with SMA 5 and SMA 20 overlays')
  await expect(preview).toBeVisible()
  expect(await preview.getAttribute('src')).toMatch(/^data:image\/png;base64,/)
  await expect(assistant.getByText(/Mocked vision interpretation/)).toBeVisible()

  await page.evaluate(() => { window.__lmwsDelayMicrophone = true })
  await assistant.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(assistant.getByText('connecting', { exact: true }).first()).toBeVisible()
  await assistant.getByRole('button', { name: 'Disconnect', exact: true }).click()
  await page.evaluate(() => { window.__lmwsDelayMicrophone = false; window.__lmwsResolveMicrophone() })
  await expect(assistant.getByText('disconnected', { exact: true })).toBeVisible()
  await expect.poll(() => page.evaluate(() => window.__lmwsTrackStops)).toBe(1)

  await assistant.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(assistant.getByText('connected', { exact: true }).first()).toBeVisible()
  await expect(assistant.getByText(/This mocked audio session explains saved simulated evidence/)).toBeVisible()
  await assistant.getByRole('button', { name: 'Disconnect', exact: true }).click()
  await expect(assistant.getByText('disconnected', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => window.__lmwsTrackStops)).toBe(2)

  await api(request, 'post', '/api/ai-fixture/failure/audio')
  await assistant.getByRole('button', { name: 'Connect', exact: true }).click()
  await expect(assistant.getByRole('alert')).toContainText('provider is unavailable')
  await expect(assistant.getByText('failed', { exact: true }).first()).toBeVisible()
  expect(await page.evaluate(() => window.__lmwsTrackStops)).toBe(3)

  const final = await api(request, 'get', `/api/paper/accounts/${account.account_id}`)
  const orders = await api(request, 'get', `/api/paper/accounts/${account.account_id}/orders`)
  const fills = await api(request, 'get', `/api/paper/accounts/${account.account_id}/fills`)
  expect(final).toMatchObject({ cash_dec: initial.cash_dec, quantity: initial.quantity,
    position_version: initial.position_version, pending_order_count: 0 })
  expect(orders.items).toEqual([])
  expect(fills.items).toEqual([])
  const evidence = await api(request, 'get', '/api/ai-fixture/evidence')
  expect(evidence).toMatchObject({ external_network_attempts: 0, provider_state: 'mocked' })
  expect(evidence.provider_calls).toEqual(['decision', 'chat', 'vision', 'audio', 'audio'])
  expect(errors).toEqual([])
  expect(external).toEqual([])
})

aiTest('one audio click creates one route and provider call while lifecycle guards prevent extras', async ({
  aiBackend: _fixture, context, page, request,
}) => {
  const errors = [], external = [], audioRequests = []
  let trackStops = 0
  collect(page, errors, external)
  context.on('request', requestValue => {
    const url = new URL(requestValue.url())
    if (url.hostname === '127.0.0.1' && url.pathname === '/api/ai/audio/session') {
      audioRequests.push(requestValue.method())
    }
  })
  await context.exposeFunction('__lmwsRecordTrackStop', () => { trackStops += 1 })
  await context.addInitScript(() => {
    window.__lmwsDelayMicrophone = false
    window.__lmwsResolveMicrophone = null
    window.__lmwsGetUserMediaCalls = 0
    Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
      getUserMedia: async () => {
        window.__lmwsGetUserMediaCalls += 1
        if (window.__lmwsDelayMicrophone) {
          await new Promise(resolve => { window.__lmwsResolveMicrophone = resolve })
        }
        return { getTracks: () => [{ stop: () => { window.__lmwsRecordTrackStop() } }] }
      },
    } })
  })
  await api(request, 'post', '/api/paper/accounts', {
    request_id: `ai-audio-count-${randomUUID()}`, name: 'AI audio count account', initial_cash: '1000',
    source: 'constructed_ai_execution', data_mode: 'constructed', symbol: 'AAPL',
  }, 201)
  await api(request, 'post', '/api/ai-fixture/advance')
  await page.goto('/')
  const assistant = page.getByRole('region', { name: 'AI Trading Assistant' })
  const connect = assistant.getByRole('button', { name: 'Connect', exact: true })
  const disconnect = assistant.getByRole('button', { name: 'Disconnect', exact: true })

  await page.evaluate(() => { window.__lmwsDelayMicrophone = true })
  await connect.click()
  await expect(assistant.getByText('connecting', { exact: true }).first()).toBeVisible()
  await expect(connect).toBeDisabled()
  await expect.poll(() => page.evaluate(() => window.__lmwsGetUserMediaCalls)).toBe(1)
  await connect.dispatchEvent('click')
  expect(await page.evaluate(() => window.__lmwsGetUserMediaCalls)).toBe(1)
  expect(audioRequests).toEqual([])
  expect(await api(request, 'get', '/api/ai-fixture/evidence')).toMatchObject({
    audio_route_invocations: 0, provider_calls: [],
  })

  await disconnect.click()
  await page.evaluate(() => {
    window.__lmwsDelayMicrophone = false
    window.__lmwsResolveMicrophone()
  })
  await expect(assistant.getByText('disconnected', { exact: true })).toBeVisible()
  await expect.poll(() => trackStops).toBe(1)
  expect(audioRequests).toEqual([])
  expect(await api(request, 'get', '/api/ai-fixture/evidence')).toMatchObject({
    audio_route_invocations: 0, provider_calls: [],
  })

  await connect.click()
  await expect(assistant.getByText('connected', { exact: true }).first()).toBeVisible()
  expect(audioRequests).toEqual(['POST'])
  expect(await api(request, 'get', '/api/ai-fixture/evidence')).toMatchObject({
    audio_route_invocations: 1, provider_calls: ['audio'],
  })
  await disconnect.click()
  await expect(assistant.getByText('disconnected', { exact: true })).toBeVisible()
  await expect.poll(() => trackStops).toBe(2)
  expect(audioRequests).toEqual(['POST'])
  expect(await api(request, 'get', '/api/ai-fixture/evidence')).toMatchObject({
    audio_route_invocations: 1, provider_calls: ['audio'],
  })

  await connect.click()
  await expect(assistant.getByText('connected', { exact: true }).first()).toBeVisible()
  expect(audioRequests).toEqual(['POST', 'POST'])
  expect(await api(request, 'get', '/api/ai-fixture/evidence')).toMatchObject({
    audio_route_invocations: 2, provider_calls: ['audio', 'audio'],
  })
  await page.getByRole('button', { name: 'Open replay', exact: true }).click()
  await expect.poll(() => trackStops).toBe(3)
  await expect.poll(() => audioRequests).toEqual(['POST', 'POST'])
  expect(await api(request, 'get', '/api/ai-fixture/evidence')).toMatchObject({
    audio_route_invocations: 2, provider_calls: ['audio', 'audio'],
  })
  expect(errors).toEqual([])
  expect(external).toEqual([])
})
