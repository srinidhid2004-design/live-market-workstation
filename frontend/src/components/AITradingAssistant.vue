<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { assistantApi, selectionFromContext, transcriptFromRealtimeEvent } from '../aiAssistantView.js'

const props = defineProps({ captureChart: { type: Function, required: true } })
const provider = ref({ provider_state: 'unavailable', provider: 'openai', models: {} })
const providerChecked = ref(false)
const context = ref(null)
const bot = ref(null)
const pending = ref('')
const notice = ref('Choose an assistant action to check the local provider. No provider call runs on page load.')
const error = ref('')
const question = ref('')
const chat = ref(null)
const preview = ref('')
const vision = ref(null)
const audioState = ref('disconnected')
const microphoneState = ref('off')
const transcript = ref([])
const remoteAudio = ref(null)
let mediaStream
let peerConnection
let audioGeneration = 0

const unavailable = computed(() => providerChecked.value && provider.value.provider_state === 'unavailable')
const displayedProviderState = computed(() => (
  ['connecting', 'connected', 'failed'].includes(audioState.value)
    ? audioState.value : provider.value.provider_state
))

const errorLabels = {
  account_unavailable: 'Create or select one simulated AAPL account first.',
  select_one_simulated_account: 'Keep exactly one active simulated AAPL account for this focused workflow.',
  historical_context_unavailable: 'Saved Yahoo historical SMA evidence is unavailable.',
  provider_not_configured: 'Live provider settings are incomplete.',
  live_mode_disabled: 'Live provider mode is disabled.',
  assistant_unavailable: 'The assistant is unavailable. Try again.',
  invalid_chart_image: 'The rendered chart image could not be verified.',
  invalid_chart_metadata: 'The chart must use the AAPL SMA 5/20 workflow.',
  provider_unavailable: 'The provider is unavailable; the simulated account was not changed.',
  provider_timeout: 'The provider timed out; the simulated account was not changed.',
  chart_unavailable: 'Wait for the rendered chart before requesting vision.',
  chart_capture_failed: 'The rendered chart could not be captured.',
}

function showError(reason) {
  const code = reason?.message ?? 'assistant_unavailable'
  error.value = errorLabels[code] ?? 'The request failed safely; the simulated account was not changed.'
}

async function ensureProvider() {
  if (!providerChecked.value) {
    provider.value = await assistantApi.status()
    providerChecked.value = true
  }
  if (provider.value.provider_state === 'unavailable') {
    notice.value = 'Provider unavailable. No account action can occur.'
    throw new Error('provider_not_configured')
  }
  notice.value = 'Assistant ready. Provider operations run only after a user action.'
}

async function loadContext({ refresh = false } = {}) {
  if (context.value && !refresh) return context.value
  context.value = await assistantApi.context()
  notice.value = 'Saved historical context loaded. All trading remains simulated.'
  return context.value
}

async function runBot() {
  if (pending.value) return
  pending.value = 'bot'; error.value = ''; bot.value = null
  try {
    await ensureProvider()
    const prepared = await loadContext({ refresh: true })
    bot.value = await assistantApi.cycle(prepared, crypto.randomUUID())
    context.value = { context_version: bot.value.context_version, context: bot.value.context }
    notice.value = bot.value.action === 'skipped'
      ? `Checked cycle skipped safely: ${bot.value.skip_reason}.`
      : 'A one-share simulated order was submitted to the existing next-eligible-fill path.'
  } catch (reason) {
    showError(reason)
  } finally {
    pending.value = ''
  }
}

async function sendChat() {
  if (pending.value || !question.value.trim()) return
  pending.value = 'chat'; error.value = ''
  try {
    await ensureProvider()
    const prepared = await loadContext()
    chat.value = await assistantApi.chat(prepared, question.value.trim())
    if (chat.value.status === 'failed') throw new Error(chat.value.failure_code)
    question.value = ''
  } catch (reason) {
    showError(reason)
  } finally {
    pending.value = ''
  }
}

async function interpretChart() {
  if (pending.value) return
  pending.value = 'vision'; error.value = ''; vision.value = null
  try {
    await ensureProvider()
    const prepared = await loadContext()
    selectionFromContext(prepared)
    const capture = props.captureChart()
    preview.value = capture.image_data_url
    vision.value = await assistantApi.vision(prepared, capture)
    if (vision.value.status === 'failed') throw new Error(vision.value.failure_code)
  } catch (reason) {
    showError(reason)
  } finally {
    pending.value = ''
  }
}

function appendTranscript(role, text) {
  if (!text) return
  transcript.value = [...transcript.value, { role, text }].slice(-8)
}

function stopAudio({ state = 'disconnected' } = {}) {
  audioGeneration += 1
  mediaStream?.getTracks().forEach(track => track.stop())
  mediaStream = undefined
  peerConnection?.close()
  peerConnection = undefined
  if (remoteAudio.value) remoteAudio.value.srcObject = null
  microphoneState.value = 'off'
  audioState.value = state
  if (pending.value === 'audio') pending.value = ''
}

