<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { CandlestickSeries, createChart, createSeriesMarkers, HistogramSeries, LineSeries } from 'lightweight-charts'
import {
  createIndicatorRequests, defaultWindows, indicatorChartData, indicatorColors, indicatorValue, validateWindows,
} from '../indicatorView.js'
import { intervals, symbol, useMarketFeed } from '../marketFeed.js'
import { useReplayFeed } from '../replayFeed.js'
import { configurationColor, configuredSeriesPoints } from '../configurationView.js'
import { captureRenderedChart } from '../aiAssistantView.js'
import AITradingAssistant from './AITradingAssistant.vue'
import ConfiguredIndicators from './ConfiguredIndicators.vue'
import PaperAccount from './PaperAccount.vue'
import ReplayControls from './ReplayControls.vue'

const props = defineProps({ replay: Boolean })
const chartHost = ref(null)
const candles = ref([])
const selected = ref(null)
const savedIndicatorsOpen = ref(false)
const paperAccountOpen = ref(false)
const configuredResults = ref([])
const configuredSeries = new Map()
const shortWindow = ref(String(defaultWindows.short))
const longWindow = ref(String(defaultWindows.long))
const appliedWindows = ref(defaultWindows)
const windowErrors = ref({ short: '', long: '' })
const indicatorResult = ref(null)
const indicatorNotice = ref('Waiting for candle context.')
const indicatorAnnouncement = ref('')
let announcedCrossover = ''
const requests = createIndicatorRequests({
  receive: result => { indicatorResult.value = result },
  status: message => {
    indicatorNotice.value = message
    if (message.includes('unavailable')) indicatorAnnouncement.value = message
  },
})
const replay = props.replay ? useReplayFeed() : null
const {
  interval, historyState, transport, feed, source, snapshot, upsert, retry,
} = replay ?? useMarketFeed()
const upColor = '#087f72'
const downColor = '#b84045'
const volumeFormat = new Intl.NumberFormat('en-US')
const dateFormat = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: 'UTC',
})
let chart
let priceSeries
let volumeSeries
let shortSeries
let longSeries
let crossoverMarkers
const candleContext = ref(null)
let rowsByTime = new Map()

const sourceNames = {
  synthetic_csv: 'Synthetic CSV',
  yahoo_finance: 'Yahoo Finance',
  constructed_test: 'Constructed test data',
}
const dataModes = { synthetic: 'Synthetic', recorded: 'Recorded', constructed: 'Constructed', live: 'Live', replay: 'Replay' }
const transportLabels = { connecting: 'Connecting', connected: 'Connected', disconnected: 'Disconnected' }
const feedLabels = {
  connecting: 'Connecting',
  live: 'Live',
  stale: 'Stale',
  unavailable: 'Unavailable',
  recorded: 'Recorded input',
}
const heading = computed(() => {
  if (replay) return 'Replay'
  if (source.value?.mode === 'synthetic') {
    return interval.value === '1m' ? 'Synthetic one-minute sample' : 'Synthetic sample'
  }
  return 'Market candles'
})
const feedStatus = computed(() => {
  if (replay?.available.value === true) return 'Recorded session — live feed off'
  if (replay?.available.value === false) return 'Replay unavailable with a feed active'
  return transport.value === 'connected' ? feedLabels[feed.value?.feed_status] : 'Unknown'
})
const sourceAge = computed(() => (
  Number.isFinite(feed.value?.age_seconds) ? `${Math.round(feed.value.age_seconds)} s` : 'Unavailable'
))
const volumeUnit = computed(() => (
  source.value?.name === 'synthetic_csv' || source.value?.volumeUnit === 'shares' ? ' shares' : ''
))

function utcLabel(seconds) {
  return `${dateFormat.format(seconds * 1000)} UTC`
}

function inspectFromChart({ time, sourceEvent }) {
  // Layout can reproject the crosshair without a mouse or touch interaction.
  if (!sourceEvent) return
  const candle = rowsByTime.get(time)
  if (candle) selected.value = candle
}

function inspectFromSelect(event) {
  const candle = rowsByTime.get(Number(event.target.value))
  if (!candle) return
  selected.value = candle
  chart.setCrosshairPosition(candle.close, candle.time, priceSeries)
}

