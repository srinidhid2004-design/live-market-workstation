<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import {
  createPaperAccountRequests, defaultQuantity, defaultStartingCash, displayAmount, exactAmount, initialPaperAccountView,
  paperReason, paperSelectionIdentity, paperViewIdentity, simulatedAccountLabel, simulatedPnlLabel, validateAccountCreation, validateQuantity,
} from '../paperAccountView.js'

const props = defineProps({ context: { type: Object, default: null } })
const view = ref(initialPaperAccountView())
const accountName = ref('')
const startingCash = ref(defaultStartingCash)
const quantity = ref(defaultQuantity)
const errors = ref({ name: '', startingCash: '', quantity: '', resetName: '', resetCash: '' })
const resetOpen = ref(false)
const resetName = ref('')
const resetCash = ref(defaultStartingCash)
const resetConfirmed = ref(false)
const resetVersion = ref(null)
const resetAccountId = ref(null)
const announcement = ref('')
let active = true
const requests = createPaperAccountRequests({ receive: state => { view.value = state } })
const viewIdentity = computed(() => paperViewIdentity(props.context))
const cannotOrder = computed(() => !view.value.account?.action_basis || view.value.reading || view.value.writing
  || view.value.account?.state !== 'active' || !!view.value.account?.pending_order || !!view.value.unresolved || view.value.reviewRequired)
const modeNames = { live: 'Live', constructed: 'Constructed', replay: 'Replay' }

watch(viewIdentity, () => requests.load(props.context), { immediate: true, flush: 'sync' })
watch(() => [view.value.account?.account_id, view.value.account?.state_version], ([id, version]) => {
  if (!resetOpen.value || !id) return
  if (id !== resetAccountId.value) {
    resetOpen.value = false
    resetConfirmed.value = false
  } else if (version !== resetVersion.value) {
    resetConfirmed.value = false
    resetVersion.value = version
    announcement.value = 'The account changed. Review the refreshed state and confirm the reset again.'
  }
})
watch(() => paperSelectionIdentity(props.context), () => {
  resetOpen.value = false
  resetConfirmed.value = false
})

async function createAccount() {
  const validation = validateAccountCreation(accountName.value, startingCash.value)
  errors.value = { ...errors.value, ...validation.errors }
  if (!validation.valid) {
    announcement.value = Object.values(validation.errors).filter(Boolean).join(' ')
    return
  }
  const identity = viewIdentity.value
  await requests.create(validation.name, validation.initialCash)
  if (active && identity === viewIdentity.value) announcement.value = view.value.notice || 'Simulated account refreshed.'
}

async function act(action) {
  let shares
  if (['buy', 'sell'].includes(action)) {
    const validation = validateQuantity(quantity.value)
    errors.value.quantity = validation.error
    if (!validation.valid) {
      announcement.value = validation.error
      return
    }
    shares = validation.quantity
  }
  const identity = viewIdentity.value
  const accountId = view.value.selectedAccountId
  await requests.action(action, shares)
  if (active && identity === viewIdentity.value && accountId === view.value.selectedAccountId) announcement.value = view.value.notice
}

async function refreshAccount() {
  const identity = viewIdentity.value
  const accountId = view.value.selectedAccountId
  await requests.refresh()
  if (active && identity === viewIdentity.value && accountId === view.value.selectedAccountId) {
    announcement.value = view.value.notice || 'Simulated account refreshed.'
  }
}

async function checkOutcome() {
  const identity = viewIdentity.value
  const accountId = view.value.selectedAccountId
  await requests.checkOutcome()
  if (active && identity === viewIdentity.value && accountId === view.value.selectedAccountId) announcement.value = view.value.notice
}

async function retryOriginal() {
  const identity = viewIdentity.value
  const accountId = view.value.selectedAccountId
  await requests.retryOriginal()
  if (active && identity === viewIdentity.value && accountId === view.value.selectedAccountId) announcement.value = view.value.notice
}

function openReset() {
  resetName.value = ''
  resetCash.value = defaultStartingCash
  resetVersion.value = view.value.account.state_version
  resetAccountId.value = view.value.account.account_id
  resetConfirmed.value = false
  resetOpen.value = true
}

