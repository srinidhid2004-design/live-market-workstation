<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { canonicalJson, indicatorValue } from '../indicatorView.js'
import {
  chartConfigurationKey, configurationColor, configurationScope, createConfigurationRequests,
  createConfiguredValueRequests, validateConfiguration,
} from '../configurationView.js'

const props = defineProps({ context: { type: Object, default: null } })
const emit = defineEmits(['values'])
const types = ref([])
const storageAvailable = ref(null)
const configurations = ref([])
const values = ref([])
const indicatorType = ref('')
const name = ref('')
const window = ref('5')
const errors = ref({ type: '', name: '', window: '' })
const editing = ref(null)
const pending = ref(false)
const notice = ref('Loading indicator types.')
const valueNotice = ref('')
const announcement = ref('')
const scope = ref(null)
const discovery = new AbortController()
let scopeGeneration = 0
let formGeneration = 0

const manager = createConfigurationRequests({
  receive: result => { configurations.value = result },
  status: message => { notice.value = message }, pending: value => { pending.value = value },
})
const valueRequests = createConfiguredValueRequests({
  receive: result => {
    values.value = result
    emit('values', result.map(item => ({ ...item, color: colorFor(item.configuration) })))
  },
  status: message => { valueNotice.value = message },
})

const descriptor = computed(() => types.value.find(type => type.type === indicatorType.value))
const scopeIdentity = computed(() => props.context ? canonicalJson({
  source: props.context.source, data_mode: props.context.data_mode,
  symbol: props.context.symbol, interval: props.context.interval,
}) : '')
const valueIdentity = computed(() => props.context ? canonicalJson({
  mode: props.context.mode, source: props.context.source, data_mode: props.context.data_mode,
  symbol: props.context.symbol, interval: props.context.interval, as_of: props.context.as_of,
  start: props.context.start ?? null, end: props.context.end ?? null,
  position: props.context.position ?? null, observation_id: props.context.observation_id ?? null,
  selection_generation: props.context.selection_generation ?? null, candles: props.context.candles,
}) : '')

async function selectScope() {
  const generation = ++scopeGeneration
  formGeneration += 1
  manager.retire()
  valueRequests.retire()
  scope.value = null
  cancelEdit()
  if (!props.context || !storageAvailable.value) return
  const context = props.context
  const chartKey = await chartConfigurationKey(context)
  if (generation !== scopeGeneration || !props.context) return
  scope.value = configurationScope(context, chartKey)
  await manager.load(scope.value)
}

watch([scopeIdentity, storageAvailable], selectScope, { flush: 'sync' })
watch([valueIdentity, configurations], () => {
  if (props.context && scope.value && storageAvailable.value) {
    valueRequests.load({ ...props.context, chart_key: scope.value.chart_key }, configurations.value)
  } else valueRequests.retire()
}, { flush: 'sync' })
watch([indicatorType, name, window], () => {
  formGeneration += 1
  manager.retireWrite()
}, { flush: 'sync' })

function cancelEdit() {
  editing.value = null
  name.value = ''
  errors.value = { type: '', name: '', window: '' }
}

function chooseType() {
  window.value = String(descriptor.value?.settings?.window?.default ?? 5)
  errors.value.type = ''
}

function edit(configuration) {
  manager.retireWrite()
  editing.value = configuration
  indicatorType.value = configuration.indicator_type
  name.value = configuration.name
  window.value = String(configuration.settings.window)
  errors.value = { type: '', name: '', window: '' }
}

async function save() {
  const result = validateConfiguration({ type: indicatorType.value, name: name.value, window: window.value }, types.value)
  errors.value = result.errors
  if (!result.valid) {
    announcement.value = Object.values(result.errors).filter(Boolean).join(' ')
    return
  }
  const previous = editing.value
  const generation = formGeneration
  const payload = { name: result.name, settings: result.settings, enabled: previous?.enabled ?? true }
  if (!previous) payload.indicator_type = indicatorType.value
  const saved = await manager.save(payload, previous)
  if (generation !== formGeneration) return
  if (saved) {
    cancelEdit()
    announcement.value = `${result.name} saved.`
  } else if (notice.value) announcement.value = notice.value
}

