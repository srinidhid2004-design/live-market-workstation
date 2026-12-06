<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import {
  createPaperAccountRequests, defaultQuantity, defaultStartingCash, exactAmount, initialPaperAccountView,
  paperReason, paperViewIdentity, simulatedAccountLabel, validateAccountCreation, validateQuantity,
} from '../paperAccountView.js'

const props = defineProps({ context: { type: Object, default: null } })
const view = ref(initialPaperAccountView())
const accountName = ref('')
const startingCash = ref(defaultStartingCash)
const quantity = ref(defaultQuantity)
const errors = ref({ name: '', startingCash: '', quantity: '' })
const announcement = ref('')
let active = true
const requests = createPaperAccountRequests({ receive: state => { view.value = state } })
const viewIdentity = computed(() => paperViewIdentity(props.context))
const cannotOrder = computed(() => !view.value.account?.action_basis || view.value.reading || view.value.writing
  || !!view.value.account?.pending_order || !!view.value.unresolved || view.value.reviewRequired)
const modeNames = { live: 'Live', constructed: 'Constructed', replay: 'Replay' }

watch(viewIdentity, () => requests.load(props.context), { immediate: true, flush: 'sync' })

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
        <option v-for="account in view.accounts" :key="account.account_id" :value="account.account_id">{{ account.name }}</option>
      </select>
      <button v-if="view.accountCursor" type="button" @click="requests.moreAccounts">Load more simulated accounts</button>
    </div>
    <p v-if="view.reading">Refreshing simulated account.</p>
    <p v-if="view.notice" aria-label="Simulated account status">{{ view.notice }}</p>
    <p class="screen-reader" aria-live="polite" aria-atomic="true">{{ announcement }}</p>
    <template v-if="view.account">
      <dl aria-label="Simulated account state">
        <div><dt>Account ID</dt><dd>{{ view.account.account_id }}</dd></div>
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
        <button type="button" :disabled="view.writing" @click="act('hold')">Hold</button>
        <button type="button" :disabled="view.writing" @click="act('wait')">Wait</button>
      </div>
      <p v-if="view.account.pending_order">One simulated order is pending. Its stored quantity is {{ view.account.pending_order.requested_quantity }}. Buy, sell, and close are unavailable until it resolves.</p>
      <div v-if="view.reviewRequired">
        <p>The position changed. Review the refreshed cash, shares, and position version before submitting a new action.</p>
        <button type="button" :disabled="view.reading" @click="requests.acknowledgeReview">Review refreshed position</button>
      </div>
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
