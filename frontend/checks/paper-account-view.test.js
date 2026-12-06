import assert from 'node:assert/strict'
import test from 'node:test'
import {
  defaultQuantity, defaultStartingCash, exactAmount, paperViewIdentity,
  simulatedAccountLabel, validateAccountCreation, validateQuantity, createPaperAccountRequests, paperReason,
} from '../src/paperAccountView.js'

test('simulated account defaults and exact label match the checkpoint', () => {
  assert.equal(defaultStartingCash, '1000')
  assert.equal(defaultQuantity, '1')
  assert.equal(simulatedAccountLabel, 'Simulated account \u2014 no real orders')
  assert.equal(paperReason('account_limit'), 'This source and mode have reached the simulated account limit.')
  assert.deepEqual(validateAccountCreation(' Practice ', '1000.00'), {
    valid: true, errors: { name: '', startingCash: '' }, name: 'Practice', initialCash: '1000',
  })
})

test('account creation validates exact decimal bounds without rounding financial inputs', () => {
  for (const value of ['0', '-1', '1000000000.0000000001', '1000000001', 'NaN', 'Infinity', true, '1e3']) {
    const result = validateAccountCreation('Practice', value)
    assert.equal(result.valid, false, String(value))
    assert.match(result.errors.startingCash, /positive USD amount/)
  }
  assert.equal(validateAccountCreation('Practice', '1000000000').valid, true)
  assert.equal(validateAccountCreation('Practice', '0.0000000001').initialCash, '0.0000000001')
  assert.match(validateAccountCreation('bad\nname', '1000').errors.name, /printable account name/)
})

test('quantity validation accepts bounded whole shares and exact amount display preserves null and zero', () => {
  for (const value of [0, -1, 1.5, true, 'NaN', '1e3', 1_000_001]) assert.equal(validateQuantity(value).valid, false)
  assert.equal(validateQuantity('4').quantity, 4)
  assert.equal(validateQuantity('1000000').quantity, 1_000_000)
  assert.equal(exactAmount(null), 'Unavailable')
  assert.equal(exactAmount({ numerator: '0', denominator: '1' }), '0')
  assert.equal(exactAmount({ numerator: '100', denominator: '1' }), '100')
  assert.equal(exactAmount({ numerator: '200', denominator: '3' }), '200 / 3')
})

test('view retirement identity includes source, mode, interval, replay generation and exact microseconds', () => {
  const view = {
    mode: 'replay', source: 'constructed_test', data_mode: 'replay', symbol: 'AAPL', interval: '1m',
    as_of: '2026-11-09T14:30:00.474437Z', position: 2, observation_id: 4, selection_generation: 1, candles: [],
  }
  const identity = paperViewIdentity(view)
  for (const changed of [
    { source: 'other' }, { mode: 'market' }, { data_mode: 'constructed' }, { interval: '5m' },
    { position: 3 }, { observation_id: 5 }, { selection_generation: 2 },
    { as_of: '2026-11-09T14:30:00.474438Z' },
  ]) assert.notEqual(paperViewIdentity({ ...view, ...changed }), identity)
  assert.equal(paperViewIdentity(null), '')
})

const chart = {
  mode: 'market', source: 'constructed_test', data_mode: 'recorded', symbol: 'AAPL', interval: '1m',
  as_of: '2026-11-09T14:30:00Z', candles: [],
}
const execution = {
  source: 'constructed_test', data_mode: 'constructed', symbol: 'AAPL', interval: '1m',
  evaluation_time: chart.as_of, replay_start: null, replay_end: null,
}
const basis = {
  context_id: 'context-1', symbol: 'AAPL', expected_position_version: 0, evaluation_time: chart.as_of,
  basis_context: { source: 'constructed_test', available_prefix: 'server-owned' }, basis_context_hash: 'a'.repeat(64),
}
const initialAccount = {
  account_id: '1', context_id: 'context-1', name: 'Constructed AAPL account', currency: 'USD', state: 'active',
  source: 'constructed_test', data_mode: 'constructed', symbol: 'AAPL', creation_request_id: 'created-1',
  cash_dec: '1000', cash_display: '1000.00', quantity: 0, average_cost: null,
  realized_pnl: { numerator: '0', denominator: '1' }, position_version: 0, state_version: 0, pending_order: null,
}
const ok = body => ({ ok: true, status: 200, json: async () => structuredClone(body) })
const rejection = (status, code) => ({ ok: false, status, json: async () => ({ detail: { code, message: 'Safe test message.' } }) })

