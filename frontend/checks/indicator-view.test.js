import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import test from 'node:test'
import {
  candleInput, canonicalJson, contentHash, createIndicatorRequests, defaultWindows,
  indicatorChartData, indicatorColors, indicatorValue, plainDecimal, validateWindows,
} from '../src/indicatorView.js'

const timestamp = '2026-11-09T14:30:00Z'
const metadata = { timestamp, is_complete: true, coverage: 'full', observed_minutes: 1, expected_minutes: 1 }
const candles = [{ timestamp, open: 13, high: 13, low: 13, close: 13, volume: null, metadata }]
const view = (changes = {}) => ({
  mode: 'market', symbol: 'AAPL', interval: '1m', source: 'constructed_test', data_mode: 'recorded',
  as_of: '2026-11-09T14:31:00Z', short_window: 2, long_window: 3, candles, ...changes,
})
const hash = async value => createHash('sha256').update(canonicalJson(value)).digest('hex')

async function response(context, generation) {
  const replay = context.mode === 'replay' ? {
    start: context.start, end: context.end, position: context.position,
    observation_id: context.observation_id ?? null,
  } : null
  const publicContext = Object.fromEntries(
    ['symbol', 'interval', 'source', 'data_mode', 'as_of'].map(key => [key, context[key]]),
  )
  const candle_fingerprint = await hash(candleInput(context.candles))
  const input_fingerprint = await hash({
    candle_fingerprint, short_window: context.short_window, long_window: context.long_window,
  })
  return {
    ...publicContext, generation, replay, short_window: context.short_window, long_window: context.long_window,
    candle_fingerprint, input_fingerprint,
    context_fingerprint: await hash({ ...publicContext, generation, replay }), completed_count: 1,
    rows: context.candles.map(row => ({
      ...row.metadata, short_sma: null, long_sma: null, side: 'unset', crossover: 'none',
      short_window: context.short_window, long_window: context.long_window,
      input_fingerprint: 'a'.repeat(64),
    })),
  }
}

function harness(fetcher, hashFunction = hash) {
  const received = []
  const statuses = []
  const client = createIndicatorRequests({
    fetcher, hash: hashFunction, receive: value => received.push(value), status: text => statuses.push(text),
  })
  return { ...client, received, statuses }
}

test('defaults and valid submitted windows preserve 5/20 and accept 2/3', () => {
  assert.deepEqual(defaultWindows, { short: 5, long: 20 })
  assert.deepEqual(validateWindows('2', '3'), { errors: { short: '', long: '' }, valid: true, short: 2, long: 3 })
})

test('invalid windows produce field-specific whole-number and ordering messages', () => {
  for (const value of ['', 0, -1, 1.5, 501, true, 'NaN', '2e1', ' 2 ']) {
    const short = validateWindows(value, '20')
    assert.equal(short.valid, false)
    assert.match(short.errors.short, /whole number from 1 to 500/)
    const long = validateWindows('1', value)
    assert.match(long.errors.long, /whole number from 1 to 500/)
  }
  assert.match(validateWindows('3', '3').errors.long, /greater than short/)
  assert.match(validateWindows('4', '3').errors.long, /greater than short/)
})

test('decimal and timestamp normalization match the backend canonical input contract', async () => {
  for (const [value, expected] of [[0, '0'], [-0, '0'], [1.0, '1'], [1e-7, '0.0000001'], [1e21, '1000000000000000000000'], [-1.25e-5, '-0.0000125']]) {
    assert.equal(plainDecimal(value), expected)
  }
  assert.throws(() => plainDecimal(Infinity))
  const equivalent = candles.map(row => ({
    ...row, timestamp: '2026-11-09T14:30:00+00:00',
    metadata: { ...row.metadata, timestamp: '2026-11-09T14:30:00.000Z' },
  }))
  assert.deepEqual(candleInput(equivalent), candleInput(candles))
  assert.equal(await contentHash(candleInput(candles)), await hash(candleInput(candles)))
})

test('server rows project two named lines and exactly two confirmed crossover markers', () => {
  const short = [null, 11.5, 8.5, 10, 16, 13, 4]
  const long = [null, null, 10, 10, 13, 13, 9]
  const rows = short.map((value, index) => ({
    timestamp: new Date(Date.parse(timestamp) + index * 60_000).toISOString(),
    is_complete: true, short_sma: value, long_sma: long[index],
    crossover: index === 4 ? 'upward' : index === 6 ? 'downward' : 'none',
  }))
  const chart = indicatorChartData({ rows })
  assert.deepEqual(chart.short.map(point => point.value), [11.5, 8.5, 10, 16, 13, 4])
  assert.deepEqual(chart.long.map(point => point.value), [10, 10, 13, 13, 9])
  assert.deepEqual(chart.markers.map(marker => marker.text), ['Upward', 'Downward'])
  assert.deepEqual(chart.markers.map(marker => marker.time), [Date.parse(rows[4].timestamp) / 1000, Date.parse(rows[6].timestamp) / 1000])
  assert.notEqual(indicatorColors.short, indicatorColors.long)
  assert.equal(indicatorValue(null), 'Unavailable')
  assert.equal(indicatorValue(0), '0')
  rows.push({ timestamp: '2026-11-09T14:37:00Z', is_complete: false, short_sma: 999, long_sma: 999, crossover: 'upward' })
  assert.deepEqual(indicatorChartData({ rows }), chart)
})

test('matching backend results are accepted with prefix-specific row fingerprints', async () => {
  const context = view()
  const client = harness(async url => ({ ok: true, json: () => response(context, Number(new URL(url, 'http://test').searchParams.get('generation'))) }))
  await client.load(context)
  assert.ok(client.received.at(-1))
  assert.notEqual(client.received.at(-1).rows[0].input_fingerprint, client.received.at(-1).input_fingerprint)
  assert.equal(client.statuses.at(-1), '')
})

