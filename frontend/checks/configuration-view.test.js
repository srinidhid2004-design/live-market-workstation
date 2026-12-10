import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import test from 'node:test'
import { candleInput, canonicalJson } from '../src/indicatorView.js'
import {
  chartConfigurationKey, configurationColor, configurationScope, configuredSeriesPoints,
  createConfigurationRequests, createConfiguredValueRequests, validateConfiguration,
} from '../src/configurationView.js'

const timestamp = '2026-11-09T14:30:00Z'
const context = {
  mode: 'market', source: 'constructed_test', data_mode: 'recorded', symbol: 'AAPL', interval: '1m',
  as_of: '2026-11-09T14:33:00Z',
  candles: [{
    timestamp, open: 10, high: 12, low: 9, close: 11, volume: null,
    metadata: { timestamp, is_complete: true, coverage: 'full', observed_minutes: 1, expected_minutes: 1 },
  }],
}
const scope = configurationScope(context, 'primary-test')
const configuration = {
  ...scope, configuration_id: '1', configuration_key: 'range-2', configuration_version: 1,
  indicator_type: 'rolling_range', name: 'Range 2', settings: { window: 2 }, settings_version: 1,
  enabled: true, request_id: 'accepted-request',
}
const hash = async value => createHash('sha256').update(canonicalJson(value)).digest('hex')
const types = [{ type: 'sma' }, { type: 'rolling_range' }]

function management(fetcher) {
  const received = []
  const statuses = []
  const pending = []
  return {
    ...createConfigurationRequests({ fetcher, receive: value => received.push(value), status: value => statuses.push(value), pending: value => pending.push(value) }),
    received, statuses, pending,
  }
}

function listResponse(url, rows = [configuration]) {
  const generation = Number(new URL(url, 'http://test').searchParams.get('generation'))
  return { ok: true, json: async () => ({ ...scope, generation, configurations: rows }) }
}

async function scalarResponse(url, view = context, config = configuration, displayed = 5) {
  const query = new URL(url, 'http://test').searchParams
  const replay = view.mode === 'replay' ? {
    start: view.start, end: view.end, position: view.position, observation_id: view.observation_id ?? null,
  } : null
  const publicContext = {
    symbol: view.symbol, interval: view.interval, source: view.source, data_mode: view.data_mode,
    as_of: view.as_of, generation: Number(query.get('generation')), replay,
    chart_key: config.chart_key, configuration_id: config.configuration_id,
    configuration_key: config.configuration_key, configuration_version: config.configuration_version,
  }
  const candle_fingerprint = await hash(candleInput(view.candles))
  return {
    ...publicContext, type: config.indicator_type, settings: config.settings, type_version: 1,
    calculation_version: 1, settings_version: 1, units: 'price', required_count: config.settings.window,
    completed_count: view.candles.filter(row => row.metadata.is_complete).length, candle_fingerprint,
    input_fingerprint: await hash({ candle_fingerprint, type: config.indicator_type, type_version: 1, calculation_version: 1, settings_version: 1, settings: config.settings }),
    context_fingerprint: await hash(publicContext),
    rows: view.candles.map(row => ({ ...row.metadata, value: displayed, input_fingerprint: 'a'.repeat(64) })),
  }
}

function valueClient(fetcher, hashFunction = hash) {
  const received = []
  const statuses = []
  return {
    ...createConfiguredValueRequests({ fetcher, hash: hashFunction, receive: result => received.push(result), status: message => statuses.push(message) }),
    received, statuses,
  }
}

test('saved indicator validation accepts separate named windows and gives field-specific safe errors', () => {
  assert.deepEqual(validateConfiguration({ type: 'rolling_range', name: ' Range 2 ', window: '2' }, types), {
    valid: true, errors: { type: '', name: '', window: '' }, name: 'Range 2', settings: { window: 2 },
  })
  for (const window of [0, -1, true, 1.5, 501, '', 'NaN', '1e2']) {
    assert.match(validateConfiguration({ type: 'rolling_range', name: 'Range', window }, types).errors.window, /whole number from 1 to 500/)
  }
  for (const name of ['', ' '.repeat(2), 'a'.repeat(65), 'bad\nname', 'bad\u200bname']) {
    assert.match(validateConfiguration({ type: 'sma', name, window: 2 }, types).errors.name, /printable name/)
  }
  assert.match(validateConfiguration({ type: 'unknown', name: 'Range', window: 2 }, types).errors.type, /available indicator/)
})

test('chart keys restore the same scope across refresh and replay prefixes but isolate mode and timeframe', async () => {
  const key = await chartConfigurationKey(context, hash)
  assert.match(key, /^primary-[a-f0-9]{32}$/)
  assert.equal(await chartConfigurationKey({ ...context, position: 20, as_of: 'later' }, hash), key)
  assert.notEqual(await chartConfigurationKey({ ...context, data_mode: 'replay' }, hash), key)
  assert.notEqual(await chartConfigurationKey({ ...context, interval: '5m' }, hash), key)
  assert.equal(configurationColor('range-2'), configurationColor('range-2'))
  assert.notEqual(configurationColor('range-2', ['range-2', 'range-3']), configurationColor('range-3', ['range-2', 'range-3']))
})