function harness() {
  const server = { account: structuredClone(initialAccount), accounts: null, orders: [], fills: [], post: null, lookup: null, read: null, available: true }
  const calls = []
  const received = []
  const fetcher = async (url, options = {}) => {
    const parsed = new URL(url, 'http://test')
    const method = options.method ?? 'GET'
    const body = options.body ? JSON.parse(options.body) : null
    calls.push({ path: parsed.pathname, query: parsed.searchParams, method, body, signal: options.signal })
    if (method === 'POST') return server.post ? server.post(parsed, body) : ok({ outcome: 'unchanged', order: null, fill: null, account: server.account })
    if (parsed.pathname.includes('/orders/by-request/')) return server.lookup ? server.lookup(parsed) : rejection(404, 'not_found')
    if (parsed.pathname.endsWith('/orders')) return ok({ items: server.orders, next_cursor: null })
    if (parsed.pathname.endsWith('/fills')) return ok({ items: server.fills, next_cursor: null })
    if (parsed.pathname === '/api/paper/accounts') {
      if (!server.available) return rejection(503, 'storage_unavailable')
      const accounts = server.accounts ?? [server.account]
      const wanted = parsed.searchParams.get('creation_request_id')
      if (wanted && !accounts.some(account => account.creation_request_id === wanted)) return rejection(404, 'not_found')
      return ok({
        available: true, active_context: { ...execution, interval: parsed.searchParams.get('interval') },
        accounts: wanted ? accounts.filter(account => account.creation_request_id === wanted) : accounts,
        next_cursor: null, generation: Number(parsed.searchParams.get('generation')),
      })
    }
    if (server.read) return server.read(parsed)
    const account = server.accounts?.find(item => parsed.pathname.endsWith(`/${item.account_id}`)) ?? server.account
    return ok({
      ...account, generation: Number(parsed.searchParams.get('generation')),
      active_context: { ...execution, interval: parsed.searchParams.get('interval') },
      action_basis: { ...basis, context_id: account.context_id, expected_position_version: account.position_version },
    })
  }
  const client = createPaperAccountRequests({ fetcher, receive: value => received.push(value) })
  return { client, server, calls, received, latest: () => received.at(-1) }
}

test('unavailable explicit storage yields a safe panel state and no follow-up account or provider request', async () => {
  const test = harness()
  test.server.available = false
  await test.client.load(chart)
  assert.equal(test.latest().available, false)
  assert.match(test.latest().notice, /storage is unavailable/)
  assert.equal(test.calls.length, 1)
})

test('buy echoes immutable server evidence and refreshes current state separately from the action response', async () => {
  const test = harness()
  let submitted
  test.server.post = (_url, body) => {
    submitted = body
    test.server.account.pending_order = { account_id: '1', order_id: '1', request_id: body.request_id, action: 'buy', requested_quantity: 4 }
    test.server.account.state_version = 1
    return ok({ outcome: 'pending', order: test.server.account.pending_order, fill: null, account: { ...initialAccount, cash_dec: 'outdated' } })
  }
  await test.client.load(chart)
  await test.client.action('buy', 4)
  assert.deepEqual(submitted.basis_context, basis.basis_context)
  assert.equal(submitted.basis_context_hash, basis.basis_context_hash)
  assert.equal(submitted.expected_position_version, 0)
  assert.equal(submitted.quantity, 4)
  assert.equal('observation_id' in submitted, false)
  assert.equal(test.latest().account.cash_dec, '1000')
  assert.equal(test.latest().account.pending_order.requested_quantity, 4)
  const posts = test.calls.filter(call => call.method === 'POST').length
  assert.equal(await test.client.action('buy', 1), false)
  assert.equal(test.calls.filter(call => call.method === 'POST').length, posts)
})