test('every mismatched selection, evaluation, window, generation, and fingerprint is rejected', async () => {
  const context = view()
  const mutations = {
    symbol: 'MSFT', interval: '5m', source: 'other', data_mode: 'replay', as_of: '2026-11-09T14:32:00Z',
    short_window: 1, long_window: 4, generation: 999,
    candle_fingerprint: '0'.repeat(64), input_fingerprint: '0'.repeat(64), context_fingerprint: '0'.repeat(64),
    replay: { position: 1 },
  }
  for (const [field, value] of Object.entries(mutations)) {
    const client = harness(async url => ({ ok: true, json: async () => ({
      ...await response(context, Number(new URL(url, 'http://test').searchParams.get('generation'))), [field]: value,
    }) }))
    await client.load(context)
    assert.equal(client.received.at(-1), null, field)
    assert.match(client.statuses.at(-1), /current chart context/, field)
  }
})

test('retirement during hashing cannot start a stale HTTP request', async () => {
  const pending = Promise.withResolvers()
  let calls = 0
  const client = harness(async () => { calls += 1 }, () => pending.promise)
  const load = client.load(view())
  client.retire()
  pending.resolve('a'.repeat(64))
  await load
  assert.equal(calls, 0)
  assert.equal(client.received.at(-1), null)
})

test('retirement during context hashing cannot start a stale HTTP request', async () => {
  const pending = Promise.withResolvers()
  const ready = Promise.withResolvers()
  let hashCalls = 0
  let fetchCalls = 0
  const client = harness(async () => { fetchCalls += 1 }, async value => {
    hashCalls += 1
    if (hashCalls === 1) return hash(value)
    ready.resolve()
    return pending.promise
  })
  const load = client.load(view())
  await ready.promise
  client.retire()
  pending.resolve('a'.repeat(64))
  await load
  assert.equal(fetchCalls, 0)
})

test('retirement after fetch aborts and rejects a late old response', async () => {
  const ready = Promise.withResolvers()
  const pending = Promise.withResolvers()
  let signal
  let url
  const context = view()
  const client = harness((request, options) => {
    url = request
    signal = options.signal
    ready.resolve()
    return pending.promise
  })
  const load = client.load(context)
  await ready.promise
  client.retire()
  assert.equal(signal.aborted, true)
  pending.resolve({ ok: true, json: () => response(context, Number(new URL(url, 'http://test').searchParams.get('generation'))) })
  await load
  assert.equal(client.received.at(-1), null)
})

test('a newer timeframe or mode result stays current when an earlier request finishes', async () => {
  const pending = Promise.withResolvers()
  const ready = Promise.withResolvers()
  const first = view()
  const next = view({ interval: '5m' })
  const client = harness(async url => {
    const query = new URL(url, 'http://test').searchParams
    if (query.get('interval') === '1m') {
      ready.resolve()
      return pending.promise
    }
    return { ok: true, json: () => response(next, Number(query.get('generation'))) }
  })
  const old = client.load(first)
  await ready.promise
  await client.load(next)
  const current = client.received.at(-1)
  assert.equal(current.interval, '5m')
  pending.resolve({ ok: true, json: () => response(first, 1) })
  await old
  assert.equal(client.received.at(-1), current)
})

test('replay queries include only the active revealed position and reject a future prefix', async () => {
  const context = view({ mode: 'replay', data_mode: 'replay', start: timestamp, end: '2026-11-09T14:40:00Z', position: 2, observation_id: 7 })
  let requested
  const client = harness(async url => {
    requested = new URL(url, 'http://test').searchParams
    const result = await response(context, Number(requested.get('generation')))
    result.replay.position = 3
    return { ok: true, json: () => result }
  })
  await client.load(context)
  assert.equal(requested.get('position'), '2')
  assert.equal(requested.get('observation_id'), '7')
  assert.equal(requested.get('as_of'), context.as_of)
  assert.equal(client.received.at(-1), null)
})

test('replay evaluation times differing by one microsecond cannot share a result', async () => {
  const context = view({
    mode: 'replay', data_mode: 'replay', start: timestamp, end: '2026-11-09T14:40:00Z',
    position: 2, observation_id: 7, as_of: '2026-11-09T14:31:00.474437Z',
  })
  const client = harness(async url => ({ ok: true, json: async () => ({
    ...await response(context, Number(new URL(url, 'http://test').searchParams.get('generation'))),
    as_of: '2026-11-09T14:31:00.474438Z',
  }) }))
  await client.load(context)
  assert.equal(client.received.at(-1), null)
  assert.match(client.statuses.at(-1), /current chart context/)
})

test('replay reset requests position zero and omits a future observation identity', async () => {
  const context = view({
    mode: 'replay', data_mode: 'replay', start: timestamp, end: '2026-11-09T14:40:00Z',
    position: 0, observation_id: null, as_of: timestamp, candles: [],
  })
  let requested
  const client = harness(async url => {
    requested = new URL(url, 'http://test').searchParams
    return { ok: true, json: () => response(context, Number(requested.get('generation'))) }
  })
  await client.load(context)
  assert.equal(requested.get('position'), '0')
  assert.equal(requested.has('observation_id'), false)
  assert.deepEqual(client.received.at(-1).rows, [])
})

test('safe failure keeps values unavailable without exposing exception text', async () => {
  const client = harness(async () => { throw new Error('private provider detail') })
  await client.load(view())
  assert.equal(client.received.at(-1), null)
  assert.equal(client.statuses.at(-1), 'Confirmed SMA values are unavailable. Apply windows to try again.')
})