test('saved current configurations load with exact scope and local generation', async () => {
  const client = management(async url => listResponse(url))
  await client.load(scope)
  assert.deepEqual(client.received.at(-1), [configuration])
  assert.equal(client.statuses.at(-1), '')
})

test('mismatched chart scope or generation cannot replace the configuration list', async () => {
  for (const change of [{ chart_key: 'retired' }, { data_mode: 'replay' }, { generation: 999 }]) {
    const client = management(async url => {
      const original = await listResponse(url).json()
      return { ok: true, json: async () => ({ ...original, ...change }) }
    })
    await client.load(scope)
    assert.deepEqual(client.received.at(-1), [])
    assert.match(client.statuses.at(-1), /unavailable/)
  }
})

test('a delayed list from an older chart cannot overwrite the new active chart', async () => {
  const ready = Promise.withResolvers()
  const delayed = Promise.withResolvers()
  const nextScope = { ...scope, chart_key: 'next-chart', interval: '5m' }
  const nextConfiguration = { ...configuration, ...nextScope }
  const client = management(async url => {
    const query = new URL(url, 'http://test').searchParams
    if (query.get('chart_key') === scope.chart_key) {
      ready.resolve()
      return delayed.promise
    }
    return { ok: true, json: async () => ({ ...nextScope, generation: Number(query.get('generation')), configurations: [nextConfiguration] }) }
  })
  const old = client.load(scope)
  await ready.promise
  await client.load(nextScope)
  const current = client.received.at(-1)
  delayed.resolve({ ok: true, json: async () => { throw new Error('Retired list must not render') } })
  await old
  assert.equal(client.received.at(-1), current)
  assert.equal(current[0].interval, '5m')
})

test('create retries keep the stable request ID and reload current persistence separately after success', async () => {
  const bodies = []
  let attempts = 0
  const client = management(async (url, options) => {
    if (!options.method) return listResponse(url)
    const body = JSON.parse(options.body)
    bodies.push(body)
    if (++attempts === 1) throw new Error('Lost response')
    return { ok: true, json: async () => ({ ...configuration, request_id: body.request_id }) }
  })
  await client.load(scope)
  const payload = { name: 'Range 2', indicator_type: 'rolling_range', settings: { window: 2 }, enabled: true }
  assert.equal(await client.save(payload), false)
  assert.equal(await client.save(payload), true)
  assert.equal(bodies[0].request_id, bodies[1].request_id)
  assert.deepEqual(client.received.at(-1), [configuration])
})

test('conflicts preserve accepted configurations and settings', async () => {
  const client = management(async (url, options) => !options.method ? listResponse(url) : { ok: false, status: 409 })
  await client.load(scope)
  const accepted = client.received.at(-1)
  assert.equal(await client.save({ name: 'Range 2', settings: { window: 3 }, enabled: true }, configuration), false)
  assert.equal(client.received.at(-1), accepted)
  assert.equal(accepted[0].settings.window, 2)
  assert.match(client.statuses.at(-1), /conflicts/)
})

test('an edit submits expected version and accepts only the next immutable version', async () => {
  let submitted
  let rows = [configuration]
  const client = management(async (url, options) => {
    if (!options.method) return listResponse(url, rows)
    submitted = JSON.parse(options.body)
    rows = [{ ...configuration, configuration_id: '2', configuration_version: 2, settings: { window: 3 }, request_id: submitted.request_id }]
    return { ok: true, json: async () => rows[0] }
  })
  await client.load(scope)
  assert.equal(await client.save({ name: 'Range 2', settings: { window: 3 }, enabled: true }, configuration), true)
  assert.equal(submitted.expected_version, 1)
  assert.equal(client.received.at(-1)[0].configuration_version, 2)
  assert.equal(client.received.at(-1)[0].settings.window, 3)
})

test('a retired edit response cannot replace current configuration evidence', async () => {
  const ready = Promise.withResolvers()
  const delayed = Promise.withResolvers()
  let signal
  const client = management(async (url, options) => {
    if (!options.method) return listResponse(url)
    signal = options.signal
    ready.resolve()
    return delayed.promise
  })
  await client.load(scope)
  const accepted = client.received.at(-1)
  const save = client.save({ name: 'Range 2', settings: { window: 3 }, enabled: true }, configuration)
  await ready.promise
  client.retireWrite()
  assert.equal(signal.aborted, true)
  delayed.resolve({ ok: true, json: async () => { throw new Error('Retired result must not be parsed') } })
  assert.equal(await save, false)
  assert.equal(client.received.at(-1), accepted)
})

test('backend scalar values accept current fingerprints and preserve unavailable and known zero', async () => {
  const client = valueClient(async url => ({ ok: true, json: () => scalarResponse(url, context, configuration, 0) }))
  await client.load(context, [configuration])
  assert.equal(client.received.at(-1)[0].rows[0].value, 0)
  assert.deepEqual(configuredSeriesPoints(client.received.at(-1)[0]), [{ time: Date.parse(timestamp) / 1000, value: 0 }])
  assert.deepEqual(configuredSeriesPoints({ rows: [
    { timestamp, is_complete: true, value: null }, { timestamp, is_complete: false, value: 999 },
  ] }), [])
})

