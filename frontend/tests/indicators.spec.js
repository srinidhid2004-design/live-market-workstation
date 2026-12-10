import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdtemp, readFile, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'

const start = '2026-11-09T14:30:00Z'
const end = '2026-11-09T14:37:00.000001Z'
const times = Array.from({ length: 8 }, (_, index) => new Date(Date.parse(start) + index * 60_000).toISOString().replace('.000Z', 'Z'))
const expected = [
  ['Unavailable', 'Unavailable', 'Unset', 'None'],
  ['11.5', 'Unavailable', 'Unset', 'None'],
  ['8.5', '10', 'Below', 'None'],
  ['10', '10', 'Below', 'None'],
  ['16', '13', 'Above', 'Upward'],
  ['13', '13', 'Above', 'None'],
  ['4', '9', 'Below', 'Downward'],
]

const indicatorTest = test.extend({
  indicatorBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'indicator-smoke-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.indicator_fixture:create_indicator_test_app', ['--factory'], {
      INDICATOR_TEST_DB: database,
    })
    try {
      execFileSync(python, ['-B', '-m', 'tests.indicator_fixture', database], {
        cwd: backendDir, windowsHide: true, timeout: 8000,
      })
      const hash = () => readFile(database).then(bytes => createHash('sha256').update(bytes).digest('hex'))
      const before = await hash()
      await service.startBackend()
      await use({ database, before, hash })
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

function collectErrors(page) {
  const errors = []
  const external = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
  page.on('request', request => {
    const url = new URL(request.url())
    if (['http:', 'https:'].includes(url.protocol) && url.hostname !== '127.0.0.1') external.push(url.hostname)
  })
  page.on('websocket', socket => {
    if (new URL(socket.url()).hostname !== '127.0.0.1') external.push(new URL(socket.url()).hostname)
  })
  return { errors, external }
}

async function applyWindows(page, short = '2', long = '3') {
  await page.getByLabel('Short SMA window', { exact: true }).fill(short)
  await page.getByLabel('Long SMA window', { exact: true }).fill(long)
  await page.getByRole('button', { name: 'Apply SMA windows', exact: true }).click()
}

async function expectRows(table, count) {
  await expect(table.locator('tbody tr')).toHaveCount(count)
  for (let index = 0; index < Math.min(count, 7); index++) {
    const cells = table.locator('tbody tr').nth(index).locator('th, td')
    await expect(cells.nth(0)).toHaveText(times[index])
    await expect(cells.nth(1)).toHaveText('Complete')
    await expect(cells.nth(2)).toContainText('Full')
    await expect(cells.nth(3)).toHaveText(expected[index][0])
    await expect(cells.nth(4)).toHaveText(expected[index][1])
    await expect(cells.nth(5)).toHaveText(expected[index][2])
    await expect(cells.nth(6)).toHaveText(expected[index][3])
  }
}

indicatorTest('confirmed SMA lines, markers and every numeric row match batch and replay prefixes', async ({ page, request, indicatorBackend }) => {
  const { errors, external } = collectErrors(page)
  const replayResults = []
  page.on('response', async response => {
    const url = new URL(response.url())
    if (url.pathname === '/api/indicators/values' && url.searchParams.get('mode') === 'replay' && response.ok()) {
      replayResults.push(await response.json())
    }
  })
  await page.addInitScript(() => {
    window.smaMarkerText = []
    const nativeText = CanvasRenderingContext2D.prototype.fillText
    CanvasRenderingContext2D.prototype.fillText = function (text, ...args) {
      if (text === 'Upward' || text === 'Downward') window.smaMarkerText.push(text)
      return nativeText.call(this, text, ...args)
    }
  })

  await page.goto('/')
  await expect(page.getByLabel('Short SMA window', { exact: true })).toHaveValue('5')
  await expect(page.getByLabel('Long SMA window', { exact: true })).toHaveValue('20')
  await applyWindows(page)
  let table = page.getByRole('table', { name: 'Confirmed SMA evidence' })
  await expectRows(table, 7)
  const legend = page.getByLabel('SMA legend', { exact: true })
  await expect(legend).toContainText('Short SMA (2)')
  await expect(legend).toContainText('Long SMA (3)')
  await expect(table.locator('tbody tr').filter({ hasText: 'Upward' })).toHaveCount(1)
  await expect(table.locator('tbody tr').filter({ hasText: 'Downward' })).toHaveCount(1)
  await expect.poll(() => page.evaluate(() => [...new Set(window.smaMarkerText)].sort())).toEqual(['Downward', 'Upward'])
  const chart = page.getByRole('img', { name: 'Candlestick price and volume chart' })
  await expect.poll(() => chart.locator('canvas').evaluateAll(canvases => {
    const colors = new Set()
    for (const canvas of canvases) {
      if (!canvas.width || !canvas.height) continue
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data
      for (let offset = 0; offset < pixels.length; offset += 4) {
        const color = (pixels[offset] << 16) | (pixels[offset + 1] << 8) | pixels[offset + 2]
        if (pixels[offset + 3] === 255 && (color === 0x7258b3 || color === 0xb45612)) colors.add(color)
      }
    }
    return [...colors].sort((left, right) => left - right)
  })).toEqual([0x7258b3, 0xb45612].sort((left, right) => left - right))

  const batch = await table.locator('tbody tr').allTextContents()
  const forming = await request.post('http://127.0.0.1:8000/api/indicator-fixture/forming')
  expect(forming.status()).toBe(202)
  await expectRows(table, 8)
  const eighth = table.locator('tbody tr').nth(7).locator('th, td')
  await expect(eighth.nth(1)).toHaveText('Forming')
  await expect(eighth.nth(3)).toHaveText('Unavailable')
  await expect(eighth.nth(4)).toHaveText('Unavailable')
  await expect(eighth.nth(5)).toHaveText('Below')
  await expect(eighth.nth(6)).toHaveText('None')
  expect((await table.locator('tbody tr').allTextContents()).slice(0, 7)).toEqual(batch)
  await expect(table.locator('tbody tr').filter({ hasText: /Upward|Downward/ })).toHaveCount(2)

  await page.getByRole('button', { name: 'Open replay', exact: true }).click()
  const replay = page.getByRole('region', { name: 'Replay', exact: true })
  await expect(replay.getByLabel('Start (UTC)', { exact: true })).not.toHaveValue('')
  await replay.getByLabel('Start (UTC)', { exact: true }).fill(start)
  await replay.getByLabel('End (UTC)', { exact: true }).fill(end)
  await applyWindows(page)
  await replay.getByRole('button', { name: 'Start replay', exact: true }).click()
  table = page.getByRole('table', { name: 'Confirmed SMA evidence' })
  for (let prefix = 1; prefix <= 7; prefix++) {
    await expect(replay.locator('dl[aria-label="Market feed"] div').filter({ hasText: 'Observation ID' }).locator('dd')).toHaveText(String(prefix))
    if (prefix < 7) {
      await replay.getByRole('button', { name: 'Pause replay', exact: true }).click()
      await expect(replay.getByRole('status', { name: 'Replay status' })).toContainText(/paused/i)
    }
    await expect.poll(() => replayResults.some(result => result.replay?.position === prefix)).toBe(true)
    await expectRows(table, prefix)
    const expectedPrefix = batch.slice(0, prefix)
    expect(await table.locator('tbody tr').allTextContents()).toEqual(expectedPrefix)
    if (prefix < 7) await replay.getByRole('button', { name: 'Resume replay', exact: true }).click()
  }
  await expect(replay.getByRole('status', { name: 'Replay status' })).toContainText(/completed/i)
  await expectRows(table, 7)
  const contextRows = replayResults.filter(result => result.replay?.position > 0)
  expect([...new Set(contextRows.map(result => result.replay.position))].sort((left, right) => left - right)).toEqual([1, 2, 3, 4, 5, 6, 7])
  const completedSeventh = contextRows.filter(result => result.replay.position === 7)
  expect(completedSeventh.length).toBeGreaterThanOrEqual(1)
  expect(await indicatorBackend.hash()).toBe(indicatorBackend.before)
  expect(errors).toEqual([])
  expect(external).toEqual([])
})

indicatorTest('SMA validation and request retirement preserve the active settings and replay context', async ({ page, request, indicatorBackend }) => {
  const { errors, external } = collectErrors(page)
  const held = []
  let holdNext = false
  let corruptWindows = ''
  const requestedWindows = []
  await page.addInitScript(() => {
    const nativeFetch = window.fetch.bind(window)
    window.fetch = (input, options) => new URL(input, location.href).pathname === '/api/indicators/values'
      ? nativeFetch(input, { ...options, signal: undefined })
      : nativeFetch(input, options)
  })
  await page.route(url => url.pathname === '/api/indicators/values', async route => {
    const requestQuery = new URL(route.request().url()).searchParams
    requestedWindows.push([requestQuery.get('short_window'), requestQuery.get('long_window')])
    // The isolated API fixture owns this read even when the page retires its request.
    const response = await request.get(route.request().url())
    const status = response.status()
    const body = await response.json()
    await response.dispose()
    if (holdNext) {
      holdNext = false
      const ready = Promise.withResolvers()
      const finished = Promise.withResolvers()
      held.push({ ready, finished, body })
      try {
        await ready.promise
        await route.fulfill({ status, json: body })
      } finally {
        finished.resolve()
      }
    } else {
      const query = new URL(route.request().url()).searchParams
      if (`${query.get('short_window')}/${query.get('long_window')}` === corruptWindows) {
        body.candle_fingerprint = '0'.repeat(64)
      }
      await route.fulfill({ status, json: body })
    }
  })

  const table = page.getByRole('table', { name: 'Confirmed SMA evidence' })
  const legend = page.getByLabel('SMA legend', { exact: true })
  const releaseHeld = async index => {
    held[index].ready.resolve()
    await held[index].finished.promise
  }
  try {
    await page.goto('/')
    await expect(page.locator('dl[aria-label="Market feed"] div').filter({ hasText: 'WebSocket' }).locator('dd')).toHaveText('Connected')
    await applyWindows(page)
    await expectRows(table, 7)
    const requestsBeforeInvalid = requestedWindows.length
    await applyWindows(page, '0', '3')
    await expect(page.locator('#short-window-error')).toBeVisible()
    await applyWindows(page, '2', '0')
    await expect(page.locator('#long-window-error')).toBeVisible()
    expect(requestedWindows.slice(requestsBeforeInvalid).some(([short, long]) => short === '0' || long === '0')).toBe(false)

    holdNext = true
    await applyWindows(page, '2', '4')
    await expect.poll(() => held.length).toBe(1)
    await applyWindows(page, '3', '4')
    await expect(legend).toContainText('Short SMA (3)')
    await expect(legend).toContainText('Long SMA (4)')
    await releaseHeld(0)
    await expect(legend).toContainText('Short SMA (3)')
    await expect(table.locator('tbody tr').nth(1).locator('th, td').nth(3)).toHaveText('Unavailable')

    holdNext = true
    await applyWindows(page, '4', '5')
    await expect.poll(() => held.length).toBe(2)
    await page.getByLabel('Timeframe', { exact: true }).selectOption('5m')
    await expect(table.locator('tbody tr')).toHaveCount(2)
    await releaseHeld(1)
    await expect(table.locator('tbody tr')).toHaveCount(2)
    await expect(page.getByLabel('Timeframe', { exact: true })).toHaveValue('5m')

    holdNext = true
    await applyWindows(page)
    await expect.poll(() => held.length).toBe(3)
    await page.getByRole('button', { name: 'Open replay', exact: true }).click()
    const replay = page.getByRole('region', { name: 'Replay', exact: true })
    await expect(replay.getByLabel('Start (UTC)', { exact: true })).not.toHaveValue('')
    await replay.getByLabel('Start (UTC)', { exact: true }).fill(start)
    await replay.getByLabel('End (UTC)', { exact: true }).fill(end)
    await releaseHeld(2)
    await expect(replay.getByLabel('Timeframe', { exact: true })).toHaveValue('1m')
    await applyWindows(page)
    holdNext = true
    await replay.getByRole('button', { name: 'Start replay', exact: true }).click()
    await expect.poll(() => held.length).toBe(4)
    await replay.getByRole('button', { name: 'Pause replay', exact: true }).click()
    await replay.getByRole('button', { name: 'Reset replay', exact: true }).click()
    await expect(replay.getByRole('status', { name: 'Replay status' })).toContainText(/ready/i)
    await releaseHeld(3)
    await expect(table.locator('tbody tr')).toHaveCount(0)

    await replay.getByRole('button', { name: 'Start replay', exact: true }).click()
    await expect(replay.locator('dl[aria-label="Market feed"] div').filter({ hasText: 'Observation ID' }).locator('dd')).toHaveText('1')
    await replay.getByRole('button', { name: 'Pause replay', exact: true }).click()
    await expect(replay.getByRole('status', { name: 'Replay status' })).toContainText(/paused/i)
    await expect(table.locator('tbody tr')).toHaveCount(1)
    corruptWindows = '2/4'
    await applyWindows(page, '2', '4')
    await expect(page.getByLabel('SMA status', { exact: true })).toContainText(/unavailable|match|changed/i)
    await expect(table.locator('tbody tr')).toHaveCount(0)
    expect(await indicatorBackend.hash()).toBe(indicatorBackend.before)
    expect(errors).toEqual([])
    expect(external).toEqual([])
  } finally {
    for (const item of held) item.ready.resolve()
    await page.unrouteAll({ behavior: 'wait' })
  }
})
