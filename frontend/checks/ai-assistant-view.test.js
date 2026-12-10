import assert from 'node:assert/strict'
import test from 'node:test'
import {
  boundedTranscript, captureRenderedChart, selectionFromContext, transcriptFromRealtimeEvent,
} from '../src/aiAssistantView.js'


const prepared = {
  context_version: 'a'.repeat(64),
  context: {
    market: { symbol: 'AAPL', run_id: '7', candle_index: 27 },
    simulated_account: { account_id: '3' },
  },
}

test('server selection is derived only from the sanitized context', () => {
  assert.deepEqual(selectionFromContext(prepared), { account_id: '3', run_id: '7', candle_index: 27 })
  assert.throws(() => selectionFromContext({ ...prepared, context_version: '' }), /invalid_assistant_context/)
  assert.throws(() => selectionFromContext({ context_version: 'a', context: {} }), /invalid_assistant_context/)
})

test('actual chart screenshot API is invoked with overlays and no crosshair', () => {
  const calls = []
  const chart = { takeScreenshot(...args) {
    calls.push(args)
    return { toDataURL: type => `data:${type};base64,${'A'.repeat(80)}` }
  } }
  const metadata = { symbol: 'AAPL', short_window: 5, long_window: 20 }
  const capture = captureRenderedChart(chart, metadata)
  assert.deepEqual(calls, [[true, false]])
  assert.match(capture.image_data_url, /^data:image\/png;base64,/)
  assert.deepEqual(capture.metadata, metadata)
  assert.notEqual(capture.metadata, metadata)
  assert.throws(() => captureRenderedChart(null, metadata), /chart_unavailable/)
  assert.throws(() => captureRenderedChart({ takeScreenshot: () => ({ toDataURL: () => 'bad' }) }, metadata), /chart_capture_failed/)
})

test('only bounded user and assistant realtime transcript events are projected', () => {
  assert.deepEqual(transcriptFromRealtimeEvent(JSON.stringify({
    type: 'conversation.item.input_audio_transcription.completed', transcript: 'Question',
  })), { role: 'user', text: 'Question' })
  assert.deepEqual(transcriptFromRealtimeEvent({
    type: 'response.audio_transcript.done', transcript: 'Answer',
  }), { role: 'assistant', text: 'Answer' })
  assert.equal(transcriptFromRealtimeEvent('{private invalid'), null)
  assert.equal(transcriptFromRealtimeEvent({ type: 'response.done', response: { raw: true } }), null)
  assert.equal(boundedTranscript('  concise transcript  '), 'concise transcript')
  assert.equal(boundedTranscript('x'.repeat(2001)), null)
  assert.equal(boundedTranscript('hidden\u0000control'), null)
  assert.equal(transcriptFromRealtimeEvent({
    type: 'response.audio_transcript.done', transcript: 'x'.repeat(2001),
  }), null)
})