function ensureChart() {
  if (chart) return
  chart = createChart(chartHost.value, {
    autoSize: true,
    layout: {
      attributionLogo: false,
      textColor: '#365354',
      panes: { separatorColor: '#d6e5e1', enableResize: false },
    },
    grid: {
      vertLines: { color: '#eaf1ef' },
      horzLines: { color: '#eaf1ef' },
    },
    localization: { timeFormatter: utcLabel },
    timeScale: { timeVisible: true, secondsVisible: false, maxBarSpacing: 96 },
  })
  priceSeries = chart.addSeries(CandlestickSeries, {
    upColor,
    downColor,
    wickUpColor: upColor,
    wickDownColor: downColor,
    borderVisible: false,
    priceLineVisible: false,
  })
  volumeSeries = chart.addSeries(HistogramSeries, {
    color: '#638ca5',
    priceFormat: { type: 'volume' },
    priceLineVisible: false,
  }, 1)
  shortSeries = chart.addSeries(LineSeries, {
    color: indicatorColors.short, lineWidth: 2, priceLineVisible: false,
    lastValueVisible: false,
  })
  longSeries = chart.addSeries(LineSeries, {
    color: indicatorColors.long, lineWidth: 2, priceLineVisible: false,
    lastValueVisible: false,
  })
  crossoverMarkers = createSeriesMarkers(priceSeries, [])
  chart.panes()[0].setStretchFactor(3)
  chart.panes()[1].setStretchFactor(1)
  chart.subscribeCrosshairMove(inspectFromChart)
}

function chartRow({ timestamp, ...values }, metadata) {
  return { timestamp, ...values, time: Date.parse(timestamp) / 1000, metadata }
}

function pricePoint({ time, open, high, low, close }) {
  return { time, open, high, low, close }
}

function volumePoint({ time, volume }) {
  return volume === null ? { time } : { time, value: volume }
}

function setSeries(data) {
  priceSeries.setData(data.map(pricePoint))
  volumeSeries.setData(data.map(volumePoint))
}

watch(snapshot, (history) => {
  candleContext.value = history
  const metadata = new Map(history?.metadata?.map((item) => [item.timestamp, item]))
  const data = history?.candles.map((row) => chartRow(row, metadata.get(row.timestamp))) ?? []
  const hadData = candles.value.length > 0
  rowsByTime = new Map(data.map((row) => [row.time, row]))
  candles.value = data
  selected.value = rowsByTime.get(selected.value?.time) ?? data[0] ?? null
  if (data.length) ensureChart()
  if (chart) {
    setSeries(data)
    if (!hadData && data.length) chart.timeScale().fitContent()
  }
}, { flush: 'sync' })

if (upsert) watch(upsert, (event) => {
  if (!event) return
  candleContext.value = event
  ensureChart()
  const row = chartRow(event.candle, event.metadata)
  const last = candles.value.at(-1)
  rowsByTime.set(row.time, row)
  candles.value = [...rowsByTime.values()].sort((left, right) => left.time - right.time)
  if (selected.value?.time === row.time || !selected.value) selected.value = row
  if (!last || row.time >= last.time) {
    priceSeries.update(pricePoint(row))
    volumeSeries.update(volumePoint(row))
  } else {
    // A late or revised observation may change a bucket before the latest one.
    setSeries(candles.value)
  }
  if (!last) chart.timeScale().fitContent()
}, { flush: 'sync' })

const indicatorContext = computed(() => {
  const context = candleContext.value
  if (!context?.as_of || !source.value?.name) return null
  if (replay && (!feed.value || replay.pending.value)) return null
  const replayFrame = replay ? feed.value : null
  return {
    mode: replay ? 'replay' : 'market', symbol: replayFrame?.symbol ?? symbol,
    interval: interval.value, source: source.value.name, data_mode: source.value.mode,
    as_of: replayFrame?.as_of ?? context.as_of,
    short_window: appliedWindows.value.short, long_window: appliedWindows.value.long,
    candles: candles.value,
    start: replayFrame?.start, end: replayFrame?.end, position: replayFrame?.position,
    observation_id: replayFrame?.observation_id,
    selection_generation: replay?.generation.value,
  }
})

const paperContext = computed(() => indicatorContext.value ? {
  ...indicatorContext.value, observation_id: feed.value?.observation_id ?? null,
} : null)

function refreshIndicators() {
  if (shortWindow.value !== String(appliedWindows.value.short)
    || longWindow.value !== String(appliedWindows.value.long)) {
    requests.retire()
    indicatorNotice.value = 'Apply the window settings to load confirmed values.'
    return
  }
  if (indicatorContext.value) requests.load(indicatorContext.value)
  else {
    requests.retire()
    indicatorNotice.value = 'Waiting for candle context.'
  }
}

