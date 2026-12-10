import { execFileSync } from 'node:child_process'
import { mkdtemp, rm, rmdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { assertBackendPortClosed, backendDir, backendService, python } from './backend-service.js'

const times = ['2026-11-09T14:30:00Z', '2026-11-09T14:31:00Z', '2026-11-09T14:32:00Z']

function evidence(action, database) {
  return JSON.parse(execFileSync(python, ['-B', '-m', 'tests.range_fixture', action, database], {
    cwd: backendDir, encoding: 'utf8', windowsHide: true, timeout: 8000,
  }))
}

const rangeTest = test.extend({
  rangeBackend: [async ({}, use) => {
    const directory = await mkdtemp(join(backendDir, 'range-smoke-'))
    const database = join(directory, 'constructed.sqlite')
    const service = backendService('tests.range_fixture:create_range_test_app', ['--factory'], {
      RANGE_TEST_DB: database,
    })
    try {
      const initial = evidence('create', database)
      await service.startBackend()
      await use({ database, initial, inspect: () => evidence('inspect', database) })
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

async function openSavedIndicators(page) {
  await expect(page.locator('dl[aria-label="Market feed"] div').filter({ hasText: 'WebSocket' }).locator('dd')).toHaveText('Connected')
  await page.getByRole('button', { name: 'Configure saved indicators', exact: true }).click()
  await expect(page.getByRole('combobox', { name: 'Indicator type', exact: true })).toBeVisible()
}

async function saveRange(page, name, window) {
  await page.getByRole('combobox', { name: 'Indicator type', exact: true }).selectOption('rolling_range')
  await page.getByLabel('Indicator name', { exact: true }).fill(name)
  await page.getByLabel('Indicator window', { exact: true }).fill(window)
  await page.getByRole('button', { name: 'Save indicator', exact: true }).click()
}

async function expectRange(page, name, expected) {
  const table = page.getByRole('table', { name: `${name} indicator values`, exact: true })
  await expect(table.locator('tbody tr')).toHaveCount(3)
  for (let index = 0; index < expected.length; index++) {
    const cells = table.locator('tbody tr').nth(index).locator('th, td')
    await expect(cells.nth(0)).toHaveText(times[index])
    await expect(cells.nth(1)).toHaveText('Complete')
    await expect(cells.nth(2)).toContainText('Full')
    await expect(cells.nth(3)).toHaveText(expected[index])
  }
  return table
}

rangeTest('saved Range 2 and Range 3 survive refresh and reject a zero window without replacing valid output', async ({ page, rangeBackend }, testInfo) => {
  const { errors, external } = collectErrors(page)
  const writes = []
  page.on('request', request => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/indicators/configurations') {
      writes.push(request.postDataJSON())
    }
  })
  expect(rangeBackend.initial).toMatchObject({
    schema_version: 2, integrity: 'ok', foreign_key_errors: 0, observation_count: 9, configurations: [],
    independent_reference: { high_low: [[12, 9], [15, 10], [13, 11]], range_2: 5, range_3: 6 },
  })
  await page.goto('/')
  await openSavedIndicators(page)
  await saveRange(page, 'Range 2', '2')
  await expectRange(page, 'Range 2', ['Unavailable', '6', '5'])
  await saveRange(page, 'Range 3', '3')
  await expectRange(page, 'Range 3', ['Unavailable', 'Unavailable', '6'])
  const beforeRefresh = rangeBackend.inspect()
  expect(beforeRefresh.configurations).toHaveLength(2)
  expect(beforeRefresh.configurations.map(row => [row.name, row.configuration_version, row.enabled])).toEqual([
    ['Range 2', 1, 1], ['Range 3', 1, 1],
  ])
  expect(beforeRefresh.observations_sha256).toBe(rangeBackend.initial.observations_sha256)

  await page.reload()
  await openSavedIndicators(page)
  const rangeTwo = await expectRange(page, 'Range 2', ['Unavailable', '6', '5'])
  const rangeThree = await expectRange(page, 'Range 3', ['Unavailable', 'Unavailable', '6'])
  const twoRows = await rangeTwo.locator('tbody tr').allTextContents()
  const threeRows = await rangeThree.locator('tbody tr').allTextContents()
  await page.mouse.move(0, 0)
  await page.screenshot({ path: testInfo.outputPath('configured-ranges.png'), fullPage: true })

  await saveRange(page, 'Invalid range', '0')
  await expect(page.locator('#indicator-window-error')).toContainText(/whole number.*1.*500/i)
  await expectRange(page, 'Range 2', ['Unavailable', '6', '5'])
  await expectRange(page, 'Range 3', ['Unavailable', 'Unavailable', '6'])
  expect(await rangeTwo.locator('tbody tr').allTextContents()).toEqual(twoRows)
  expect(await rangeThree.locator('tbody tr').allTextContents()).toEqual(threeRows)
  expect(writes).toHaveLength(2)
  expect(rangeBackend.inspect()).toEqual(beforeRefresh)
  expect(errors).toEqual([])
  expect(external).toEqual([])
})

rangeTest('a delayed saved-indicator version cannot overwrite the edited configuration', async ({ page, request, rangeBackend }) => {
  const { errors, external } = collectErrors(page)
  const held = []
  let holdNext = false
  await page.addInitScript(() => {
    const nativeFetch = window.fetch.bind(window)
    window.fetch = (input, options) => new URL(input, location.href).pathname === '/api/indicators/values'
      ? nativeFetch(input, { ...options, signal: undefined })
      : nativeFetch(input, options)
  })
  await page.route(url => url.pathname === '/api/indicators/values', async route => {
    if (!new URL(route.request().url()).searchParams.has('configuration_id')) {
      await route.continue()
      return
    }
    // Copy upstream data before holding it so browser request retirement cannot dispose the owner.
    const response = await request.get(route.request().url(), { timeout: 5000 })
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
    } else await route.fulfill({ status, json: body })
  })

  try {
    await page.goto('/')
    await openSavedIndicators(page)
    await saveRange(page, 'Range 2', '2')
    await expectRange(page, 'Range 2', ['Unavailable', '6', '5'])
    holdNext = true
    await page.reload()
    await openSavedIndicators(page)
    await expect.poll(() => held.length).toBe(1)
    await page.getByRole('button', { name: 'Edit Range 2', exact: true }).click()
    await page.getByLabel('Indicator window', { exact: true }).fill('3')
    await page.getByRole('button', { name: 'Save indicator changes', exact: true }).click()
    await expectRange(page, 'Range 2', ['Unavailable', 'Unavailable', '6'])
    const article = page.getByRole('article', { name: 'Range 2', exact: true })
    await expect(article.locator('dl div').filter({ hasText: 'Version' }).locator('dd')).toHaveText('2')
    held[0].ready.resolve()
    await held[0].finished.promise
    await expectRange(page, 'Range 2', ['Unavailable', 'Unavailable', '6'])
    await expect(article.locator('dl div').filter({ hasText: 'Version' }).locator('dd')).toHaveText('2')
    const after = rangeBackend.inspect()
    expect(after.configurations).toHaveLength(2)
    expect(after.configurations.map(row => [row.configuration_version, row.is_current])).toEqual([[1, 0], [2, 1]])
    expect(after.configurations[0].configuration_key).toBe(after.configurations[1].configuration_key)
    expect(after.observations_sha256).toBe(rangeBackend.initial.observations_sha256)
    expect(errors).toEqual([])
    expect(external).toEqual([])
  } finally {
    for (const item of held) item.ready.resolve()
    await page.unrouteAll({ behavior: 'wait' })
  }
})
