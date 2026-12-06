import { canonicalJson } from './indicatorView.js'

export const defaultStartingCash = '1000'
export const defaultQuantity = '1'
export const simulatedAccountLabel = 'Simulated account \u2014 no real orders'

export function validateAccountCreation(name, startingCash) {
  const errors = { name: '', startingCash: '' }
  const trimmedName = name.trim()
  if (!trimmedName || Array.from(trimmedName).length > 64
    || Array.from(trimmedName).some(character => character !== ' ' && /[\p{C}\p{Z}]/u.test(character))) {
    errors.name = 'Enter a printable account name from 1 to 64 characters.'
  }
  const text = String(startingCash).trim()
  const decimal = /^(0|[1-9]\d{0,9})(?:\.(\d{1,100}))?$/.exec(text)
  const whole = decimal?.[1]
  const fraction = decimal?.[2] ?? ''
  if (!decimal || !/[1-9]/.test(text) || whole.length > 10
    || (whole.length === 10 && (whole > '1000000000' || (whole === '1000000000' && /[1-9]/.test(fraction))))) {
    errors.startingCash = 'Enter a positive USD amount no greater than 1,000,000,000.'
  }
  const canonicalFraction = fraction.replace(/0+$/, '')
  return {
    valid: !errors.name && !errors.startingCash, errors, name: trimmedName,
    initialCash: decimal ? whole + (canonicalFraction ? `.${canonicalFraction}` : '') : null,
  }
}

export function validateQuantity(value) {
  const text = String(value)
  const valid = typeof value !== 'boolean' && /^[1-9]\d{0,6}$/.test(text) && Number(text) <= 1_000_000
  return { valid, quantity: valid ? Number(text) : null, error: valid ? '' : 'Enter a whole number of shares from 1 to 1,000,000.' }
}

export function exactAmount(value) {
  if (value === null || value === undefined) return 'Unavailable'
  return value.denominator === '1' ? value.numerator : `${value.numerator} / ${value.denominator}`
}

export function paperViewIdentity(context) {
  if (!context) return ''
  return canonicalJson({
    mode: context.mode, source: context.source, data_mode: context.data_mode,
    symbol: context.symbol, interval: context.interval, as_of: context.as_of,
    start: context.start ?? null, end: context.end ?? null,
    position: context.position ?? null, observation_id: context.observation_id ?? null,
    selection_generation: context.selection_generation ?? null, candles: context.candles,
  })
}

const messages = {
  stale_position_version: 'The position changed. Review the refreshed account before submitting a new action.',
  pending_order_exists: 'A simulated order is already pending. Hold and wait remain available.',
  no_position: 'There is no simulated position to close.',
  request_conflict: 'This request ID belongs to a different action. Its original outcome is preserved.',
  account_limit: 'This source and mode have reached the simulated account limit.',
  context_unavailable: 'The account execution context is unavailable. Its saved history remains readable.',
  insufficient_cash: 'The simulated account has insufficient cash for this order.',
  insufficient_quantity: 'The requested sale exceeds the simulated shares held.',
  position_quantity_unavailable: 'The requested share quantity is unavailable. No partial fill was made.',
}

export function paperReason(code) {
  return messages[code] ?? 'The simulated request could not be completed. Review the current account and settings.'
}

class PaperResponseError extends Error {
  constructor(status, code) {
    super('The paper account request was rejected.')
    this.status = status
    this.code = code
  }
}

export function initialPaperAccountView() {
  return {
    available: null, activeContext: null, accounts: [], selectedAccountId: '', account: null,
    orders: [], fills: [], orderCursor: null, fillCursor: null, accountCursor: null,
    reading: false, writing: false, notice: '', reviewRequired: false,
    unresolved: null, lookupResult: null, lastRequestId: null,
  }
}

function validAccount(account) {
  return account && typeof account.account_id === 'string' && typeof account.context_id === 'string'
    && account.symbol === 'AAPL' && ['live', 'constructed', 'replay'].includes(account.data_mode)
    && typeof account.source === 'string' && typeof account.cash_dec === 'string'
    && Number.isInteger(account.quantity) && account.quantity >= 0
    && Number.isInteger(account.position_version) && account.position_version >= 0
    && Number.isInteger(account.state_version) && account.state_version >= 0
}

