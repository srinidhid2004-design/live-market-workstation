<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { CandlestickSeries, createChart, createSeriesMarkers, LineSeries, LineStyle } from 'lightweight-charts'
import {
  backtestCurvePoints, backtestDatasetEvidence, backtestDisplay, backtestExact, backtestLabel, backtestMarketChart, backtestPages, createBacktestRequests,
  defaultBacktestSettings, initialBacktestView, validateBacktestSettings,
} from '../backtestView.js'
import { indicatorColors } from '../indicatorView.js'

const view = ref(initialBacktestView())
const draft = ref({ ...defaultBacktestSettings })
const errors = ref({})
const chartHost = ref(null)
const chartNotice = ref('')
const historicalChartHost = ref(null)
const historicalChartNotice = ref('')
const client = createBacktestRequests({ receive: state => { view.value = state } })
let active = true
let chart
let series
let drawdownSeries
let equityObserver
let historicalChart
let candleSeries
let shortSeries
let longSeries
let crossoverMarkers
let historicalObserver
let historicalChartElement
const summary = computed(() => view.value.run?.summary)
const counts = computed(() => view.value.run?.counts ?? {})
const titles = { candles: 'Saved immutable candlesticks', equity: 'Simulated backtest equity and drawdown', decisions: 'Simulated backtest decisions', orders: 'Simulated backtest orders', fills: 'Simulated backtest fills' }
const amount = key => backtestDisplay(summary.value?.display?.[key])
const rowAmount = (row, key) => backtestDisplay(row.display?.[key] ?? row[`${key}_dec`])
const settings = computed(() => view.value.run?.settings)
const datasetEvidence = computed(() => backtestDatasetEvidence(view.value.dataset))
const visibleCrossoverCounts = ref({ up: 0, down: 0 })
const inputLabels = { short_window: 'Short SMA window', long_window: 'Long SMA window', initial_cash: 'Starting cash (USD)', entry_quantity: 'Entry quantity (whole shares)' }
const statuses = { running: 'Running', completed: 'Completed', failed: 'Failed' }

watch(draft, () => { errors.value = {}; client.settingsChanged() }, { deep: true, flush: 'sync' })

async function run() {
  const validation = validateBacktestSettings(draft.value)
  errors.value = validation.errors
  if (validation.valid) await client.run(draft.value)
}

async function drawEquity() {
  const runId = view.value.run?.run_id
  await nextTick()
  if (!active || view.value.run?.run_id !== runId || !chartHost.value) return
  try {
    const points = backtestCurvePoints(view.value.pages.equity)
    if (!points.equity.length) { series?.setData([]); drawdownSeries?.setData([]); chartNotice.value = ''; return }
    if (!chart) {
      chart = createChart(chartHost.value, { width: chartHost.value.clientWidth || 800, height: 350,
        layout: { background: { color: '#ffffff' }, textColor: '#142d30' },
        timeScale: { timeVisible: true, secondsVisible: false } })
      series = chart.addSeries(LineSeries, { color: '#14595b', lineWidth: 3, priceFormat: { type: 'price', precision: 2, minMove: 0.01 } })
      drawdownSeries = chart.addSeries(LineSeries, { color: '#884422', lineWidth: 2, lineStyle: LineStyle.Dashed,
        priceFormat: { type: 'percent', precision: 6, minMove: 0.000001 } }, 1)
      equityObserver = new ResizeObserver(entries => { if (chart && entries[0]) chart.applyOptions({ width: entries[0].contentRect.width }) })
      equityObserver.observe(chartHost.value)
    }
    series.setData(points.equity)
    drawdownSeries.setData(points.drawdown)
    chart.timeScale().fitContent()
    chartNotice.value = ''
  } catch {
    chartNotice.value = 'The equity/drawdown curves are unavailable. The equivalent equity/drawdown table remains readable.'
  }
}