async function confirmReset() {
  const validation = validateAccountCreation(resetName.value, resetCash.value)
  errors.value.resetName = validation.errors.name
  errors.value.resetCash = validation.errors.startingCash
  if (!validation.valid || !resetConfirmed.value) {
    announcement.value = !resetConfirmed.value ? 'Confirm that reset archives this account and preserves its history.'
      : Object.values(validation.errors).filter(Boolean).join(' ')
    return
  }
  const identity = viewIdentity.value
  const success = await requests.reset(validation.name, validation.initialCash, true, resetVersion.value)
  if (active && identity === viewIdentity.value) {
    if (success) resetOpen.value = false
    announcement.value = view.value.notice
  }
}

onBeforeUnmount(() => {
  active = false
  requests.retire()
})
</script>

<template>
  <section aria-labelledby="paper-account-heading" class="paper-account">
    <h3 id="paper-account-heading">{{ simulatedAccountLabel }}</h3>
    <p>A simulated accepted order fills once at the next eligible observed price after submission, with zero fees.</p>
    <p>Only AAPL whole shares are supported, with no borrowing or shorting. Hold and wait create no order.</p>
    <p v-if="view.available === false">Simulated account storage is unavailable. Use a separately configured schema-v2 database.</p>
    <p v-else-if="view.available && !view.activeContext">No active simulated execution context is available. Saved account history remains readable.</p>
    <form aria-label="Create simulated account" @submit.prevent="createAccount">
      <div>
        <label for="paper-account-name">Account name</label>
        <input id="paper-account-name" v-model="accountName" type="text" autocomplete="off"
          :aria-invalid="!!errors.name" aria-describedby="paper-account-name-error">
        <p v-if="errors.name" id="paper-account-name-error" class="field-error">{{ errors.name }}</p>
      </div>
      <div>
        <label for="paper-starting-cash">Starting cash (USD)</label>
        <input id="paper-starting-cash" v-model="startingCash" type="text" inputmode="decimal"
          :aria-invalid="!!errors.startingCash" aria-describedby="paper-starting-cash-error">
        <p v-if="errors.startingCash" id="paper-starting-cash-error" class="field-error">{{ errors.startingCash }}</p>
      </div>
      <button type="submit" :disabled="!view.available || !view.activeContext || view.writing || !!view.unresolved">Create account</button>
    </form>
    <div v-if="view.accounts.length" class="selection">
      <label for="paper-account-selection">Simulated account</label>
      <select id="paper-account-selection" :value="view.selectedAccountId" @change="requests.select($event.target.value)">
        <option v-for="account in view.accounts" :key="account.account_id" :value="account.account_id">{{ account.name }}{{ account.state === 'archived' ? ' (Archived)' : '' }}</option>
      </select>
      <button v-if="view.accountCursor" type="button" @click="requests.moreAccounts">Load more simulated accounts</button>
    </div>
    <p v-if="view.reading">Refreshing simulated account.</p>
    <p v-if="view.notice" aria-label="Simulated account status">{{ view.notice }}</p>
    <p class="screen-reader" aria-live="polite" aria-atomic="true">{{ announcement }}</p>
    <template v-if="view.account">
      <dl aria-label="Simulated account state">
        <div><dt>Account ID</dt><dd>{{ view.account.account_id }}</dd></div>
        <div><dt>Account state</dt><dd>{{ view.account.state === 'archived' ? 'Archived' : 'Active' }}</dd></div>
        <div v-if="view.account.archived_at_utc"><dt>Archived UTC</dt><dd>{{ view.account.archived_at_utc }}</dd></div>
        <div v-if="view.account.supersedes_account_id"><dt>Replaces archived account</dt><dd>{{ view.account.supersedes_account_id }}</dd></div>
        <div><dt>Source</dt><dd>{{ view.account.source }}</dd></div>
        <div><dt>Execution mode</dt><dd>{{ modeNames[view.account.data_mode] }}</dd></div>
        <div><dt>Cash balance (USD)</dt><dd>{{ view.account.cash_display ?? view.account.cash_dec }}</dd></div>
        <div><dt>Shares held</dt><dd>{{ view.account.quantity }}</dd></div>
        <div><dt>Average cost (exact USD)</dt><dd>{{ exactAmount(view.account.average_cost) }}</dd></div>
        <div><dt>Fill-realized P&amp;L (exact USD)</dt><dd>{{ exactAmount(view.account.realized_pnl) }}</dd></div>
        <div><dt>Position version</dt><dd>{{ view.account.position_version }}</dd></div>
        <div><dt>State version</dt><dd>{{ view.account.state_version }}</dd></div>
        <div><dt>Pending order</dt><dd v-if="view.account.pending_order">Pending {{ view.account.pending_order.action }} {{ view.account.pending_order.requested_quantity }} shares (order {{ view.account.pending_order.order_id }})</dd><dd v-else>None</dd></div>
        <div><dt>Evidence evaluation (UTC)</dt><dd>{{ view.account.action_basis?.evaluation_time ?? 'Unavailable' }}</dd></div>
      </dl>
      <button type="button" :disabled="view.reading" @click="refreshAccount">Refresh account</button>
      <div class="actions">
        <div>
          <label for="paper-quantity">Quantity</label>
          <input id="paper-quantity" v-model="quantity" type="text" inputmode="numeric"
            :aria-invalid="!!errors.quantity" aria-describedby="paper-quantity-error">
          <p v-if="errors.quantity" id="paper-quantity-error" class="field-error">{{ errors.quantity }}</p>
        </div>
        <button type="button" :disabled="cannotOrder" @click="act('buy')">Buy</button>
        <button type="button" :disabled="cannotOrder" @click="act('sell')">Sell</button>
        <button type="button" :disabled="cannotOrder" @click="act('close')">Close position</button>
        <button type="button" :disabled="view.writing || view.account.state !== 'active'" @click="act('hold')">Hold</button>
        <button type="button" :disabled="view.writing || view.account.state !== 'active'" @click="act('wait')">Wait</button>
      </div>
      <p v-if="view.account.pending_order">One simulated order is pending. Its stored quantity is {{ view.account.pending_order.requested_quantity }}. Buy, sell, and close are unavailable until it resolves.</p>
      <div v-if="view.reviewRequired">
        <p>The position changed. Review the refreshed cash, shares, and position version before submitting a new action.</p>
        <button type="button" :disabled="view.reading" @click="requests.acknowledgeReview">Review refreshed position</button>
      </div>
      <p v-if="view.account.state === 'archived'">This simulated account is archived. Its orders, fills, balances, and P&amp;L history remain readable.</p>
      <div v-if="view.resetResult" aria-label="Simulated reset result">
        <p>Account {{ view.resetResult.oldAccountId }} is archived. New account {{ view.resetResult.newAccountId }} preserves the reset link. Reset created no order or fill and deleted no history.</p>
        <button v-if="view.selectedAccountId !== view.resetResult.oldAccountId" type="button" :disabled="view.reading" @click="requests.select(view.resetResult.oldAccountId)">View archived account</button>
        <button v-else type="button" :disabled="view.reading" @click="requests.select(view.resetResult.newAccountId)">View new simulated account</button>
      </div>
      <button v-if="view.account.state === 'active' && !resetOpen" type="button"
        :disabled="view.writing || view.reading || !!view.unresolved || !view.activeContext" @click="openReset">Reset simulated account</button>
      <form v-if="resetOpen && view.account.state === 'active'" aria-label="Confirm simulated account reset" @submit.prevent="confirmReset">
        <p>Reset archives account {{ view.account.account_id }} at state version {{ resetVersion }} and creates a new flat simulated account. A pending order is cancelled. All earlier orders, fills, P&amp;L, and recorded observations are preserved.</p>
        <div>
          <label for="paper-reset-name">New account name after reset</label>
          <input id="paper-reset-name" v-model="resetName" type="text" autocomplete="off"
            :aria-invalid="!!errors.resetName" aria-describedby="paper-reset-name-error">
          <p v-if="errors.resetName" id="paper-reset-name-error" class="field-error">{{ errors.resetName }}</p>
        </div>
        <div>
          <label for="paper-reset-cash">Reset starting cash (USD)</label>
          <input id="paper-reset-cash" v-model="resetCash" type="text" inputmode="decimal"
            :aria-invalid="!!errors.resetCash" aria-describedby="paper-reset-cash-error">
          <p v-if="errors.resetCash" id="paper-reset-cash-error" class="field-error">{{ errors.resetCash }}</p>
        </div>
        <div>
          <input id="paper-reset-confirm" v-model="resetConfirmed" type="checkbox">
          <label for="paper-reset-confirm">I confirm this archives the selected simulated account and preserves its history.</label>
        </div>
        <button type="submit" :disabled="view.writing || view.reading || !!view.unresolved || !resetConfirmed || !view.activeContext">Archive and create simulated account</button>
        <button type="button" :disabled="view.writing" @click="resetOpen = false; resetConfirmed = false">Cancel reset</button>
      </form>
    </template>
    <div v-if="view.unresolved" class="unresolved">
      <p>Unresolved request ID {{ view.unresolved.payload.request_id }}</p>
      <button type="button" :disabled="view.writing" @click="checkOutcome">Check request outcome</button>
      <button v-if="view.unresolved.checkedMissing" type="button" :disabled="view.writing" @click="retryOriginal">Retry original request</button>
      <p>The original request ID and submitted payload are retained. Checking an outcome does not submit another order.</p>
    </div>
    <p v-if="view.lastRequestId">Last submitted request ID {{ view.lastRequestId }}</p>
    <p v-if="view.lookupResult">Recorded outcome for request {{ view.lookupResult.order.request_id }} is {{ view.lookupResult.order.status }} (simulated order {{ view.lookupResult.order.order_id }}).</p>
    <template v-if="view.account">
      <section aria-labelledby="paper-pnl-heading" class="pnl">
        <h4 id="paper-pnl-heading">{{ simulatedPnlLabel }}</h4>
        <p>Values are calculated by the backend from recorded fills and completed candles. Simulated results are not financial advice and do not establish future profitability.</p>
        <p>Completed-candle valuations use the timeframe saved with the account's most recent recorded order. Changing only the chart does not change it. Forming candles create no confirmed P&amp;L row.</p>
        <dl aria-label="Simulated current valuation">
          <div><dt>Valuation timeframe</dt><dd>{{ view.account.valuation?.valuation_interval ?? 'Unavailable' }}</dd></div>
          <div><dt>Current mark context</dt><dd>{{ view.account.valuation?.valuation_price_dec ? (view.account.valuation.interval ?? 'Observation fill') : 'Unavailable' }}</dd></div>
          <div><dt>Valuation source</dt><dd>{{ view.account.valuation?.valuation_source ?? 'Unavailable' }}</dd></div>
          <div><dt>Valuation time (UTC)</dt><dd>{{ view.account.valuation?.valuation_time_utc ?? 'Unavailable' }}</dd></div>
          <div><dt>Valuation price (USD)</dt><dd>{{ displayAmount(view.account.valuation, 'valuation_price') }}</dd></div>
          <div><dt>Market value (USD)</dt><dd>{{ displayAmount(view.account.valuation, 'market_value') }}</dd></div>
          <div><dt>Cumulative realized P&amp;L (USD)</dt><dd>{{ displayAmount(view.account, 'realized_pnl') }}</dd></div>
          <div><dt>Unrealized P&amp;L (USD)</dt><dd>{{ displayAmount(view.account.valuation, 'unrealized_pnl') }}</dd></div>
          <div><dt>Equity (USD)</dt><dd>{{ displayAmount(view.account.valuation, 'equity') }}</dd></div>
          <div><dt>Total P&amp;L (USD)</dt><dd>{{ displayAmount(view.account.valuation, 'total_pnl') }}</dd></div>
        </dl>
        <p v-if="view.account.quantity && !view.account.valuation?.available">The open position has no usable valuation. Cash, shares, average cost, and cumulative realized P&amp;L remain known.</p>
        <p v-else-if="view.account.quantity === 0">A flat account needs no quote: market value and unrealized P&amp;L are zero, equity equals cash, and total P&amp;L equals cumulative realized P&amp;L.</p>
        <p v-if="view.pnlReading">Loading simulated P&amp;L history.</p>
        <p v-if="view.pnlError" class="field-error" aria-label="Simulated P&L history status">{{ view.pnlError }}</p>
        <p v-else-if="!view.pnl.length && !view.pnlReading">No simulated P&amp;L snapshots yet.</p>
        <div v-if="view.pnl.length" class="history-table" tabindex="0" aria-label="Scrollable simulated P&L history">
          <table aria-label="Simulated P&L history" class="pnl-table">
            <thead><tr>
              <th scope="col">Snapshot / event</th><th scope="col">Cash USD</th><th scope="col">Shares</th>
              <th scope="col">Average cost (exact USD)</th><th scope="col">Market value USD</th>
              <th scope="col">Realized USD</th><th scope="col">Unrealized USD</th><th scope="col">Equity USD</th>
              <th scope="col">Total P&amp;L USD</th><th scope="col">Evidence</th>
            </tr></thead>
            <tbody><tr v-for="snapshot in view.pnl" :key="snapshot.snapshot_id">
              <th scope="row" class="event-context">
                <span>Snapshot {{ snapshot.snapshot_id }}: {{ snapshot.event_type === 'fill' ? `Fill ${snapshot.fill_id}` : 'Completed candle' }}</span>
                <span v-if="snapshot.candle_timestamp_utc">{{ snapshot.interval }} candle {{ snapshot.candle_timestamp_utc }}</span>
                <span>{{ snapshot.valuation_source }}<br>{{ snapshot.valuation_time_utc }}</span>
              </th>
              <td>{{ displayAmount(snapshot, 'cash') }}</td><td>{{ snapshot.position_quantity }}</td>
              <td>{{ exactAmount(snapshot.average_cost) }}</td><td>{{ displayAmount(snapshot, 'market_value') }}</td>
              <td>{{ displayAmount(snapshot, 'realized_pnl') }}</td><td>{{ displayAmount(snapshot, 'unrealized_pnl') }}</td>
              <td>{{ displayAmount(snapshot, 'equity') }}</td><td>{{ displayAmount(snapshot, 'total_pnl') }}</td>
              <td class="event-context"><details><summary>Valuation evidence</summary><dl>
                <div><dt>Event identity</dt><dd>{{ snapshot.event_key }}</dd></div>
                <div><dt>Account / context</dt><dd>{{ snapshot.account_id }} / {{ snapshot.context_id ?? 'Unavailable' }}</dd></div>
                <div><dt>Source / data mode</dt><dd>{{ snapshot.source ?? snapshot.valuation_source }} / {{ snapshot.data_mode ?? 'Unavailable' }}</dd></div>
                <div><dt>Revealed observation</dt><dd>{{ snapshot.observed_prefix_id ?? 'Unavailable' }}</dd></div>
                <div><dt>Evaluated UTC</dt><dd>{{ snapshot.evaluation_time_utc }}</dd></div>
                <div><dt>Valuation price USD</dt><dd>{{ displayAmount(snapshot, 'valuation_price') }}</dd></div>
                <div><dt>Completion</dt><dd>{{ snapshot.candle_is_complete === 1 || snapshot.candle_is_complete === true ? 'Completed' : 'Not a completed-candle event' }}</dd></div>
                <div><dt>Candle fingerprint</dt><dd>{{ snapshot.candle_fingerprint ?? 'Not applicable' }}</dd></div>
                <div><dt>Position version</dt><dd>{{ snapshot.position_version }}</dd></div>
              </dl></details></td>
            </tr></tbody>
          </table>
        </div>
        <button v-if="view.pnlCursor" type="button" :disabled="view.pnlReading" @click="requests.moreHistory('pnl')">Load more simulated P&amp;L snapshots</button>
      </section>
      <h4>Simulated order history</h4>
      <p v-if="!view.orders.length">No simulated orders yet.</p>
      <div v-else class="history-table" tabindex="0" aria-label="Scrollable simulated order history">
        <table aria-label="Simulated order history">
          <thead><tr>
            <th scope="col">Order ID</th><th scope="col">Request ID</th><th scope="col">Action</th>
            <th scope="col">Quantity</th><th scope="col">Status</th><th scope="col">Reason</th>
            <th scope="col">Submitted UTC</th><th scope="col">Resolved UTC</th>
          </tr></thead>
          <tbody><tr v-for="order in view.orders" :key="order.order_id">
            <th scope="row">{{ order.order_id }}</th><td>{{ order.request_id }}</td><td>{{ order.action }}</td>
            <td>{{ order.requested_quantity }}</td><td>{{ order.status }}</td>
            <td :title="order.rejection_code ? paperReason(order.rejection_code) : null">{{ order.rejection_code ?? 'None' }}</td>
            <td>{{ order.submitted_at_utc }}</td><td>{{ order.resolved_at_utc ?? 'Unavailable' }}</td>
          </tr></tbody>
        </table>
      </div>
      <button v-if="view.orderCursor" type="button" @click="requests.moreHistory('orders')">Load more simulated orders</button>
      <h4>Simulated fill history</h4>
      <p v-if="!view.fills.length">No simulated fills yet.</p>
      <div v-else class="history-table" tabindex="0" aria-label="Scrollable simulated fill history">
        <table aria-label="Simulated fill history">
          <thead><tr>
            <th scope="col">Fill ID</th><th scope="col">Order ID</th><th scope="col">Observation ID</th>
            <th scope="col">Side</th><th scope="col">Quantity</th><th scope="col">Price USD</th><th scope="col">Fees USD</th>
            <th scope="col">Source UTC</th><th scope="col">Receipt UTC</th><th scope="col">Executed UTC</th>
          </tr></thead>
          <tbody><tr v-for="fill in view.fills" :key="fill.fill_id">
            <th scope="row">{{ fill.fill_id }}</th><td>{{ fill.order_id }}</td><td>{{ fill.observation_id }}</td>
            <td>{{ fill.side }}</td><td>{{ fill.quantity }}</td><td>{{ fill.price_display ?? fill.price_dec }}</td>
            <td>{{ fill.fees_display ?? fill.fees_dec }}</td><td>{{ fill.source_time_utc }}</td>
            <td>{{ fill.receipt_time_utc }}</td><td>{{ fill.executed_at_utc }}</td>
          </tr></tbody>
        </table>
      </div>
      <button v-if="view.fillCursor" type="button" @click="requests.moreHistory('fills')">Load more simulated fills</button>
    </template>
  </section>
</template>

<style scoped>
.paper-account {
  margin: 1rem 0;
}

form,
.actions,
dl {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.8rem 1rem;
}

label {
  display: block;
  margin-bottom: 0.35rem;
  font-weight: 600;
}

input,
select {
  max-width: 100%;
  padding: 0.4rem;
  font: inherit;
}

#paper-quantity {
  width: 6rem;
}

.selection,
.actions {
  margin: 1rem 0;
}

dd {
  margin: 0;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.field-error {
  color: #9b2730;
  max-width: 19rem;
}

.history-table {
  overflow-x: auto;
}

.pnl {
  margin: 1.4rem 0;
}

.pnl-table th,
.pnl-table td {
  white-space: normal;
  vertical-align: top;
}

.pnl-table .event-context {
  min-width: 10rem;
  max-width: 15rem;
  overflow-wrap: anywhere;
}

.event-context > span {
  display: block;
  margin-bottom: 0.3rem;
}

summary {
  cursor: pointer;
}

table {
  border-collapse: collapse;
  font-size: 0.8rem;
}

th,
td {
  text-align: left;
  padding: 0.5rem;
  border-bottom: 1px solid #d6e5e1;
  white-space: nowrap;
}

.screen-reader {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
</style>