function applyWindows() {
  const settings = validateWindows(shortWindow.value, longWindow.value)
  windowErrors.value = settings.errors
  if (!settings.valid) {
    requests.retire()
    indicatorNotice.value = 'Check the SMA window settings.'
    indicatorAnnouncement.value = [settings.errors.short, settings.errors.long].filter(Boolean).join(' ')
    return
  }
  appliedWindows.value = { short: settings.short, long: settings.long }
  indicatorAnnouncement.value = `SMA windows updated to ${settings.short} and ${settings.long}.`
}

watch([indicatorContext, shortWindow, longWindow], refreshIndicators, { flush: 'sync' })
watch(indicatorResult, (result) => {
  if (!chart) return
  const data = indicatorChartData(result)
  shortSeries.setData(data.short)
  longSeries.setData(data.long)
  crossoverMarkers.setMarkers(data.markers)
  const latest = result?.rows.filter(row => row.is_complete).at(-1)
  if (latest && latest.crossover !== 'none') {
    const identity = `${result.source}/${result.data_mode}/${result.short_window}/${result.long_window}/${latest.timestamp}/${latest.crossover}`
    if (identity !== announcedCrossover) {
      announcedCrossover = identity
      indicatorAnnouncement.value = `${evidenceLabel(latest.crossover)} crossover confirmed at ${latest.timestamp}.`
    }
  }
}, { flush: 'sync' })

if (replay) watch(replay.generation, () => { announcedCrossover = '' }, { flush: 'sync' })

const lastConfirmed = computed(() => indicatorResult.value?.rows.filter(row => row.is_complete).at(-1))
const completedCandles = computed(() => candles.value.filter(row => row.metadata?.is_complete).length)
const signalText = computed(() => {
  if (!lastConfirmed.value || lastConfirmed.value.long_sma === null) return 'No confirmed crossover yet.'
  const { crossover, side } = lastConfirmed.value
  if (crossover !== 'none') return `${crossover === 'upward' ? 'Upward' : 'Downward'} crossover at ${lastConfirmed.value.timestamp}`
  return `No crossover at the latest completed candle. Retained side ${side}.`
})

function captureAssistantChart() {
  const confirmed = lastConfirmed.value
  if (!chart || !confirmed || appliedWindows.value.short !== 5 || appliedWindows.value.long !== 20) {
    throw new Error('chart_unavailable')
  }
  return captureRenderedChart(chart, {
    symbol: indicatorContext.value?.symbol ?? symbol,
    interval: interval.value,
    source: source.value?.name ?? 'unavailable',
    data_mode: source.value?.mode ?? 'unavailable',
    cutoff: confirmed.timestamp,
    short_window: 5,
    long_window: 20,
  })
}

function evidenceLabel(value) {
  return value.charAt(0).toUpperCase() + value.slice(1)
}

watch(configuredResults, (results) => {
  if (!chart) return
  const currentKeys = new Set(results.map(result => result.configuration.configuration_key))
  for (const [key, series] of configuredSeries) {
    if (!currentKeys.has(key)) {
      chart.removeSeries(series)
      configuredSeries.delete(key)
    }
  }
  for (const result of results) {
    const key = result.configuration.configuration_key
    let series = configuredSeries.get(key)
    if (!series) {
      series = chart.addSeries(LineSeries, {
        color: result.color ?? configurationColor(key), lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
      })
      configuredSeries.set(key, series)
    }
    series.applyOptions({ color: result.color ?? configurationColor(key) })
    series.setData(configuredSeriesPoints(result))
  }
}, { flush: 'sync' })

onBeforeUnmount(() => {
  requests.retire()
  chart?.remove()
  chart = undefined
})
</script>