test('close omits client quantity and displays the server acceptance-time quantity', async () => {
  const test = harness()
  test.server.account.quantity = 3
  test.server.account.position_version = 2
  test.server.account.state_version = 4
  let submitted
  test.server.post = (_url, body) => {
    submitted = body
    test.server.account.pending_order = { account_id: '1', order_id: '3', request_id: body.request_id, action: 'close', requested_quantity: 3 }
    return ok({ outcome: 'pending', order: test.server.account.pending_order, fill: null, account: initialAccount })
  }
  await test.client.load(chart)
  await test.client.action('close', 999)
  assert.equal('quantity' in submitted, false)
  assert.equal(submitted.expected_position_version, 2)
  assert.equal(test.latest().account.pending_order.requested_quantity, 3)
})

test('a lost response is looked up before an explicit identical-ID retry and a 404 submits nothing', async () => {
  for (const failure of ['network', '503']) {
    const test = harness()
    const submitted = []
    test.server.post = (_url, body) => {
      submitted.push(body)
      if (submitted.length === 1) {
        if (failure === 'network') throw new Error('Lost response')
        return rejection(503, 'storage_unavailable')
      }
      return ok({ outcome: 'pending', order: { account_id: '1', order_id: '1', request_id: body.request_id }, fill: null, account: initialAccount })
    }
    await test.client.load(chart)
    await test.client.action('buy', 4)
    assert.ok(test.latest().unresolved)
    assert.equal(await test.client.retryOriginal(), false)
    assert.equal(submitted.length, 1)
    await test.client.checkOutcome()
    assert.equal(test.latest().unresolved.checkedMissing, true)
    assert.equal(submitted.length, 1)
    await test.client.retryOriginal()
    assert.deepEqual(submitted[1], submitted[0])
    assert.equal(test.calls.filter(call => call.path.includes('/orders/by-request/')).length, 1)
    assert.equal(test.latest().unresolved, null)
  }
})

test('historical lookup cannot replace the newer current cash and position projection', async () => {
  const test = harness()
  test.server.post = () => { throw new Error('Lost response') }
  await test.client.load(chart)
  await test.client.action('buy', 4)
  const requestId = test.latest().unresolved.payload.request_id
  test.server.account = {
    ...test.server.account, cash_dec: '600', quantity: 4, position_version: 1, state_version: 2,
    average_cost: { numerator: '100', denominator: '1' },
  }
  test.server.lookup = () => ok({
    order: { account_id: '1', order_id: '1', request_id: requestId, status: 'filled' }, fill: { fill_id: '1' },
    account: { ...initialAccount, cash_dec: 'old projection' },
  })
  await test.client.checkOutcome()
  assert.equal(test.latest().account.cash_dec, '600')
  assert.equal(test.latest().account.position_version, 1)
  assert.equal(test.latest().lookupResult.order.status, 'filled')
})

test('stale position refresh requires review and never silently updates or resubmits the original request', async () => {
  const test = harness()
  const submitted = []
  test.server.post = (_url, body) => {
    submitted.push(body)
    test.server.account.position_version = 1
    test.server.account.state_version = 2
    if (submitted.length === 1) return rejection(409, 'stale_position_version')
    return ok({ outcome: 'pending', order: { account_id: '1', order_id: '2', request_id: body.request_id }, fill: null, account: initialAccount })
  }
  await test.client.load(chart)
  await test.client.action('buy', 4)
  assert.equal(test.latest().account.position_version, 1)
  assert.equal(test.latest().reviewRequired, true)
  await test.client.load({ ...chart, as_of: '2026-11-09T14:31:00Z' })
  assert.equal(test.latest().reviewRequired, true)
  assert.equal(await test.client.action('buy', 4), false)
  assert.equal(submitted.length, 1)
  test.client.acknowledgeReview()
  await test.client.action('buy', 4)
  assert.equal(submitted[1].expected_position_version, 1)
  assert.notEqual(submitted[1].request_id, submitted[0].request_id)
  assert.equal(submitted[0].expected_position_version, 0)
})

test('hold and wait remain available during a pending order and do not lose an unresolved trading request', async () => {
  const test = harness()
  test.server.post = (_url, body) => {
    if (body.action === 'buy') throw new Error('Lost response')
    return ok({ outcome: 'unchanged', order: null, fill: null, account: initialAccount })
  }
  await test.client.load(chart)
  await test.client.action('buy', 4)
  const original = test.latest().unresolved.payload.request_id
  await test.client.action('hold')
  await test.client.action('wait')
  assert.equal(test.latest().unresolved.payload.request_id, original)
  assert.deepEqual(test.calls.filter(call => call.method === 'POST').map(call => call.body.action), ['buy', 'hold', 'wait'])
  assert.equal(test.latest().orders.length, 0)
  assert.equal(test.latest().fills.length, 0)
})