async function toggle(configuration) {
  const generation = formGeneration
  const saved = await manager.save({
    name: configuration.name, settings: configuration.settings, enabled: !configuration.enabled,
  }, configuration)
  if (generation !== formGeneration) return
  if (saved) {
    announcement.value = `${configuration.name} ${configuration.enabled ? 'disabled' : 'enabled'}.`
  } else if (notice.value) announcement.value = notice.value
}

async function reload() {
  if (scope.value) await manager.load(scope.value)
}

function resultFor(configuration) {
  return values.value.find(result => result.configuration_id === configuration.configuration_id)
}

function typeName(type) {
  return types.value.find(item => item.type === type)?.name ?? type
}

function colorFor(configuration) {
  return configurationColor(configuration.configuration_key, configurations.value.map(item => item.configuration_key))
}

onMounted(async () => {
  try {
    const response = await fetch('/api/indicators/types', {
      cache: 'no-store', signal: AbortSignal.any([discovery.signal, AbortSignal.timeout(5000)]),
    })
    if (!response.ok) throw new Error('Indicator types unavailable.')
    const body = await response.json()
    if (discovery.signal.aborted) return
    if (!Array.isArray(body.types) || typeof body.configuration_storage_available !== 'boolean') {
      throw new Error('Unexpected indicator type response.')
    }
    types.value = body.types
    indicatorType.value = body.types[0]?.type ?? ''
    chooseType()
    notice.value = ''
    storageAvailable.value = body.configuration_storage_available
  } catch {
    if (!discovery.signal.aborted) notice.value = 'Indicator types are unavailable. Reopen saved indicators to try again.'
  }
})

onBeforeUnmount(() => {
  scopeGeneration += 1
  formGeneration += 1
  discovery.abort()
  manager.retire()
  valueRequests.retire()
})
</script>