function activeContextMatchesView(execution, view) {
  return execution === null || (execution && execution.source === view.source && execution.symbol === view.symbol
    && execution.interval === view.interval && (view.mode === 'replay' ? execution.data_mode === 'replay'
      : ['live', 'constructed'].includes(execution.data_mode)))
}

export function createPaperAccountRequests({ fetcher = globalThis.fetch, receive }) {
  let state = initialPaperAccountView()
  let context
  let generation = 0
  let readSerial = 0
  let reading
  let writing
  let looking
  let creationAttempt
  const attempts = new Map()
  const reviewAccounts = new Set()
  const historyRequests = new Set()

  function update(patch) {
    state = { ...state, ...patch }
    receive(state)
  }

  function query(extra = {}) {
    return new URLSearchParams({ mode: context.mode, interval: context.interval, generation, ...extra })
  }

  function current(selectedGeneration, accountId = state.selectedAccountId) {
    return Boolean(context) && generation === selectedGeneration && state.selectedAccountId === accountId
  }

  async function request(url, options = {}, controller) {
    const response = await fetcher(url, {
      cache: 'no-store', credentials: 'same-origin', ...options,
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
    })
    if (!response.ok) {
      let code = 'request_failed'
      try {
        const body = await response.json()
        if (/^[a-z_]{1,64}$/.test(body.detail?.code)) code = body.detail.code
      } catch {
        // A bounded public fallback covers non-JSON failures.
      }
      throw new PaperResponseError(response.status, code)
    }
    return response.json()
  }

  function markInterruptedWrite() {
    if (!writing) return
    writing.controller.abort()
    if (!writing.attempt.noOp) writing.attempt.ambiguous = true
    writing = undefined
  }

  function retire() {
    generation += 1
    readSerial += 1
    reading?.abort()
    looking?.abort()
    for (const controller of historyRequests) controller.abort()
    historyRequests.clear()
    markInterruptedWrite()
    reading = looking = undefined
    context = undefined
    state = initialPaperAccountView()
    receive(state)
  }

  function unresolvedFor(accountId) {
    const attempt = attempts.get(accountId)
    return attempt?.ambiguous ? attempt : creationAttempt?.ambiguous ? creationAttempt : null
  }

  function accountMatchesView(account) {
    if (!validAccount(account)) return false
    return account.account_id === state.selectedAccountId
      && (!state.account || account.context_id === state.account.context_id)
      && (!state.account || account.state_version >= state.account.state_version)
      && (!state.account || account.position_version >= state.account.position_version)
  }

  async function refresh() {
    if (!context || !state.selectedAccountId) return
    const selectedGeneration = generation
    const selectedAccount = state.selectedAccountId
    const serial = ++readSerial
    reading?.abort()
    const controller = new AbortController()
    reading = controller
    const isCurrent = () => current(selectedGeneration, selectedAccount) && serial === readSerial && !controller.signal.aborted
    update({ reading: true })
    try {
      const account = await request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}?${query()}`, {}, controller)
      if (!isCurrent()) return
      if (account.generation !== selectedGeneration || !accountMatchesView(account)
        || !activeContextMatchesView(account.active_context, context)) throw new Error('Retired account projection.')
      if (state.account && account.position_version !== state.account.position_version) {
        looking?.abort()
        looking = undefined
        markInterruptedWrite()
      }
      update({ account, activeContext: account.active_context, unresolved: unresolvedFor(selectedAccount), writing: Boolean(writing) })
      const [orders, fills] = await Promise.all([
        request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/orders?limit=100`, {}, controller),
        request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/fills?limit=100`, {}, controller),
      ])
      if (!isCurrent()) return
      if (!Array.isArray(orders.items) || !Array.isArray(fills.items)
        || [...orders.items, ...fills.items].some(item => item.account_id !== selectedAccount)) {
        throw new Error('Unexpected simulated history.')
      }
      update({ orders: orders.items, fills: fills.items, orderCursor: orders.next_cursor, fillCursor: fills.next_cursor })
    } catch {
      if (isCurrent()) update({ notice: 'The current simulated account or history is unavailable. Refresh to try again.' })
    } finally {
      if (isCurrent()) update({ reading: false })
    }
  }

  async function load(nextContext, preferredAccountId = state.selectedAccountId) {
    retire()
    if (!nextContext) return
    context = nextContext
    const selectedGeneration = generation
    const controller = new AbortController()
    reading = controller
    update({ reading: true })
    try {
      const body = await request(`/api/paper/accounts?${query({ limit: 100 })}`, {}, controller)
      if (generation !== selectedGeneration || controller.signal.aborted) return
      if (body.generation !== selectedGeneration || typeof body.available !== 'boolean' || !Array.isArray(body.accounts)
        || !body.accounts.every(validAccount) || !activeContextMatchesView(body.active_context, context)) {
        throw new Error('Unexpected simulated accounts.')
      }
      const selected = body.accounts.find(account => account.account_id === preferredAccountId) ?? body.accounts[0]
      update({
        available: body.available, activeContext: body.active_context, accounts: body.accounts,
        selectedAccountId: selected?.account_id ?? '', accountCursor: body.next_cursor,
        unresolved: unresolvedFor(selected?.account_id), reviewRequired: reviewAccounts.has(selected?.account_id), reading: false,
      })
      if (selected) await refresh()
    } catch (error) {
      if (generation === selectedGeneration && !controller.signal.aborted) {
        update({ available: error instanceof PaperResponseError && error.status === 503 ? false : null,
          reading: false, notice: 'Simulated account storage is unavailable. Reopen this panel to try again.' })
      }
    }
  }

  async function select(accountId) {
    if (!context || !state.accounts.some(account => account.account_id === accountId)) return
    generation += 1
    readSerial += 1
    reading?.abort()
    looking?.abort()
    for (const controller of historyRequests) controller.abort()
    historyRequests.clear()
    markInterruptedWrite()
    update({
      selectedAccountId: accountId, account: null, orders: [], fills: [], orderCursor: null, fillCursor: null,
      lookupResult: null, reviewRequired: reviewAccounts.has(accountId), unresolved: unresolvedFor(accountId), notice: '', writing: false,
    })
    await refresh()
  }

  async function submit(attempt) {
    if (!context || writing) return false
    const selectedGeneration = generation
    const selectedAccount = state.selectedAccountId
    const controller = new AbortController()
    writing = { controller, attempt }
    const isCurrent = () => current(selectedGeneration, selectedAccount) && writing?.controller === controller && !controller.signal.aborted
    update({ writing: true, notice: '', lastRequestId: attempt.payload.request_id })
    try {
      const body = await request(attempt.url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(attempt.payload),
      }, controller)
      if (!isCurrent()) return false
      if (attempt.kind === 'create') {
        if (!validAccount(body) || body.creation_request_id !== attempt.payload.request_id
          || !['source', 'data_mode', 'symbol'].every(field => body[field] === attempt.payload[field])) {
          throw new Error('Unexpected account creation.')
        }
        creationAttempt = undefined
        writing = undefined
        update({ writing: false, unresolved: null, notice: 'Simulated account created.' })
        await load(context, body.account_id)
      } else {
        if (!['pending', 'filled', 'rejected', 'cancelled', 'unchanged'].includes(body.outcome)
          || (attempt.noOp ? body.order !== null || body.fill !== null
            : body.order?.account_id !== attempt.accountId || body.order?.request_id !== attempt.payload.request_id)
          || (body.fill && (body.fill.account_id !== attempt.accountId || body.fill.order_id !== body.order.order_id))) {
          throw new Error('Unexpected simulated order result.')
        }
        // An accepted-request retry may contain an old account projection. Read current state separately.
        if (!attempt.noOp) attempts.delete(attempt.accountId)
        writing = undefined
        update({
          writing: false, unresolved: unresolvedFor(attempt.accountId), lookupResult: null,
          notice: body.outcome === 'rejected' ? paperReason(body.order?.rejection_code)
            : ['hold', 'wait'].includes(attempt.payload.action) ? `${attempt.payload.action === 'hold' ? 'Hold' : 'Wait'} selected. No order was created.`
              : 'Simulated order accepted. Its status is shown in the history.',
        })
        await refresh()
      }
      return true
    } catch (error) {
      if (!isCurrent()) return false
      if (error instanceof PaperResponseError && error.status < 500) {
        if (attempt.kind === 'create') creationAttempt = undefined
        else if (!attempt.noOp) attempts.delete(attempt.accountId)
        writing = undefined
        if (error.code === 'stale_position_version') reviewAccounts.add(selectedAccount)
        update({ writing: false, unresolved: unresolvedFor(selectedAccount), notice: paperReason(error.code), reviewRequired: reviewAccounts.has(selectedAccount) })
        if (attempt.kind !== 'create') await refresh()
      } else {
        if (attempt.noOp) update({ notice: 'The hold or wait response is unavailable. No simulated order is created by either action.' })
        else {
          attempt.ambiguous = true
          update({ unresolved: attempt, notice: 'The request outcome is unresolved. Check its original request ID before retrying.' })
        }
      }
      return false
    } finally {
      if (writing?.controller === controller) {
        writing = undefined
        update({ writing: false })
      }
    }
  }

  async function create(name, initialCash) {
    if (!context || !state.available || !state.activeContext || writing) return false
    if (creationAttempt?.ambiguous) {
      update({ unresolved: creationAttempt, notice: 'Check the original account creation outcome before retrying.' })
      return false
    }
    const execution = state.activeContext
    const payload = {
      request_id: globalThis.crypto.randomUUID(), name, initial_cash: initialCash,
      source: execution.source, data_mode: execution.data_mode, symbol: execution.symbol,
    }
    if (execution.data_mode === 'replay') {
      payload.replay_start = execution.replay_start
      payload.replay_end = execution.replay_end
    }
    creationAttempt = { kind: 'create', payload, url: '/api/paper/accounts', ambiguous: false, checkedMissing: false }
    return submit(creationAttempt)
  }

  async function action(action, quantity) {
    const account = state.account
    if (!context || !account || writing) return false
    const noOp = ['hold', 'wait'].includes(action)
    if (!noOp && (state.reviewRequired || state.unresolved || account.pending_order || !account.action_basis)) return false
    if (!noOp && !account.action_basis) {
      update({ notice: paperReason('context_unavailable') })
      return false
    }
    const payload = {
      ...structuredClone(account.action_basis ?? { context_id: account.context_id, symbol: account.symbol }),
      request_id: globalThis.crypto.randomUUID(), action,
    }
    if (['buy', 'sell'].includes(action)) payload.quantity = quantity
    const attempt = {
      kind: 'action', accountId: account.account_id, payload,
      url: `/api/paper/accounts/${encodeURIComponent(account.account_id)}/actions`, ambiguous: false, checkedMissing: false, noOp,
    }
    if (!noOp) attempts.set(account.account_id, attempt)
    return submit(attempt)
  }

  async function checkOutcome() {
    const attempt = state.unresolved
    if (!context || !attempt || looking) return false
    const selectedGeneration = generation
    const selectedAccount = state.selectedAccountId
    const positionVersion = state.account?.position_version
    const controller = new AbortController()
    looking = controller
    const isCurrent = () => current(selectedGeneration, selectedAccount) && looking === controller
      && !controller.signal.aborted && state.account?.position_version === positionVersion
    try {
      let result
      if (attempt.kind === 'create') {
        const body = await request(`/api/paper/accounts?${query({ limit: 100, creation_request_id: attempt.payload.request_id })}`, {}, controller)
        if (!isCurrent()) return false
        const found = body.accounts?.find(account => account.creation_request_id === attempt.payload.request_id)
        if (found) {
          creationAttempt = undefined
          update({ unresolved: null, notice: 'The original simulated account creation was found.' })
          await load(context, found.account_id)
          return true
        }
        attempt.checkedMissing = true
        update({ unresolved: { ...attempt }, notice: 'The creation request was not found in this account page. Its original request ID is retained.' })
        return false
      }
      result = await request(`/api/paper/accounts/${encodeURIComponent(attempt.accountId)}/orders/by-request/${encodeURIComponent(attempt.payload.request_id)}`, {}, controller)
      if (!isCurrent()) return false
      if (result.order?.account_id !== attempt.accountId || result.order?.request_id !== attempt.payload.request_id) throw new Error('Unexpected historical order.')
      attempts.delete(attempt.accountId)
      update({ unresolved: null, lookupResult: result, notice: 'The original simulated order was found. Current account state is refreshed separately.' })
      await refresh()
      return true
    } catch (error) {
      if (!isCurrent()) return false
      if (error instanceof PaperResponseError && error.status === 404) {
        attempt.checkedMissing = true
        update({ unresolved: { ...attempt }, notice: attempt.kind === 'create'
          ? 'No recorded account creation was found. The original request ID is retained. No new request was submitted.'
          : 'No recorded order was found. The original request ID is retained. No new request was submitted.' })
      } else update({ notice: 'The original request outcome is still unavailable. Its request ID is retained.' })
      return false
    } finally {
      if (looking === controller) looking = undefined
    }
  }

  async function retryOriginal() {
    const attempt = state.unresolved
    if (!attempt?.checkedMissing || !context || writing) return false
    if (attempt.kind === 'action' && (attempt.accountId !== state.selectedAccountId
      || !state.account?.action_basis || state.account.context_id !== attempt.payload.context_id)) return false
    if (attempt.kind === 'create' && (!state.activeContext || !['source', 'data_mode', 'symbol']
      .every(field => state.activeContext[field] === attempt.payload[field]))) return false
    attempt.checkedMissing = false
    return submit(attempt)
  }

  function acknowledgeReview() {
    if (!state.account || state.reading) return
    reviewAccounts.delete(state.selectedAccountId)
    update({ reviewRequired: false, notice: 'The refreshed position is ready for review. Submit a new action only when its displayed state is correct.' })
  }

  async function moreHistory(kind) {
    if (!['orders', 'fills'].includes(kind)) return
    const cursor = kind === 'orders' ? state.orderCursor : state.fillCursor
    if (!context || !state.account || !cursor) return
    const selectedGeneration = generation
    const selectedAccount = state.selectedAccountId
    const positionVersion = state.account.position_version
    const controller = new AbortController()
    historyRequests.add(controller)
    const serial = readSerial
    try {
      const result = await request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/${kind}?${new URLSearchParams({ limit: 100, cursor })}`, {}, controller)
      if (!current(selectedGeneration, selectedAccount) || serial !== readSerial || state.account.position_version !== positionVersion) return
      if (!Array.isArray(result.items) || result.items.some(item => item.account_id !== selectedAccount)) throw new Error('Unexpected history page.')
      const id = kind === 'orders' ? 'order_id' : 'fill_id'
      const rows = new Map([...state[kind], ...result.items].map(item => [item[id], item]))
      update({ [kind]: [...rows.values()], [kind === 'orders' ? 'orderCursor' : 'fillCursor']: result.next_cursor })
    } catch {
      if (current(selectedGeneration, selectedAccount)) update({ notice: 'The next simulated history page is unavailable.' })
    } finally {
      historyRequests.delete(controller)
    }
  }

  async function moreAccounts() {
    if (!context || !state.accountCursor) return
    const selectedGeneration = generation
    const controller = new AbortController()
    historyRequests.add(controller)
    try {
      const result = await request(`/api/paper/accounts?${query({ limit: 100, cursor: state.accountCursor })}`, {}, controller)
      if (generation !== selectedGeneration || controller.signal.aborted) return
      if (result.generation !== selectedGeneration || !Array.isArray(result.accounts) || !result.accounts.every(validAccount)) {
        throw new Error('Unexpected simulated account page.')
      }
      const rows = new Map([...state.accounts, ...result.accounts].map(account => [account.account_id, account]))
      update({ accounts: [...rows.values()], accountCursor: result.next_cursor })
    } catch {
      if (generation === selectedGeneration) update({ notice: 'The next simulated account page is unavailable.' })
    } finally {
      historyRequests.delete(controller)
    }
  }

  return { load, select, refresh, create, action, checkOutcome, retryOriginal, acknowledgeReview, moreHistory, moreAccounts, retire }
}