function waitForIce(connection) {
  if (connection.iceGatheringState === 'complete') return Promise.resolve()
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { cleanup(); reject(new Error('assistant_unavailable')) }, 5000)
    const changed = () => {
      if (connection.iceGatheringState === 'complete') { cleanup(); resolve() }
    }
    const cleanup = () => {
      clearTimeout(timer)
      connection.removeEventListener('icegatheringstatechange', changed)
    }
    connection.addEventListener('icegatheringstatechange', changed)
  })
}

async function connectAudio() {
  if (pending.value || audioState.value === 'connected') return
  const generation = ++audioGeneration
  pending.value = 'audio'; error.value = ''; audioState.value = 'connecting'; transcript.value = []
  try {
    await ensureProvider()
    if (generation !== audioGeneration) return
    const prepared = await loadContext()
    if (generation !== audioGeneration) return
    const acquiredStream = await navigator.mediaDevices.getUserMedia({ audio: true })
    if (generation !== audioGeneration) {
      acquiredStream.getTracks().forEach(track => track.stop())
      return
    }
    mediaStream = acquiredStream
    microphoneState.value = 'active'
    let offer = 'v=0\r\no=mock 0 0 IN IP4 127.0.0.1\r\ns=LMWS mocked audio\r\nt=0 0\r\n'
    if (provider.value.provider_state === 'live') {
      peerConnection = new RTCPeerConnection()
      mediaStream.getTracks().forEach(track => peerConnection.addTrack(track, mediaStream))
      peerConnection.ontrack = event => { if (remoteAudio.value) remoteAudio.value.srcObject = event.streams[0] }
      const channel = peerConnection.createDataChannel('oai-events')
      channel.onmessage = event => {
        const item = transcriptFromRealtimeEvent(event.data)
        if (item) appendTranscript(item.role, item.text)
      }
      await peerConnection.setLocalDescription(await peerConnection.createOffer())
      await waitForIce(peerConnection)
      if (generation !== audioGeneration) return
      offer = peerConnection.localDescription.sdp
    }
    const result = await assistantApi.audio(prepared, offer)
    if (generation !== audioGeneration) return
    if (result.status !== 'connected') throw new Error(result.failure_code)
    if (provider.value.provider_state === 'live') {
      await peerConnection.setRemoteDescription({ type: 'answer', sdp: result.answer_sdp })
    } else if (result.mock_transcript) {
      appendTranscript('user', result.mock_transcript.user)
      appendTranscript('assistant', result.mock_transcript.assistant)
    }
    audioState.value = 'connected'
  } catch (reason) {
    if (generation !== audioGeneration) return
    stopAudio({ state: 'failed' })
    showError(reason)
  } finally {
    if (generation === audioGeneration) pending.value = ''
  }
}

onBeforeUnmount(() => stopAudio())
</script>

