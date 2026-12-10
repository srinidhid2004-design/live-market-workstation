import { canonicalJson } from './indicatorView.js'

export const defaultStartingCash = '1000'
export const defaultQuantity = '1'
export const simulatedAccountLabel = 'Simulated account \u2014 no real orders'
export const simulatedPnlLabel = 'Simulated P&L \u2014 no real orders'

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

export function displayAmount(value, field) {
  if (!value) return 'Unavailable'
  if (typeof value[`${field}_display`] === 'string') return value[`${field}_display`]
  if (typeof value[`${field}_dec`] === 'string') return value[`${field}_dec`]
  return exactAmount(value[field])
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
  stale_state_version: 'The account changed. Review its refreshed state and confirm the reset again.',
  account_archived: 'This simulated account is archived. Its history remains available, but it cannot accept new actions.',
  confirmation_required: 'Confirm that reset archives this simulated account and preserves its history.',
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
    pnl: [], pnlCursor: null, pnlReading: false, pnlError: '', resetResult: null,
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
    && ['active', 'archived'].includes(account.state)
}

function validPnl(items, account) {
  return Array.isArray(items) && items.every(row => row.account_id === account.account_id && row.symbol === account.symbol
    && row.context_id === account.context_id && row.source === account.source && row.data_mode === account.data_mode
    && typeof row.snapshot_id === 'string' && row.simulated === true
    && ['fill', 'completed_candle'].includes(row.event_type))
}

function activeContextMatchesView(execution, view) {
  return execution === null || (execution && execution.source === view.source && execution.symbol === view.symbol
    && execution.interval === view.interval && (view.mode === 'replay' ? execution.data_mode === 'replay'
      : ['live', 'constructed'].includes(execution.data_mode)))
}