test('configured values reject mismatched IDs, versions, settings, scope, evaluation, and fingerprints', async () => {
  for (const [field, value] of Object.entries({
    configuration_id: 'old', configuration_key: 'old', configuration_version: 2, chart_key: 'other',
    source: 'other', data_mode: 'replay', symbol: 'MSFT', interval: '5m', generation: 999,
    as_of: context.as_of.replace('00Z', '00.000001Z'), settings: { window: 3 },
    input_fingerprint: '0'.repeat(64), context_fingerprint: '0'.repeat(64), candle_fingerprint: '0'.repeat(64),
  })) {
    const client = valueClient(async url => ({ ok: true, json: async () => ({ ...await scalarResponse(url), [field]: value }) }))
    await client.load(context, [configuration])
    assert.deepEqual(client.received.at(-1), [], field)
    assert.match(client.statuses.at(-1), /unavailable/, field)
  }
})

test('new configuration version retires the older pending value response', async () => {
  const ready = Promise.withResolvers()
  const delayed = Promise.withResolvers()
  const updated = { ...configuration, configuration_id: '2', configuration_version: 2, settings: { window: 3 } }
  const client = valueClient(async url => {
    if (new URL(url, 'http://test').searchParams.get('configuration_id') === '1') {
      ready.resolve()
      return delayed.promise
    }
    return { ok: true, json: () => scalarResponse(url, context, updated, 6) }
  })
  const previous = client.load(context, [configuration])
  await ready.promise
  await client.load(context, [updated])
  const current = client.received.at(-1)
  assert.equal(current[0].rows[0].value, 6)
  delayed.resolve({ ok: true, json: async () => { throw new Error('Old version must not render') } })
  await previous
  assert.equal(client.received.at(-1), current)
})

test('source, mode, chart, timeframe, replay prefix, reset, and unmount retire older value requests', async () => {
  const selections = [
    { ...context, source: 'next-source' },
    { ...context, interval: '5m' },
    { ...context, chart_key: 'next-chart' },
    { ...context, mode: 'replay', data_mode: 'replay', start: timestamp, end: context.as_of, position: 2, observation_id: 4 },
    { ...context, mode: 'replay', data_mode: 'replay', start: timestamp, end: context.as_of, position: 0, observation_id: null, candles: [], as_of: timestamp },
  ]
  for (const nextContext of selections) {
    const ready = Promise.withResolvers()
    const delayed = Promise.withResolvers()
    let initial = true
    const nextConfiguration = {
      ...configuration, source: nextContext.source, data_mode: nextContext.data_mode,
      interval: nextContext.interval, chart_key: nextContext.chart_key ?? configuration.chart_key,
    }
    const client = valueClient(async url => {
      if (initial) {
        initial = false
        ready.resolve()
        return delayed.promise
      }
      return { ok: true, json: () => scalarResponse(url, nextContext, nextConfiguration) }
    })
    const old = client.load(context, [configuration])
    await ready.promise
    await client.load(nextContext, [nextConfiguration])
    const current = client.received.at(-1)
    assert.equal(current.length, 1)
    delayed.resolve({ ok: true, json: async () => { throw new Error('Older context must not render') } })
    await old
    assert.equal(client.received.at(-1), current)
    client.retire()
    assert.deepEqual(client.received.at(-1), [])
  }
})

test('configurations from another chart scope do not start a value request', async () => {
  let calls = 0
  const client = valueClient(async () => { calls += 1 })
  await client.load({ ...context, chart_key: 'another-chart' }, [configuration])
  assert.equal(calls, 0)
  assert.deepEqual(client.received.at(-1), [])
  assert.match(client.statuses.at(-1), /do not match/)
})

test('disabled configurations make no value request and hash retirement prevents stale fetch', async () => {
  let calls = 0
  const held = Promise.withResolvers()
  const client = valueClient(async () => { calls += 1 }, () => held.promise)
  await client.load(context, [{ ...configuration, enabled: false }])
  assert.equal(calls, 0)
  const previous = client.load(context, [configuration])
  client.retire()
  held.resolve('a'.repeat(64))
  await previous
  assert.equal(calls, 0)
})

test('replay configured values request exactly the current prefix and reject a future position', async () => {
  const replay = { ...context, mode: 'replay', data_mode: 'replay', position: 2, observation_id: 4, start: timestamp, end: context.as_of }
  const config = { ...configuration, data_mode: 'replay' }
  let query
  const client = valueClient(async url => {
    query = new URL(url, 'http://test').searchParams
    const result = await scalarResponse(url, replay, config)
    result.replay.position = 3
    return { ok: true, json: async () => result }
  })
  await client.load(replay, [config])
  assert.equal(query.get('position'), '2')
  assert.equal(query.get('observation_id'), '4')
  assert.deepEqual(client.received.at(-1), [])
})