<template>
  <section aria-labelledby="saved-indicators-heading" class="saved-indicators">
    <h3 id="saved-indicators-heading">Saved indicators</h3>
    <p v-if="storageAvailable === false">Saved indicator storage is unavailable. Start the backend with a separately configured schema-v2 database to save settings.</p>
    <form aria-label="Saved indicator settings" @submit.prevent="save">
      <div>
        <label for="indicator-type">Indicator type</label>
        <select id="indicator-type" v-model="indicatorType" :disabled="!!editing || !types.length" @change="chooseType"
          :aria-invalid="!!errors.type" aria-describedby="indicator-type-error">
          <option v-for="type in types" :key="type.type" :value="type.type">{{ type.name }}</option>
        </select>
        <p v-if="errors.type" id="indicator-type-error" class="field-error">{{ errors.type }}</p>
      </div>
      <div>
        <label for="indicator-name">Indicator name</label>
        <input id="indicator-name" v-model="name" type="text" autocomplete="off"
          :aria-invalid="!!errors.name" aria-describedby="indicator-name-error">
        <p v-if="errors.name" id="indicator-name-error" class="field-error">{{ errors.name }}</p>
      </div>
      <div>
        <label for="indicator-window">Indicator window</label>
        <input id="indicator-window" v-model="window" type="text" inputmode="numeric"
          :aria-invalid="!!errors.window" aria-describedby="indicator-window-help indicator-window-error">
        <p v-if="errors.window" id="indicator-window-error" class="field-error">{{ errors.window }}</p>
      </div>
      <button type="submit" :disabled="!storageAvailable || !scope || pending">{{ editing ? 'Save indicator changes' : 'Save indicator' }}</button>
      <button v-if="editing" type="button" @click="cancelEdit">Cancel indicator edit</button>
    </form>
    <p id="indicator-window-help">Use a whole number from 1 to 500 completed candles. Forming candles have no confirmed value.</p>
    <p v-if="descriptor">{{ descriptor.description }} Units {{ descriptor.units }}.</p>
    <p v-if="notice" aria-label="Saved indicator status">{{ notice }}</p>
    <p v-if="valueNotice">{{ valueNotice }}</p>
    <p class="screen-reader" aria-live="polite" aria-atomic="true">{{ announcement }}</p>
    <button v-if="storageAvailable" type="button" :disabled="pending || !scope" @click="reload">Reload saved indicators</button>
    <p v-if="storageAvailable && !configurations.length && !notice">No saved indicators for this chart context.</p>
    <article v-for="configuration in configurations" :key="configuration.configuration_key"
      :aria-label="configuration.name" class="saved-instance">
      <h4 :style="{ color: colorFor(configuration) }">{{ configuration.name }}</h4>
      <dl>
        <div><dt>Type</dt><dd>{{ typeName(configuration.indicator_type) }}</dd></div>
        <div><dt>Window</dt><dd>{{ configuration.settings.window }}</dd></div>
        <div><dt>Version</dt><dd>{{ configuration.configuration_version }}</dd></div>
        <div><dt>State</dt><dd>{{ configuration.enabled ? 'Enabled' : 'Disabled' }}</dd></div>
        <div><dt>Units</dt><dd>{{ resultFor(configuration)?.units ?? 'price' }}</dd></div>
      </dl>
      <button type="button" :disabled="pending" @click="edit(configuration)">Edit {{ configuration.name }}</button>
      <button type="button" :disabled="pending" @click="toggle(configuration)">{{ configuration.enabled ? 'Disable' : 'Enable' }} {{ configuration.name }}</button>
      <template v-if="configuration.enabled">
        <p>Warm-up requires {{ configuration.settings.window }} completed candles.
          Available {{ resultFor(configuration)?.completed_count ?? 'Unavailable' }}.</p>
        <p v-if="!resultFor(configuration)">Confirmed values are unavailable for the current context.</p>
        <div v-else class="value-table" tabindex="0" :aria-label="`${configuration.name} scrollable values`">
          <table :aria-label="`${configuration.name} indicator values`">
            <thead><tr>
              <th scope="col">UTC candle time</th><th scope="col">Completion</th>
              <th scope="col">Coverage</th><th scope="col">Value</th>
            </tr></thead>
            <tbody><tr v-for="row in resultFor(configuration).rows" :key="row.timestamp">
              <th scope="row">{{ row.timestamp }}</th><td>{{ row.is_complete ? 'Complete' : 'Forming' }}</td>
              <td>{{ row.coverage === 'full' ? 'Full' : 'Partial' }} ({{ row.observed_minutes }}/{{ row.expected_minutes }})</td>
              <td>{{ indicatorValue(row.value) }}</td>
            </tr></tbody>
          </table>
        </div>
      </template>
    </article>
  </section>
</template>

<style scoped>
.saved-indicators {
  margin: 1rem 0;
}

form,
dl {
  display: flex;
  flex-wrap: wrap;
  gap: 0.8rem 1rem;
  align-items: flex-start;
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

#indicator-window {
  width: 5rem;
}

.field-error {
  color: #9b2730;
  max-width: 18rem;
}

.saved-instance {
  margin: 1rem 0;
  padding: 0.8rem 0;
  border-top: 1px solid #d6e5e1;
}

.saved-instance button {
  margin: 0 0.5rem 0.5rem 0;
}

h4 {
  margin: 0.3rem 0;
}

dd {
  margin: 0;
  font-weight: 600;
}

.value-table {
  overflow-x: auto;
}

table {
  border-collapse: collapse;
  font-size: 0.85rem;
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
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
  border: 0;
}
</style>