export function paperSelectionIdentity(view) {
  if (!view) return ''
  return canonicalJson({ mode: view.mode, source: view.source, data_mode: view.data_mode,
    symbol: view.symbol, interval: view.interval, start: view.start ?? null, end: view.end ?? null,
    selection_generation: view.selection_generation ?? null })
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
      if (state.account && (account.position_version !== state.account.position_version
        || account.state_version !== state.account.state_version)) {
        looking?.abort()
        looking = undefined
        markInterruptedWrite()
      }
      update({ account, accounts: state.accounts.map(item => item.account_id === account.account_id ? account : item),
        activeContext: account.active_context, unresolved: unresolvedFor(selectedAccount), writing: Boolean(writing), pnlReading: true })
      const [orderResult, fillResult, pnlResult] = await Promise.allSettled([
        request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/orders?limit=100`, {}, controller),
        request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/fills?limit=100`, {}, controller),
        request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/pnl?limit=100`, {}, controller),
      ])
      if (!isCurrent()) return
      if (orderResult.status === 'fulfilled' && fillResult.status === 'fulfilled'
        && Array.isArray(orderResult.value.items) && Array.isArray(fillResult.value.items)
        && [...orderResult.value.items, ...fillResult.value.items].every(item => item.account_id === selectedAccount)) {
        update({ orders: orderResult.value.items, fills: fillResult.value.items,
          orderCursor: orderResult.value.next_cursor, fillCursor: fillResult.value.next_cursor })
      } else {
        update({ notice: 'The current simulated order or fill history is unavailable. Previously loaded history is preserved.' })
      }
      if (pnlResult.status === 'fulfilled' && validPnl(pnlResult.value.items, account)) {
        update({ pnl: pnlResult.value.items, pnlCursor: pnlResult.value.next_cursor, pnlError: '' })
      } else {
        update({ pnlError: 'Simulated P&L history is unavailable. Previously loaded history is preserved. Refresh to try again.' })
      }
    } catch {
      if (isCurrent()) update({ notice: 'The current simulated account or history is unavailable. Refresh to try again.' })
    } finally {
      if (isCurrent()) update({ reading: false, pnlReading: false })
    }
  }

  async function load(nextContext, preferredAccountId = state.selectedAccountId, knownAccounts = []) {
    const retained = context && state.account && preferredAccountId === state.selectedAccountId
      && paperSelectionIdentity(context) === paperSelectionIdentity(nextContext) ? state : null
    retire()
    if (!nextContext) return
    context = nextContext
    const selectedGeneration = generation
    const controller = new AbortController()
    reading = controller
    update(retained ? { ...retained, account: { ...retained.account, action_basis: null, active_context: null },
      activeContext: null, reading: true, writing: false, pnlReading: false,
      unresolved: unresolvedFor(retained.selectedAccountId), lookupResult: null } : { reading: true })
    try {
      const body = await request(`/api/paper/accounts?${query({ limit: 100 })}`, {}, controller)
      if (generation !== selectedGeneration || controller.signal.aborted) return
      if (body.generation !== selectedGeneration || typeof body.available !== 'boolean' || !Array.isArray(body.accounts)
        || !body.accounts.every(validAccount) || !activeContextMatchesView(body.active_context, context)) {
        throw new Error('Unexpected simulated accounts.')
      }
      // A newly created/reset account may be outside the first bounded list page.
      // These identities come from the accepted response; current values still require GET.
      const accounts = [...body.accounts]
      for (const known of [...knownAccounts, ...(retained ? [retained.account] : [])]) {
        if (validAccount(known) && !accounts.some(item => item.account_id === known.account_id)) accounts.push(known)
      }
      const selected = accounts.find(account => account.account_id === preferredAccountId) ?? accounts[0]
      update({
        available: body.available, activeContext: selected ? null : body.active_context, accounts,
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
      selectedAccountId: accountId, account: null, orders: [], fills: [], pnl: [], orderCursor: null, fillCursor: null,
      pnlCursor: null, pnlReading: false, pnlError: '',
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
        await load(context, body.account_id, [body])
      } else if (attempt.kind === 'reset') {
        if (body.old_account_id !== attempt.accountId || !resetAccountMatches(body.account, attempt)) {
          throw new Error('Unexpected simulated reset result.')
        }
        await acceptReset(attempt, body.account)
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
    if (!context || !account || writing || account.state !== 'active') return false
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

  function resetAccountMatches(account, attempt) {
    return validAccount(account) && account.creation_request_id === attempt.payload.request_id
      && account.supersedes_account_id === attempt.accountId
      && account.name === attempt.payload.name
      && account.initial_cash_dec === (attempt.payload.initial_cash ?? defaultStartingCash)
      && ['source', 'data_mode', 'symbol', 'replay_start_utc', 'replay_end_utc']
        .every(field => (account[field] ?? null) === (attempt.previousAccount[field] ?? null))
  }

  async function acceptReset(attempt, account) {
    const selectedContext = context
    attempts.delete(attempt.accountId)
    writing = undefined
    const archived = { ...attempt.previousAccount, state: 'archived' }
    await load(selectedContext, account.account_id, [archived, account])
    if (context === selectedContext && state.selectedAccountId === account.account_id) {
      update({ resetResult: { oldAccountId: attempt.accountId, newAccountId: account.account_id,
        requestId: attempt.payload.request_id }, unresolved: null,
      notice: `Simulated account ${attempt.accountId} was archived. Account ${account.account_id} is selected; earlier history is preserved.` })
    }
  }

  async function reset(name, initialCash, confirmed, expectedStateVersion = state.account?.state_version) {
    const account = state.account
    if (!context || !account || account.state !== 'active' || writing || state.unresolved
      || state.reading || !state.available || !state.activeContext) return false
    if (!confirmed) {
      update({ notice: paperReason('confirmation_required') })
      return false
    }
    const validation = validateAccountCreation(name, initialCash ?? defaultStartingCash)
    if (!validation.valid || !Number.isInteger(expectedStateVersion) || expectedStateVersion < 0) return false
    const attempt = {
      kind: 'reset', accountId: account.account_id, previousAccount: structuredClone(account),
      payload: { confirm: 'archive_and_create', request_id: globalThis.crypto.randomUUID(),
        name: validation.name, initial_cash: validation.initialCash, expected_state_version: expectedStateVersion },
      url: `/api/paper/accounts/${encodeURIComponent(account.account_id)}/reset`, ambiguous: false, checkedMissing: false,
    }
    attempts.set(account.account_id, attempt)
    return submit(attempt)
  }

  async function checkOutcome() {
    const attempt = state.unresolved
    if (!context || !attempt || looking) return false
    const selectedGeneration = generation
    const selectedAccount = state.selectedAccountId
    const positionVersion = state.account?.position_version
    const stateVersion = state.account?.state_version
    const controller = new AbortController()
    looking = controller
    const isCurrent = () => current(selectedGeneration, selectedAccount) && looking === controller
      && !controller.signal.aborted && state.account?.position_version === positionVersion
      && state.account?.state_version === stateVersion
    try {
      let result
      if (['create', 'reset'].includes(attempt.kind)) {
        const body = await request(`/api/paper/accounts?${query({ limit: 100, creation_request_id: attempt.payload.request_id })}`, {}, controller)
        if (!isCurrent()) return false
        const found = body.accounts?.find(account => account.creation_request_id === attempt.payload.request_id)
        if (found) {
          if (attempt.kind === 'reset') {
            if (!resetAccountMatches(found, attempt)) throw new Error('Unexpected recorded reset account.')
            await acceptReset(attempt, found)
            return true
          }
          if (!validAccount(found)) throw new Error('Unexpected recorded creation account.')
          creationAttempt = undefined
          update({ unresolved: null, notice: 'The original simulated account creation was found.' })
          await load(context, found.account_id, [found])
          return true
        }
        attempt.checkedMissing = true
        update({ unresolved: { ...attempt }, notice: 'The account creation or reset request was not found. Its original request ID is retained.' })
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
          : attempt.kind === 'reset' ? 'No recorded account reset was found. The original request ID is retained. No new request was submitted.'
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
    if (attempt.kind === 'reset' && (attempt.accountId !== state.selectedAccountId
      || state.account?.context_id !== attempt.previousAccount.context_id)) return false
    attempt.checkedMissing = false
    return submit(attempt)
  }

  function acknowledgeReview() {
    if (!state.account || state.reading) return
    reviewAccounts.delete(state.selectedAccountId)
    update({ reviewRequired: false, notice: 'The refreshed position is ready for review. Submit a new action only when its displayed state is correct.' })
  }

  async function moreHistory(kind) {
    if (!['orders', 'fills', 'pnl'].includes(kind)) return
    const cursorKey = { orders: 'orderCursor', fills: 'fillCursor', pnl: 'pnlCursor' }[kind]
    const cursor = state[cursorKey]
    if (!context || !state.account || !cursor) return
    const selectedGeneration = generation
    const selectedAccount = state.selectedAccountId
    const positionVersion = state.account.position_version
    const stateVersion = state.account.state_version
    const controller = new AbortController()
    historyRequests.add(controller)
    const serial = readSerial
    const isCurrent = () => current(selectedGeneration, selectedAccount) && serial === readSerial
      && state.account.position_version === positionVersion && state.account.state_version === stateVersion
    try {
      const result = await request(`/api/paper/accounts/${encodeURIComponent(selectedAccount)}/${kind}?${new URLSearchParams({ limit: 100, cursor })}`, {}, controller)
      if (!isCurrent()) return
      if (!Array.isArray(result.items) || result.items.some(item => item.account_id !== selectedAccount)) throw new Error('Unexpected history page.')
      if (kind === 'pnl' && !validPnl(result.items, state.account)) throw new Error('Unexpected simulated P&L page.')
      const id = { orders: 'order_id', fills: 'fill_id', pnl: 'snapshot_id' }[kind]
      const rows = new Map([...state[kind], ...result.items].map(item => [item[id], item]))
      update({ [kind]: [...rows.values()], [cursorKey]: result.next_cursor, ...(kind === 'pnl' ? { pnlError: '' } : {}) })
    } catch {
      if (isCurrent()) update(kind === 'pnl'
        ? { pnlError: 'The next simulated P&L page is unavailable. Previously loaded history is preserved.' }
        : { notice: 'The next simulated history page is unavailable.' })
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

  return { load, select, refresh, create, action, reset, checkOutcome, retryOriginal, acknowledgeReview, moreHistory, moreAccounts, retire }
}