function destroyHistoricalChart() {
  historicalObserver?.disconnect()
  historicalObserver = undefined
  historicalChart?.remove()
  historicalChart = undefined
  historicalChartElement = undefined
  candleSeries = undefined
  shortSeries = undefined
  longSeries = undefined
  crossoverMarkers = undefined
  visibleCrossoverCounts.value = { up: 0, down: 0 }
}

async function drawHistoricalPrices() {
  const runId = view.value.run?.run_id
  await nextTick()
  if (!active || view.value.run?.run_id !== runId) return
  const host = historicalChartHost.value
  if (!datasetEvidence.value.historical || !host) {
    destroyHistoricalChart()
    historicalChartNotice.value = ''
    return
  }
  try {
    const data = backtestMarketChart(view.value.pages.candles, view.value.pages.decisions)
    if (!data.price.length) {
      destroyHistoricalChart()
      historicalChartNotice.value = ''
      return
    }
    if (historicalChart && historicalChartElement !== host) destroyHistoricalChart()
    if (!historicalChart) {
      historicalChart = createChart(host, { width: host.clientWidth || 800, height: 390,
        layout: { attributionLogo: false, background: { color: '#ffffff' }, textColor: '#142d30' },
        grid: { vertLines: { color: '#eaf1ef' }, horzLines: { color: '#eaf1ef' } },
        timeScale: { timeVisible: true, secondsVisible: false } })
      candleSeries = historicalChart.addSeries(CandlestickSeries, { upColor: '#167561', downColor: '#a23c3c',
        wickUpColor: '#167561', wickDownColor: '#a23c3c', borderVisible: false, priceLineVisible: false })
      shortSeries = historicalChart.addSeries(LineSeries, { color: indicatorColors.short, lineWidth: 2, priceLineVisible: false, lastValueVisible: false })
      longSeries = historicalChart.addSeries(LineSeries, { color: indicatorColors.long, lineWidth: 2, priceLineVisible: false, lastValueVisible: false })
      crossoverMarkers = createSeriesMarkers(candleSeries, [])
      historicalObserver = new ResizeObserver(entries => { if (historicalChart && entries[0]) historicalChart.applyOptions({ width: entries[0].contentRect.width }) })
      historicalObserver.observe(host)
      historicalChartElement = host
    }
    candleSeries.setData(data.price)
    shortSeries.setData(data.short)
    longSeries.setData(data.long)
    crossoverMarkers.setMarkers(data.markers)
    historicalChart.timeScale().fitContent()
    visibleCrossoverCounts.value = data.markers.reduce((counts, marker) => ({ ...counts,
      [marker.shape === 'arrowUp' ? 'up' : 'down']: counts[marker.shape === 'arrowUp' ? 'up' : 'down'] + 1 }), { up: 0, down: 0 })
    historicalChartNotice.value = ''
  } catch {
    destroyHistoricalChart()
    historicalChartNotice.value = 'The saved historical price/SMA chart is unavailable. Exact saved candles and decisions remain readable through their bounded evidence pages.'
  }
}

watch(() => [view.value.run?.run_id, view.value.pages.equity], drawEquity, { deep: true })
watch(() => [view.value.run?.run_id, view.value.pages.candles, view.value.pages.decisions], drawHistoricalPrices, { deep: true })
onMounted(() => client.loadDatasets())
onBeforeUnmount(() => {
  active = false
  client.dispose()
  equityObserver?.disconnect()
  chart?.remove()
  destroyHistoricalChart()
})
</script>