test('a delayed account response is retired when the selected account changes', async () => {
  const test = harness()
  test.server.accounts = [initialAccount, { ...initialAccount, account_id: '2', context_id: 'context-2', name: 'Second account', cash_dec: '2000' }]
  await test.client.load(chart)
  const delayed = Promise.withResolvers()
  const ready = Promise.withResolvers()
  test.server.read = parsed => {
    if (parsed.pathname.endsWith('/1')) {
      ready.resolve()
      return delayed.promise
    }
    return ok({ ...test.server.accounts[1], action_basis: { ...basis, context_id: 'context-2' }, active_context: execution, generation: Number(parsed.searchParams.get('generation')) })
  }
  const old = test.client.refresh()
  await ready.promise
  await test.client.select('2')
  delayed.resolve(ok({ ...initialAccount, active_context: execution, action_basis: basis, generation: 1 }))
  await old
  assert.equal(test.latest().account.account_id, '2')
  assert.equal(test.latest().account.cash_dec, '2000')
})

test('a delayed historical lookup is retired after the position version advances', async () => {
  const test = harness()
  test.server.post = () => { throw new Error('Lost response') }
  await test.client.load(chart)
  await test.client.action('buy', 4)
  const delayed = Promise.withResolvers()
  const ready = Promise.withResolvers()
  test.server.lookup = () => { ready.resolve(); return delayed.promise }
  const lookup = test.client.checkOutcome()
  await ready.promise
  test.server.account.position_version = 1
  test.server.account.state_version = 2
  test.server.account.cash_dec = '600'
  await test.client.refresh()
  delayed.resolve(ok({ order: { account_id: '1', request_id: 'old', status: 'pending' }, fill: null }))
  await lookup
  assert.equal(test.latest().account.cash_dec, '600')
  assert.equal(test.latest().lookupResult, null)
})

test('account creation ambiguity uses filtered request lookup and preserves the original UUID for an explicit retry', async () => {
  const test = harness()
  test.server.accounts = []
  const submitted = []
  test.server.post = (_url, body) => {
    submitted.push(body)
    if (submitted.length === 1) throw new Error('Lost creation response')
    const created = { ...initialAccount, creation_request_id: body.request_id }
    test.server.accounts = [created]
    test.server.account = created
    return ok(created)
  }
  await test.client.load(chart)
  await test.client.create('Constructed AAPL account', '1000')
  await test.client.create('Constructed AAPL account', '1000')
  assert.equal(submitted.length, 1)
  await test.client.checkOutcome()
  const query = test.calls.filter(call => call.method === 'GET' && call.query.has('creation_request_id')).at(-1)
  assert.equal(query.query.get('creation_request_id'), submitted[0].request_id)
  assert.equal(submitted.length, 1)
  assert.match(test.latest().notice, /No recorded account creation was found/)
  await test.client.retryOriginal()
  assert.deepEqual(submitted[1], submitted[0])
  assert.equal(test.latest().account.account_id, '1')
})

test('source, mode, timeframe, replay reset, and unmount retire in-flight writes without changing their request IDs', async () => {
  for (const change of [{ as_of: '2026-11-09T14:31:00Z' }, { source: 'other' }, { mode: 'replay', data_mode: 'replay' }, { interval: '5m' }, { selection_generation: 2 }, null]) {
    const test = harness()
    const ready = Promise.withResolvers()
    const delayed = Promise.withResolvers()
    let submitted
    test.server.post = (_url, body) => { submitted = body; ready.resolve(); return delayed.promise }
    await test.client.load(chart)
    const write = test.client.action('buy', 4)
    await ready.promise
    const frozen = structuredClone(submitted)
    if (change) await test.client.load({ ...chart, ...change })
    else test.client.retire()
    const latest = test.latest()
    delayed.resolve(ok({ outcome: 'pending', account: { ...initialAccount, cash_dec: 'stale' } }))
    await write
    assert.equal(test.latest(), latest)
    assert.deepEqual(submitted, frozen)
  }
})