<template>
  <section aria-labelledby="history-heading" class="history">
    <h2 id="history-heading">{{ heading }}</h2>
    <ReplayControls v-if="replay" :controls="replay" />
    <div class="timeframe">
      <label for="market-timeframe">Timeframe</label>
      <select id="market-timeframe" v-model="interval" :disabled="!!replay" :aria-describedby="replay ? 'replay-timeframe' : null">
        <option v-for="value in intervals" :key="value" :value="value">{{ value }}</option>
      </select>
      <p v-if="replay" id="replay-timeframe" class="axis-label">Replay uses one-minute candles. Switch back to market candles to change the timeframe.</p>
    </div>
    <dl aria-label="Market feed" class="feed-details" :aria-live="replay ? null : 'polite'">
      <div><dt>Symbol</dt><dd>{{ replay ? (replay.recording.value?.symbol ?? 'Unavailable') : symbol }}</dd></div>
      <div><dt>Interval</dt><dd>{{ interval }}</dd></div>
      <div><dt>Source</dt><dd>{{ sourceNames[source?.name] ?? source?.name ?? 'Unavailable' }}</dd></div>
      <div><dt>Data mode</dt><dd>{{ dataModes[source?.mode] ?? 'Unavailable' }}</dd></div>
      <div><dt>Feed status</dt><dd>{{ feedStatus }}</dd></div>
      <div><dt>WebSocket</dt><dd>{{ transportLabels[transport] }}</dd></div>
      <template v-if="replay">
        <div><dt>Selected UTC range</dt><dd>{{ replay.start.value || 'Unavailable' }} to {{ replay.end.value || 'Unavailable' }}</dd></div>
        <div><dt>Playback speed</dt><dd>{{ replay.activeSpeed.value }}×</dd></div>
        <div><dt>Original source time (UTC)</dt><dd>{{ feed?.source_time ?? 'Unavailable' }}</dd></div>
        <div><dt>Original receipt time (UTC)</dt><dd>{{ feed?.receipt_time ?? 'Unavailable' }}</dd></div>
      </template>
      <template v-else>
        <div><dt>Source age</dt><dd>{{ sourceAge }}</dd></div>
        <div><dt>Latest source time (UTC)</dt><dd>{{ feed?.latest_source_time ?? 'Unavailable' }}</dd></div>
        <div><dt>Update source time (UTC)</dt><dd>{{ feed?.source_time ?? 'Unavailable' }}</dd></div>
        <div><dt>Backend receipt time (UTC)</dt><dd>{{ feed?.receipt_time ?? 'Unavailable' }}</dd></div>
      </template>
      <div><dt>Observation ID</dt><dd>{{ feed?.observation_id ?? 'Unavailable' }}</dd></div>
    </dl>
    <button v-if="!replay && transport === 'disconnected'" type="button" @click="retry">Reconnect feed</button>
    <p class="axis-label">Price and volume{{ volumeUnit ? ' (shares)' : '' }} · UTC</p>
    <p v-if="historyState" aria-live="polite">{{ historyState }}</p>
    <div ref="chartHost" class="chart" role="img" aria-label="Candlestick price and volume chart" />

    <section aria-labelledby="sma-heading" class="indicators">
      <h3 id="sma-heading">Confirmed simple moving averages</h3>
      <form aria-label="SMA settings" @submit.prevent="applyWindows">
        <div>
          <label for="short-sma-window">Short SMA window</label>
          <input id="short-sma-window" v-model="shortWindow" type="text" inputmode="numeric"
            :aria-invalid="!!windowErrors.short" aria-describedby="sma-window-help short-window-error">
          <p v-if="windowErrors.short" id="short-window-error" class="field-error">{{ windowErrors.short }}</p>
        </div>
        <div>
          <label for="long-sma-window">Long SMA window</label>
          <input id="long-sma-window" v-model="longWindow" type="text" inputmode="numeric"
            :aria-invalid="!!windowErrors.long" aria-describedby="sma-window-help long-window-error">
          <p v-if="windowErrors.long" id="long-window-error" class="field-error">{{ windowErrors.long }}</p>
        </div>
        <button type="submit">Apply SMA windows</button>
      </form>
      <p id="sma-window-help">Use whole numbers from 1 to 500. The short window must be smaller than the long window.</p>
      <ul aria-label="SMA legend" class="sma-legend">
        <li :style="{ color: indicatorColors.short }">Short SMA ({{ appliedWindows.short }})</li>
        <li :style="{ color: indicatorColors.long }">Long SMA ({{ appliedWindows.long }})</li>
      </ul>
      <div aria-label="SMA status">
        <p v-if="indicatorNotice">{{ indicatorNotice }}</p>
        <p v-else>{{ signalText }}</p>
      </div>
      <p class="screen-reader" aria-live="polite" aria-atomic="true">{{ indicatorAnnouncement }}</p>
      <p>Warm-up needs {{ appliedWindows.short }} completed candles for the short SMA and
        {{ appliedWindows.long }} for the long SMA.
        Available completed candles {{ indicatorResult?.completed_count ?? completedCandles }}.</p>
      <p>Forming candles do not contribute confirmed SMA values or crossover markers. Completed candles with partial coverage are included.</p>
      <div v-if="indicatorResult" class="indicator-evidence" tabindex="0" aria-label="Scrollable confirmed SMA evidence">
        <table aria-label="Confirmed SMA evidence">
          <thead><tr>
            <th scope="col">UTC candle time</th><th scope="col">Completion</th><th scope="col">Coverage</th>
            <th scope="col">Short SMA</th><th scope="col">Long SMA</th>
            <th scope="col">Retained side</th><th scope="col">Crossover</th>
          </tr></thead>
          <tbody><tr v-for="row in indicatorResult.rows" :key="row.timestamp">
            <th scope="row">{{ row.timestamp }}</th>
            <td>{{ row.is_complete ? 'Complete' : 'Forming' }}</td>
            <td>{{ evidenceLabel(row.coverage) }} ({{ row.observed_minutes }}/{{ row.expected_minutes }})</td>
            <td>{{ indicatorValue(row.short_sma) }}</td><td>{{ indicatorValue(row.long_sma) }}</td>
            <td>{{ evidenceLabel(row.side) }}</td><td>{{ evidenceLabel(row.crossover) }}</td>
          </tr></tbody>
        </table>
      </div>
    </section>

    <button type="button" @click="savedIndicatorsOpen = !savedIndicatorsOpen">
      {{ savedIndicatorsOpen ? 'Hide saved indicators' : 'Configure saved indicators' }}
    </button>
    <ConfiguredIndicators v-if="savedIndicatorsOpen" :context="indicatorContext" @values="configuredResults = $event" />

    <button type="button" @click="paperAccountOpen = !paperAccountOpen">
      {{ paperAccountOpen ? 'Hide simulated account' : 'Open simulated account' }}
    </button>
    <PaperAccount v-if="paperAccountOpen" :context="paperContext" />

    <AITradingAssistant :capture-chart="captureAssistantChart" />

    <template v-if="selected">
      <label for="inspect-candle">Inspect candle (UTC)</label>
      <select id="inspect-candle" :value="selected.time" @change="inspectFromSelect">
        <option v-for="candle in candles" :key="candle.time" :value="candle.time">
          {{ utcLabel(candle.time) }}
        </option>
      </select>
      <dl aria-label="Selected candle">
        <div><dt>Open</dt><dd>{{ selected.open }}</dd></div>
        <div><dt>High</dt><dd>{{ selected.high }}</dd></div>
        <div><dt>Low</dt><dd>{{ selected.low }}</dd></div>
        <div><dt>Close</dt><dd>{{ selected.close }}</dd></div>
        <div>
          <dt>Volume</dt>
          <dd>{{ selected.volume === null ? 'Unavailable' : `${volumeFormat.format(selected.volume)}${volumeUnit}` }}</dd>
        </div>
      </dl>
      <dl v-if="selected.metadata" aria-label="Selected candle status">
        <div>
          <dt>Candle status</dt>
          <dd>{{ selected.metadata.is_complete ? 'Complete' : 'Forming' }}</dd>
        </div>
        <div>
          <dt>Coverage</dt>
          <dd>{{ selected.metadata.coverage === 'full' ? 'Full' : 'Partial' }}
            ({{ selected.metadata.observed_minutes }}/{{ selected.metadata.expected_minutes }} minutes)</dd>
        </div>
      </dl>
    </template>

    <footer>
      TradingView Lightweight Charts™ · Copyright (с) 2025 TradingView, Inc.
      <a href="https://www.tradingview.com/">TradingView</a>
    </footer>
  </section>