<template>
  <section id="backtest-workstation" aria-labelledby="backtest-heading" class="backtest-workstation">
    <h2 id="backtest-heading">{{ backtestLabel }}</h2>
    <p>Long-only AAPL, whole shares, zero fees and zero slippage. Every account, order, fill and result here is simulated.</p>
    <p>Historical simulated results are not financial advice and do not establish future profitability.</p>
    <p v-if="view.dataset && !datasetEvidence.historical">Constructed data does not demonstrate actual historical Yahoo performance.</p>
    <p v-if="datasetEvidence.injectedFixture">Injected provider fixture - not an actual Yahoo receipt.</p>
    <p role="status" aria-atomic="true">{{ view.notice }}</p>
    <p v-if="view.available === false">Backtest storage is unavailable.</p>
    <div class="selection-controls">
      <label for="backtest-dataset">Saved immutable dataset</label>
      <select id="backtest-dataset" :value="view.dataset?.dataset_id ?? ''" @change="client.selectDataset($event.target.value)">
        <option value="">Choose a saved dataset</option>
        <option v-for="dataset in view.datasets" :key="dataset.dataset_id" :value="dataset.dataset_id">
          {{ backtestDatasetEvidence(dataset).origin }} - {{ dataset.source_name }} - {{ dataset.symbol }} {{ dataset.interval }} - {{ dataset.candle_count }} candles - dataset {{ dataset.dataset_id }}
        </option>
      </select>
      <button type="button" :disabled="view.listing" @click="client.loadDatasets()">Reload saved datasets</button>
      <button v-if="view.datasetCursor" type="button" :disabled="view.listing" @click="client.loadDatasets(true)">Load more datasets</button>
    </div>
    <dl v-if="view.dataset" aria-label="Immutable backtest dataset" class="evidence-grid">
      <div><dt>Dataset ID</dt><dd>{{ view.dataset.dataset_id }}</dd></div>
      <div><dt>Origin</dt><dd>{{ datasetEvidence.origin }}</dd></div>
      <div><dt>Data state</dt><dd>{{ datasetEvidence.state }}</dd></div>
      <div><dt>Source</dt><dd>{{ view.dataset.source_name }}</dd></div>
      <div><dt>Symbol / interval</dt><dd>{{ view.dataset.symbol }} / {{ view.dataset.interval }}</dd></div>
      <div><dt>Candle count</dt><dd>{{ view.dataset.candle_count }}</dd></div>
      <div><dt>Requested start UTC</dt><dd>{{ view.dataset.requested_start_utc }}</dd></div>
      <div><dt>Requested end UTC</dt><dd>{{ view.dataset.requested_end_utc }}</dd></div>
      <div><dt>Actual start UTC</dt><dd>{{ view.dataset.actual_start_utc }}</dd></div>
      <div><dt>Actual end UTC</dt><dd>{{ view.dataset.actual_end_utc }}</dd></div>
      <div><dt>First candle UTC</dt><dd>{{ view.dataset.first_candle_utc }}</dd></div>
      <div><dt>Last candle UTC</dt><dd>{{ view.dataset.last_candle_utc }}</dd></div>
      <div><dt>Adjustment</dt><dd>{{ view.dataset.adjustment }}</dd></div>
      <div><dt>Source / normalized timezone</dt><dd>{{ view.dataset.source_timezone }} / {{ view.dataset.normalized_timezone }}</dd></div>
      <div v-if="datasetEvidence.historical"><dt>Retrieved UTC</dt><dd>{{ backtestDisplay(view.dataset.retrieved_at_utc) }}</dd></div>
      <div><dt>Imported UTC</dt><dd>{{ view.dataset.imported_at_utc }}</dd></div>
      <template v-if="datasetEvidence.historical">
        <div><dt>yfinance version</dt><dd>{{ datasetEvidence.libraryVersion }}</dd></div>
        <div><dt>Corporate-action fields</dt><dd>{{ datasetEvidence.corporateActionFields }}</dd></div>
        <div><dt>Corporate-action records</dt><dd>{{ datasetEvidence.corporateActionCount }}</dd></div>
        <div class="wide"><dt>Corporate-action policy</dt><dd>{{ datasetEvidence.corporateActionPolicy }}</dd></div>
        <div class="wide"><dt>Missing-bar policy</dt><dd>{{ datasetEvidence.missingBarPolicy }}</dd></div>
        <div><dt>Missing sessions</dt><dd>{{ datasetEvidence.missingSessions }}</dd></div>
        <div class="wide"><dt>Volume policy</dt><dd>{{ datasetEvidence.volumePolicy }}</dd></div>
        <div class="wide"><dt>Snapshot limitation</dt><dd>{{ datasetEvidence.snapshotLimitation }}</dd></div>
      </template>
      <div class="wide"><dt>Content fingerprint</dt><dd>{{ view.dataset.content_hash }}</dd></div>
      <div class="wide"><dt>Provenance fingerprint</dt><dd>{{ view.dataset.provenance_hash }}</dd></div>
    </dl>
    <p v-if="datasetEvidence.historical">Unadjusted prices may contain corporate-action jumps. Simulated returns exclude dividends, fees, slippage, spread, latency, liquidity limits, taxes and market impact.</p>
    <details v-if="view.dataset"><summary>Saved dataset provenance metadata</summary><pre>{{ JSON.stringify(view.dataset.metadata ?? {}, null, 2) }}</pre></details>
    <form novalidate @submit.prevent="run">
      <fieldset>
        <legend>Simulated SMA strategy settings</legend>
        <div class="settings-grid">
          <div v-for="(label, key) in inputLabels" :key="key">
            <label :for="`backtest-${key}`">{{ label }}</label>
            <input :id="`backtest-${key}`" v-model="draft[key]" :inputmode="key === 'initial_cash' ? 'decimal' : 'numeric'" :aria-invalid="!!errors[key]" :aria-describedby="errors[key] ? `backtest-${key}-error` : undefined">
            <p v-if="errors[key]" :id="`backtest-${key}-error`" class="field-error">{{ errors[key] }}</p>
          </div>
        </div>
        <p>Fee: 0 USD. Slippage: 0 USD. A signal can fill only at an eligible later candle's open; no final liquidation is forced.</p>
        <button type="submit" :disabled="view.writing || view.reading || view.available === false || !!view.unresolved">Run backtest</button>
      </fieldset>
    </form>
    <div v-if="view.unresolved" class="outcome-controls">
      <p>The original request ID and settings are preserved.</p>
      <button type="button" :disabled="view.reading || view.writing" @click="client.lookupOutcome()">Check original run result</button>
      <button type="button" :disabled="view.reading || view.writing || !view.unresolved.checked" @click="client.retryOriginal()">Retry original run</button>
    </div>
    <div v-if="view.dataset" class="selection-controls">
      <label for="backtest-run">Saved simulated run</label>
      <select id="backtest-run" :value="view.selectedRunId" @change="client.selectRun($event.target.value)">
        <option value="">Choose a saved run</option>
        <option v-for="saved in view.runs" :key="saved.run_id" :value="saved.run_id">Run {{ saved.run_id }} — SMA {{ saved.settings.short_window }}/{{ saved.settings.long_window }} — {{ statuses[saved.status] }}</option>
      </select>
      <button type="button" @click="client.loadRuns()">Reload saved runs</button>
      <button v-if="view.selectedRunId" type="button" :disabled="view.reading || view.writing" @click="client.selectRun(view.selectedRunId)">Refresh selected run</button>
      <button v-if="view.runCursor" type="button" @click="client.loadRuns(true)">Load more saved runs</button>
    </div>
    <template v-if="view.run">
      <h3>Saved simulated run {{ view.run.run_id }} — {{ statuses[view.run.status] }}</h3>
      <p v-if="view.run.status === 'failed'">Failure code: {{ view.run.failure_code }}. Terminal financial metrics are unavailable.</p>
      <dl aria-label="Saved simulated run settings" class="evidence-grid">
        <div><dt>Run ID</dt><dd>{{ view.run.run_id }}</dd></div>
        <div><dt>Original request ID</dt><dd>{{ view.run.request_id }}</dd></div>
        <div><dt>SMA windows</dt><dd>{{ settings.short_window }} / {{ settings.long_window }}</dd></div>
        <div><dt>Initial cash (USD)</dt><dd>{{ settings.initial_cash_dec ?? settings.initial_cash }}</dd></div>
        <div><dt>Entry quantity</dt><dd>{{ settings.entry_quantity }}</dd></div>
        <div><dt>Engine version</dt><dd>{{ view.run.engine_version }}</dd></div>
        <div><dt>Created UTC</dt><dd>{{ view.run.created_at_utc }}</dd></div>
        <div><dt>Finished UTC</dt><dd>{{ backtestDisplay(view.run.finished_at_utc) }}</dd></div>
        <div><dt>Assumptions</dt><dd>Zero fees; zero slippage</dd></div>
      </dl>
      <dl v-if="summary" aria-label="Simulated backtest result" class="evidence-grid result-grid">
        <div><dt>Final cash (USD)</dt><dd>{{ amount('final_cash') }}</dd></div>
        <div><dt>Open shares</dt><dd>{{ summary.final_quantity }}</dd></div>
        <div><dt>Average cost (USD)</dt><dd>{{ amount('final_average_cost') }}</dd></div>
        <div><dt>Realized P&amp;L (USD)</dt><dd>{{ amount('realized_pnl') }}</dd></div>
        <div><dt>Unrealized P&amp;L (USD)</dt><dd>{{ amount('unrealized_pnl') }}</dd></div>
        <div><dt>Total P&amp;L (USD)</dt><dd>{{ amount('total_pnl') }}</dd></div>
        <div><dt>Final equity (USD)</dt><dd>{{ amount('final_equity') }}</dd></div>
        <div><dt>Absolute return (USD)</dt><dd>{{ amount('absolute_return') }}</dd></div>
        <div><dt>Percentage return</dt><dd>{{ amount('percentage_return') }}</dd></div>
        <div><dt>Maximum drawdown</dt><dd>{{ amount('maximum_drawdown') }}</dd></div>
        <div><dt>Orders</dt><dd>{{ backtestDisplay(counts.orders) }}</dd></div>
        <div><dt>Filled orders</dt><dd>{{ backtestDisplay(counts.filled_orders) }}</dd></div>
        <div><dt>Fills</dt><dd>{{ backtestDisplay(counts.fills) }}</dd></div>
        <div><dt>Unfilled orders</dt><dd>{{ backtestDisplay(counts.unfilled_orders) }}</dd></div>
      </dl>
      <p v-if="summary?.final_quantity > 0">The final simulated position remains open and is valued at the final completed close.</p>
      <p v-else-if="summary">The final simulated position is flat.</p>
      <p v-if="counts.unfilled_orders">Final order remains unfilled: <strong>no_next_candle</strong>. No final close fill or forced liquidation was created.</p>
      <p v-if="view.run.status === 'completed' && !counts.orders">No strategy orders were created. Warm-up or hold/wait decisions remain in the decision history.</p>
      <p v-if="view.run.dataset.candle_count < settings.long_window">Insufficient history for the long SMA: {{ view.run.dataset.candle_count }} completed candles are available; {{ settings.long_window }} are required. Warm-up decisions remain recorded.</p>
      <figure v-if="datasetEvidence.historical && view.pages.candles.length" class="historical-chart-evidence">
        <figcaption><strong>Saved AAPL price, SMA and crossover evidence.</strong> Candles are immutable saved Yahoo daily OHLC; SMA lines and markers are the saved simulated run decisions.</figcaption>
        <div class="source-labels" aria-label="Historical chart source and mode">
          <strong>{{ datasetEvidence.origin }}</strong><strong>{{ datasetEvidence.state }}</strong>
        </div>
        <div class="chart-legend" aria-label="Historical chart legend">
          <span><i class="legend-swatch short-sma"></i>SMA {{ settings.short_window }}</span>
          <span><i class="legend-swatch long-sma"></i>SMA {{ settings.long_window }}</span>
          <span>▲ Upward crossover</span><span>▼ Downward crossover</span>
        </div>
        <p class="no-lookahead-label"><strong>Completed candles only.</strong> A crossover signal can fill only at a later candle's open — never on the signal candle or from future information.</p>
        <p>Visible crossover markers: {{ visibleCrossoverCounts.up }} upward / {{ visibleCrossoverCounts.down }} downward.</p>
        <div ref="historicalChartHost" class="historical-price-chart" aria-hidden="true"></div>
      </figure>
      <p v-if="datasetEvidence.historical && historicalChartNotice">{{ historicalChartNotice }}</p>
      <p>Showing {{ view.pages.candles.length }} of {{ backtestDisplay(view.run.dataset.candle_count) }} saved immutable candles. History is loaded in bounded pages.</p>
      <figure v-show="view.pages.equity.length">
        <figcaption>Simulated close-equity and drawdown curves. Top pane: equity in USD, solid line. Bottom pane: drawdown in percent, dashed line. Equivalent values appear in the equity and drawdown table below.</figcaption>
        <div ref="chartHost" class="equity-chart" aria-hidden="true"></div>
      </figure>
      <p v-if="chartNotice">{{ chartNotice }}</p>
      <p>Showing {{ view.pages.equity.length }} of {{ backtestDisplay(counts.equity_points) }} saved equity points. History is loaded in bounded pages.</p>
      <div class="table-scroll" role="region" aria-label="Simulated equity table" tabindex="0">
        <table :aria-label="titles.equity">
          <caption>{{ titles.equity }}</caption>
          <thead><tr><th scope="col">Candle</th><th scope="col">Valuation UTC</th><th scope="col">Cash USD</th><th scope="col">Shares</th><th scope="col">Equity USD</th><th scope="col">Peak USD</th><th scope="col">Drawdown</th></tr></thead>
          <tbody><tr v-for="row in view.pages.equity" :key="row.candle_index"><th scope="row">{{ row.candle_index }}</th><td>{{ row.valuation_time_utc }}</td><td>{{ rowAmount(row, 'cash') }}</td><td>{{ row.quantity }}</td><td>{{ rowAmount(row, 'equity') }}</td><td>{{ rowAmount(row, 'peak_equity') }}</td><td>{{ row.display?.drawdown ?? backtestExact(row, 'drawdown') }}</td></tr></tbody>
        </table>
      </div>
      <details open>
        <summary>Simulated backtest order history</summary>
        <div class="table-scroll" role="region" aria-label="Simulated order table" tabindex="0"><table :aria-label="titles.orders">
          <caption>{{ titles.orders }}</caption>
          <thead><tr><th scope="col">Order</th><th scope="col">Action</th><th scope="col">Quantity</th><th scope="col">After candle</th><th scope="col">Signal UTC</th><th scope="col">Status</th><th scope="col">Reason</th></tr></thead>
          <tbody><tr v-for="row in view.pages.orders" :key="row.order_id"><th scope="row">{{ row.order_id }}</th><td>{{ row.action }}</td><td>{{ row.requested_quantity }}</td><td>{{ row.submitted_after_candle_index }}</td><td>{{ row.signal_time_utc }}</td><td>{{ row.status }}</td><td>{{ row.reason_code ?? 'None' }}</td></tr></tbody>
        </table></div><p v-if="!view.pages.orders.length && !view.pageBusy.orders">No strategy orders.</p>
      </details>
      <details>
        <summary>Simulated backtest decision history</summary>
        <div class="table-scroll" role="region" aria-label="Simulated decision table" tabindex="0"><table :aria-label="titles.decisions">
          <caption>{{ titles.decisions }}</caption>
          <thead><tr><th scope="col">Candle</th><th scope="col">Prefix</th><th scope="col">Short SMA</th><th scope="col">Long SMA</th><th scope="col">Side</th><th scope="col">Signal</th><th scope="col">Action</th><th scope="col">Reason</th></tr></thead>
          <tbody><tr v-for="row in view.pages.decisions" :key="row.decision_id"><th scope="row">{{ row.candle_index }}</th><td>{{ row.information_prefix_index }}</td><td>{{ row.display?.short_sma ?? backtestExact(row, 'short_sma') }}</td><td>{{ row.display?.long_sma ?? backtestExact(row, 'long_sma') }}</td><td>{{ row.current_side ?? 'Unset' }}</td><td>{{ row.signal }}</td><td>{{ row.action }}</td><td>{{ row.reason_code }}</td></tr></tbody>
        </table></div>
      </details>
      <details>
        <summary>Simulated backtest fill history</summary>
        <div class="table-scroll" role="region" aria-label="Simulated fill table" tabindex="0"><table :aria-label="titles.fills">
          <caption>{{ titles.fills }}</caption>
          <thead><tr><th scope="col">Fill</th><th scope="col">Order</th><th scope="col">Side</th><th scope="col">Shares</th><th scope="col">Price USD</th><th scope="col">Signal UTC</th><th scope="col">Execution UTC</th><th scope="col">Availability UTC</th></tr></thead>
          <tbody><tr v-for="row in view.pages.fills" :key="row.fill_id"><th scope="row">{{ row.fill_id }}</th><td>{{ row.order_id }}</td><td>{{ row.side }}</td><td>{{ row.quantity }}</td><td>{{ row.price_dec }}</td><td>{{ row.signal_time_utc }}</td><td>{{ row.execution_time_utc }}</td><td>{{ row.execution_observed_at_utc }}</td></tr></tbody>
        </table></div><p v-if="!view.pages.fills.length && !view.pageBusy.fills">No strategy fills.</p>
      </details>
      <div v-for="kind in backtestPages" :key="kind" class="history-controls">
        <p v-if="view.pageNotices[kind]">{{ titles[kind] }}: {{ view.pageNotices[kind] }}</p>
        <button v-if="view.pageNotices[kind]" type="button" :disabled="view.pageBusy[kind]" @click="client.loadPage(kind)">Reload {{ titles[kind].toLowerCase() }}</button>
        <button v-if="view.cursors[kind]" type="button" :disabled="view.pageBusy[kind]" @click="client.loadPage(kind, true)">Load more {{ titles[kind].toLowerCase() }}</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.backtest-workstation { margin-block: 1.5rem; padding: 1.25rem; border: 2px solid #14595b; border-radius: 0.4rem; background: white; }
.selection-controls, .outcome-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 0.7rem; margin-block: 1rem; }
.settings-grid, .evidence-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); gap: 0.75rem; }
.settings-grid label { display: block; }
input, select { box-sizing: border-box; max-width: 100%; padding: 0.5rem; font: inherit; }
fieldset { border: 1px solid #6f9392; margin-block: 1rem; }
dd { margin: 0.2rem 0 0; overflow-wrap: anywhere; font-weight: 600; }
.wide { grid-column: 1 / -1; }
.result-grid { padding: 1rem; background: #eff6f5; }
.field-error { color: #8c2424; }
.table-scroll { overflow-x: auto; margin-block: 0.75rem; }
table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
th, td { text-align: left; vertical-align: top; padding: 0.5rem; border-bottom: 1px solid #d3e2e1; }
caption { text-align: left; font-weight: 700; padding-block: 0.5rem; }
summary { cursor: pointer; padding-block: 0.6rem; font-weight: 600; }
.equity-chart { height: 350px; width: 100%; }
.historical-price-chart { height: 390px; width: 100%; }
.historical-chart-evidence { padding: 0.85rem; border: 1px solid #b9cfca; background: #fbfdfc; }
.source-labels, .chart-legend { display: flex; flex-wrap: wrap; gap: 0.6rem 1.25rem; margin-block: 0.65rem; }
.source-labels strong { padding: 0.35rem 0.55rem; border-radius: 0.25rem; background: #e2f0ed; }
.no-lookahead-label { padding: 0.55rem; border-left: 0.3rem solid #14595b; background: #eef6f4; }
.chart-legend span { display: inline-flex; align-items: center; gap: 0.35rem; }
.legend-swatch { display: inline-block; width: 1.5rem; height: 0.2rem; }
.short-sma { background: #7258b3; }
.long-sma { background: #b45612; }
figure { margin: 1rem 0; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; }
.history-controls { margin-block: 0.5rem; }
</style>