<template>
  <section class="assistant" aria-labelledby="ai-assistant-heading">
    <h3 id="ai-assistant-heading">AI Trading Assistant</h3>
    <p class="simulated"><strong>Simulated only — no broker or real money.</strong></p>
    <dl class="status-list" aria-label="AI provider status">
      <div><dt>Provider state</dt><dd>{{ displayedProviderState }}</dd></div>
      <div><dt>Provider</dt><dd>{{ provider.provider }}</dd></div>
      <div><dt>Trading authority</dt><dd>Python-checked simulated account only</dd></div>
    </dl>
    <p aria-live="polite">{{ notice }}</p>
    <p v-if="error" role="alert" class="assistant-error">{{ error }}</p>

    <section aria-labelledby="checked-bot-heading">
      <h4 id="checked-bot-heading">Checked bot</h4>
      <button type="button" :disabled="!!pending || unavailable" @click="runBot">
        {{ pending === 'bot' ? 'Running checked cycle…' : 'Run checked AI bot cycle' }}
      </button>
      <p>One share maximum. BUY requires an upward completed-candle SMA crossover; SELL requires a downward crossover and an available share.</p>
      <details v-if="context">
        <summary>Sanitized context sent</summary>
        <pre>{{ JSON.stringify(context, null, 2) }}</pre>
      </details>
      <dl v-if="bot" class="result-list" aria-label="Checked AI bot result">
        <div><dt>Model decision</dt><dd>{{ bot.model_decision?.decision ?? 'Not requested' }}</dd></div>
        <div><dt>Explanation</dt><dd>{{ bot.model_decision?.explanation ?? bot.failure_code ?? 'Unavailable' }}</dd></div>
        <div><dt>Confidence</dt><dd>{{ bot.model_decision?.confidence ?? 'Unavailable' }}</dd></div>
        <div><dt>Completed-candle SMA signal</dt><dd>{{ bot.sma_signal }}</dd></div>
        <div><dt>Validation</dt><dd>{{ bot.validation_outcome }}</dd></div>
        <div><dt>Action</dt><dd>{{ bot.action }}</dd></div>
        <div v-if="bot.skip_reason"><dt>Skip reason</dt><dd>{{ bot.skip_reason }}</dd></div>
        <div><dt>Cash</dt><dd>{{ bot.resulting_simulated_account?.cash_display }}</dd></div>
        <div><dt>Position</dt><dd>{{ bot.resulting_simulated_account?.quantity }} AAPL</dd></div>
        <div><dt>Realized P&amp;L</dt><dd>{{ bot.resulting_simulated_account?.realized_pnl_display }}</dd></div>
        <div><dt>Unrealized P&amp;L</dt><dd>{{ bot.resulting_simulated_account?.valuation?.unrealized_pnl_display ?? 'Unavailable' }}</dd></div>
      </dl>
    </section>

    <section aria-labelledby="assistant-chat-heading">
      <h4 id="assistant-chat-heading">Grounded read-only chat</h4>
      <form @submit.prevent="sendChat">
        <label for="assistant-question">Question about saved workstation evidence</label>
        <input id="assistant-question" v-model="question" maxlength="500" autocomplete="off"
          :disabled="!!pending || unavailable">
        <button type="submit" :disabled="!!pending || unavailable || !question.trim()">Send</button>
      </form>
      <p>Chat is bounded to the visible saved context and cannot place orders.</p>
      <ol v-if="chat?.history" aria-label="Bounded chat history">
        <li v-for="(item, index) in chat.history" :key="index">
          <strong>You:</strong> {{ item.question }}<br><strong>Assistant:</strong> {{ item.answer }}
        </li>
      </ol>
      <details v-if="chat?.grounding"><summary>Chat grounding/source summary</summary><pre>{{ JSON.stringify(chat.grounding, null, 2) }}</pre></details>
    </section>

    <section aria-labelledby="assistant-vision-heading">
      <h4 id="assistant-vision-heading">Rendered-chart vision</h4>
      <button type="button" :disabled="!!pending || unavailable" @click="interpretChart">
        {{ pending === 'vision' ? 'Interpreting rendered chart…' : 'Interpret chart' }}
      </button>
      <p>Vision receives actual rendered chart pixels. It is explanatory and cannot trade.</p>
      <img v-if="preview" class="chart-preview" :src="preview" alt="Captured AAPL candlestick chart with SMA 5 and SMA 20 overlays">
      <p v-if="vision?.interpretation"><strong>Interpretation:</strong> {{ vision.interpretation }}</p>
      <details v-if="vision?.metadata"><summary>Sanitized vision metadata</summary><pre>{{ JSON.stringify(vision.metadata, null, 2) }}</pre></details>
    </section>

    <section aria-labelledby="assistant-audio-heading">
      <h4 id="assistant-audio-heading">Live audio explanation</h4>
      <button type="button" :disabled="!!pending || unavailable || audioState === 'connected'" @click="connectAudio">Connect</button>
      <button type="button" :disabled="audioState === 'disconnected'" @click="stopAudio()">Disconnect</button>
      <dl class="status-list">
        <div><dt>Session</dt><dd>{{ audioState }}</dd></div>
        <div><dt>Microphone</dt><dd>{{ microphoneState }}</dd></div>
      </dl>
      <p>Audio is user-started, read-only, not stored, and cannot place orders.</p>
      <ol v-if="transcript.length" aria-label="Audio transcript">
        <li v-for="(item, index) in transcript" :key="index"><strong>{{ item.role }}:</strong> {{ item.text }}</li>
      </ol>
      <audio ref="remoteAudio" autoplay />
    </section>
  </section>
</template>

<style scoped>
.assistant {
  margin: 1rem 0;
  padding: 1rem;
  border: 2px solid #4c6480;
  border-radius: 0.65rem;
  background: #f4f7fb;
}

.assistant > section {
  padding-top: 0.75rem;
  border-top: 1px solid #c9d5e2;
}

.simulated,
.assistant-error {
  color: #8a2633;
}

.status-list,
.result-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem 1.25rem;
}

.status-list div,
.result-list div {
  min-width: 10rem;
}

dd {
  margin: 0;
  font-weight: 600;
}

input {
  width: min(100%, 34rem);
  margin-right: 0.5rem;
  padding: 0.55rem;
  border: 1px solid #769491;
  border-radius: 0.3rem;
  font: inherit;
}

pre {
  max-height: 18rem;
  overflow: auto;
  white-space: pre-wrap;
}

.chart-preview {
  display: block;
  width: min(100%, 42rem);
  margin-top: 0.75rem;
  border: 1px solid #769491;
}
</style>