</template>

<style scoped>
.history {
  margin-top: 2rem;
  padding: clamp(0.85rem, 3vw, 1.5rem);
  border: 1px solid #d6e5e1;
  border-radius: 0.65rem;
  background: #fff;
}

h2 {
  margin: 0;
}

.timeframe {
  margin-top: 1rem;
}

.feed-details {
  font-size: 0.875rem;
}

.axis-label,
footer {
  color: #365354;
  font-size: 0.875rem;
}

.chart {
  height: 21rem;
  margin-bottom: 1rem;
}

label {
  display: block;
  margin-bottom: 0.35rem;
  font-weight: 600;
}

select {
  max-width: 100%;
  padding: 0.4rem;
  border: 1px solid #769491;
  border-radius: 0.3rem;
  font: inherit;
}

.indicators {
  margin: 1rem 0;
}

.indicators form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.8rem;
}

.indicators input {
  width: 5rem;
  padding: 0.4rem;
  font: inherit;
}

.field-error {
  color: #9b2730;
  max-width: 18rem;
}

.sma-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.7rem 2rem;
  font-weight: 600;
}

.indicator-evidence {
  overflow-x: auto;
}

.indicator-evidence table {
  border-collapse: collapse;
  font-size: 0.85rem;
}

.indicator-evidence th,
.indicator-evidence td {
  padding: 0.5rem;
  text-align: left;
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

dl {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem 1.5rem;
}

dd {
  margin: 0;
  font-weight: 600;
}

a {
  color: #14595b;
}
</style>
