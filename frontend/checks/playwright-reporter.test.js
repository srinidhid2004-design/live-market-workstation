import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import Reporter from '../../scripts/playwright-reporter.cjs'

const files = [
  'frontend/tests/backend-service.js', 'frontend/tests/backtest.spec.js',
  'frontend/tests/historical-backtest.spec.js', 'frontend/tests/ai-assistant.spec.js',
  'backend/tests/historical_fixture.py', 'backend/tests/ai_fixture.py',
]

function fixture(operation) {
  // Hosted Windows temp directories can be exposed through an alias whose
  // native real path has a different spelling. Build the owned fake checkout
  // from the canonical temp root so the production reparse guard tests the
  // fixture itself rather than a runner-provided ancestor alias.
  const tempRoot = fs.realpathSync.native(path.resolve(os.tmpdir()))
  const base = fs.mkdtempSync(path.join(tempRoot, 'lmw-reporter-'))
  const root = path.join(base, 'checkout')
  fs.mkdirSync(root)
  for (const file of [...files, 'backend/.venv/Scripts/python.exe']) {
    const target = path.join(root, file)
    fs.mkdirSync(path.dirname(target), { recursive: true })
    fs.writeFileSync(target, file.endsWith('.py') ? '# constructed fixture\n' : '// constructed fixture\n')
  }
  const output = path.join(root, 'frontend/.cache/ci-results/playwright-summary.json')
  const env = { LMWS_CHECKOUT_ROOT: root, LMWS_BROWSER_PROGRESS_FILE: output,
    LMWS_BROWSER_RUN_ID: 'a'.repeat(32), LMWS_EXPECTED_COMMIT: 'b'.repeat(40) }
  let tick = 1000
  const options = { env, now: () => tick, cwd: () => path.join(root, 'frontend'), write: () => {} }
  const config = { rootDir: path.join(root, 'frontend/tests'), globalTimeout: 300000,
    projects: [{ use: { channel: 'chrome' } }] }
  const tests = [1, 2].map(index => ({ title: 'Constructed check ' + index,
    location: { file: path.join(root, 'frontend/tests/backtest.spec.js'), line: index } }))
  try {
    operation({ root, base, output, env, options, config, tests,
      advance: value => { tick += value }, read: () => JSON.parse(fs.readFileSync(output, 'utf8')) })
  } finally {
    assert.equal(path.dirname(base), tempRoot)
    fs.rmSync(base, { recursive: true, force: true })
  }
}

function begin(context) {
  const reporter = new Reporter(context.options)
  reporter.onBegin(context.config, { allTests: () => context.tests })
  return reporter
}

test('a startup checkpoint exists before inventory or configuration errors', () => fixture(context => {
  const reporter = new Reporter(context.options)
  assert.equal(context.read().total_tests, 0)
  reporter.onError({ message: 'Configuration import failed.' })
  const report = context.read()
  assert.equal(report.status, 'failed')
  assert.equal(report.errors[0].headline, 'Configuration import failed.')
  assert.equal(report.active_test, null)
}))

test('progress persists completed tests and the exact active fixture before run end', () => fixture(context => {
  const reporter = begin(context)
  context.advance(10)
  reporter.onTestBegin(context.tests[0])
  context.advance(5)
  reporter.onTestEnd(context.tests[0], { status: 'passed', duration: 5, errors: [] })
  context.advance(20)
  reporter.onTestBegin(context.tests[1])
  const step = { title: 'Fixture "historicalBackend"', category: 'fixture' }
  context.advance(3)
  reporter.onStepBegin(context.tests[1], {}, step)
  const report = context.read()
  assert.equal(report.total_tests, 2)
  assert.equal(report.tests[0].status, 'passed')
  assert.equal(report.tests[0].duration_ms, 5)
  assert.equal(report.tests[0].start_ms, 10)
  assert.equal(report.tests[0].end_ms, 15)
  assert.equal(report.active_test, 2)
  assert.deepEqual(report.active_step, { title: step.title, category: 'fixture', start_ms: 38 })
  assert.equal(report.elapsed_ms, 38)
  assert.equal(report.tests[1].status, 'running')
}))

test('global interruption preserves the unfinished test, last step and timeout category', () => fixture(context => {
  const reporter = begin(context)
  context.advance(10)
  reporter.onTestBegin(context.tests[0])
  reporter.onStepBegin(context.tests[0], {}, { title: 'Before Hooks', category: 'hook' })
  context.advance(299990)
  reporter.onEnd({ status: 'timedout' })
  const report = context.read()
  assert.equal(report.status, 'timedout')
  assert.equal(report.elapsed_ms, 300000)
  assert.equal(report.tests[0].status, 'interrupted')
  assert.equal(report.tests[0].duration_ms, 299990)
  assert.equal(report.tests[1].status, 'pending')
  assert.equal(report.active_test, 1)
  assert.equal(report.active_step.title, 'Before Hooks')
  assert.equal(report.errors[0].category, 'timeout')
}))

test('exact readiness error, result duration and relative location survive terminal failure', () => fixture(context => {
  const reporter = begin(context)
  reporter.onTestBegin(context.tests[0])
  reporter.onStepBegin(context.tests[0], {}, { title: 'Fixture "backend"', category: 'fixture' })
  context.advance(10000)
  const message = 'Backend readiness timed out after 10 seconds (last probe: ECONNREFUSED).'
  reporter.onTestEnd(context.tests[0], { status: 'failed', duration: 9998,
    errors: [{ message, location: context.tests[0].location }] })
  reporter.onEnd({ status: 'failed' })
  const report = context.read()
  assert.equal(report.errors[0].headline, message)
  assert.equal(report.errors[0].category, 'readiness')
  assert.equal(report.errors[0].file, 'frontend/tests/backtest.spec.js')
  assert.equal(report.tests[0].duration_ms, 9998)
  assert.equal(report.active_test, 1)
  assert.equal(report.active_step.category, 'fixture')
}))

test('successful completion requires consistent finished results and clears active state', () => fixture(context => {
  const reporter = begin(context)
  for (const item of context.tests) {
    reporter.onTestBegin(item)
    context.advance(7)
    reporter.onTestEnd(item, { status: 'passed', duration: 7, errors: [] })
  }
  reporter.onEnd({ status: 'passed' })
  const report = context.read()
  assert.equal(report.status, 'passed')
  assert.equal(report.active_test, null)
  assert.equal(report.active_step, null)
  assert.equal(report.errors.length, 0)
  assert.equal(report.global_timeout_ms, 300000)
  assert.equal(report.channel, 'chrome')
  assert.ok(report.tests.every(item => item.status === 'passed'))
}))

test('checkout provenance mismatch is persisted as a failure and cannot pass', () => fixture(context => {
  const reporter = new Reporter({ ...context.options, cwd: () => context.base })
  assert.throws(() => reporter.onBegin(context.config, { allTests: () => context.tests }), /LMWS_BROWSER_REPORT_PROVENANCE/)
  const report = context.read()
  assert.equal(report.status, 'failed')
  assert.equal(report.provenance.cwd_matches, false)
  assert.equal(report.errors[0].category, 'fixture')
  assert.ok(!JSON.stringify(report).includes(context.base))
}))

test('fingerprints normalize checkout line endings without masking code changes', () => fixture(context => {
  const reporter = begin(context)
  const first = context.read().provenance.harness
  for (const file of files) {
    const target = path.join(context.root, file)
    fs.writeFileSync(target, fs.readFileSync(target, 'utf8').replace(/\n/g, '\r\n'))
  }
  const second = begin(context)
  assert.deepEqual(context.read().provenance.harness, first)
  fs.appendFileSync(path.join(context.root, files[0]), '// changed code\n')
  const third = begin(context)
  assert.notEqual(context.read().provenance.harness[0].sha256, first[0].sha256)
  assert.ok(reporter && second && third)
}))

test('narrative redaction rejects secrets, provider dumps, URLs, private paths and hidden controls', () => fixture(context => {
  const reporter = begin(context)
  reporter.onTestBegin(context.tests[0])
  const privatePath = String.fromCharCode(67, 58, 92) + ['private', 'student', 'file.js'].join(String.fromCharCode(92))
  const token = 'ghp_' + 'A'.repeat(30)
  const hiddenToken = token.slice(0, 5) + String.fromCharCode(8203) + token.slice(5)
  const input = ['AssertionError: exact numeric comparison failed', 'at ' + privatePath,
    'GET https://example.invalid/private', 'Bearer ' + hiddenToken,
    JSON.stringify({ provider_payload: 'constructed forbidden payload' }), 'NODE_OPTIONS=private'].join('\n')
  reporter.onTestEnd(context.tests[0], { status: 'failed', duration: 0, errors: [{ message: input, stack: input }] })
  const report = context.read()
  const encoded = JSON.stringify(report)
  assert.equal(report.errors[0].category, 'assertion')
  assert.equal(report.errors[0].headline, 'AssertionError: exact numeric comparison failed')
  assert.ok(report.errors[0].details.includes('[path]'))
  assert.ok(report.errors[0].details.includes('[url]'))
  for (const forbidden of [privatePath, token, 'example.invalid', 'provider_payload', 'NODE_OPTIONS', String.fromCharCode(8203)]) {
    assert.ok(!encoded.includes(forbidden))
  }
  assert.ok(!report.errors[0].details.includes('\n'))
}))

test('stdout and stderr preserve only counts and neutral fixed categories', () => fixture(context => {
  const reporter = begin(context)
  const output = 'Uvicorn running; private body ' + 'secret' + ': constructed'
  reporter.onStdOut(output)
  reporter.onStdErr(Buffer.from('ECONNREFUSED ECONNRESET'))
  const report = context.read()
  assert.equal(report.io.stdout_bytes, Buffer.byteLength(output))
  assert.equal(report.io.stderr_bytes, 23)
  assert.deepEqual(report.io.markers, ['backend_started', 'connection_refused', 'connection_reset'])
  assert.ok(!JSON.stringify(report).includes('private body'))
}))

test('a reparse output parent is refused without writing outside the checkout', () => fixture(context => {
  const outside = path.join(context.base, 'outside')
  fs.mkdirSync(outside)
  const parent = path.join(context.root, 'frontend/.cache')
  fs.mkdirSync(parent)
  // Controlled reparse evidence is deterministic even where creating junctions
  // is forbidden. The production filesystem checks are exercised unchanged.
  const original = fs.lstatSync
  fs.lstatSync = function (value, ...args) {
    if (path.resolve(value) === parent) return { isSymbolicLink: () => true }
    return original.call(this, value, ...args)
  }
  try {
    assert.throws(() => new Reporter(context.options), /LMWS_BROWSER_REPORT_REPARSE/)
    assert.deepEqual(fs.readdirSync(outside), [])
    assert.deepEqual(fs.readdirSync(parent), [])
  } finally { fs.lstatSync = original }
}))

test('credential assignments and common bare tokens are never copied into narrative', () => {
  for (const value of [
    'Cookie=constructed', 'Authorization=constructed', 'Token: constructed',
    'AKIA' + 'A'.repeat(16), 'ASIA' + 'B'.repeat(16), 'npm_' + 'a'.repeat(30),
    'xoxb-' + 'a'.repeat(24), 'eyJ' + 'a'.repeat(12) + '.' + 'b'.repeat(12) + '.' + 'c'.repeat(12),
  ]) assert.equal(Reporter.safeText(value, 2000), '[redacted]')
})

test('unexpected retries, unknown tests and inconsistent passing outcomes fail closed', () => fixture(context => {
  const reporter = begin(context)
  reporter.onTestBegin(context.tests[0])
  assert.throws(() => reporter.onTestBegin(context.tests[0]), /LMWS_BROWSER_REPORT_UNEXPECTED_RETRY/)
  assert.throws(() => reporter.onTestBegin({}), /LMWS_BROWSER_REPORT_UNKNOWN_TEST/)
  assert.throws(() => reporter.onEnd({ status: 'passed' }), /LMWS_BROWSER_REPORT_INCONSISTENT_PASS/)
  assert.equal(context.read().status, 'failed')
}))

test('an atomic-write error is public-safe and leaves no temporary checkpoint', () => fixture(context => {
  const reporter = begin(context)
  const original = fs.renameSync
  fs.renameSync = () => { throw new Error('Constructed I/O error at ' + context.root) }
  try {
    assert.throws(() => reporter.onTestBegin(context.tests[0]), /^Error: LMWS_BROWSER_REPORT_IO$/)
    assert.deepEqual(fs.readdirSync(path.dirname(context.output)), ['playwright-summary.json'])
  } finally { fs.renameSync = original }
}))

test('diagnostics remain bounded while retaining the most recent final errors', () => fixture(context => {
  const reporter = begin(context)
  for (let index = 0; index < 12; index++) reporter.onError({ message: 'Final error ' + index + ': ' + 'x'.repeat(3000) })
  const report = context.read()
  assert.equal(report.errors.length, 8)
  assert.ok(report.errors.at(-1).headline.startsWith('Final error 11:'))
  assert.ok(report.errors.every(error => error.headline.length <= 300 && error.details.length <= 2000))
  assert.ok(fs.statSync(context.output).size < 65536)
}))

function launchEvent(event, extras = {}, launchId = 'c'.repeat(32)) {
  return { schema_version: 1, event, launch_id: launchId, parent_pid: 100, child_pid: 200,
    at_utc: '2026-12-08T15:00:00.000Z', process_elapsed_ms: 10, ...extras }
}

function spawnEvent(extras = {}, launchId) {
  return launchEvent('spawn', { app_import: 'app.main:app', interpreter_class: 'checkout_venv_python',
    cwd_class: 'checkout_backend', offline_guard: true,
    guard_env: { python_guard: true, node_guard: true }, ...extras }, launchId)
}

function emitEvent(reporter, event, test) {
  reporter.onStdOut('LMWS_BACKEND_DIAGNOSTIC ' + JSON.stringify(event) + '\n', test, { workerIndex: 0 })
}

test('owned launch diagnostics preserve probe timing, exact health, exit and classified interpreter', () => fixture(context => {
  context.env.LMWS_BACKEND_DIAGNOSTICS = '1'
  const reporter = begin(context)
  reporter.onTestBegin(context.tests[0])
  emitEvent(reporter, spawnEvent(), context.tests[0])
  emitEvent(reporter, launchEvent('first_probe', { process_elapsed_ms: 12 }), context.tests[0])
  emitEvent(reporter, launchEvent('probe', { process_elapsed_ms: 13, category: 'ECONNREFUSED' }), context.tests[0])
  reporter.onStdErr('INFO:     Started server process [201]\nINFO:     Application startup complete.\n', context.tests[0])
  emitEvent(reporter, launchEvent('ready', { process_elapsed_ms: 12000, http_status: 200, exact_body: true }), context.tests[0])
  emitEvent(reporter, launchEvent('exit', { process_elapsed_ms: 13000, exit_code: 0, signal: null,
    last_probe_category: 'ready', ready_process_ms: 12000 }), context.tests[0])
  emitEvent(reporter, launchEvent('close', { process_elapsed_ms: 13001, exit_code: 0, signal: null,
    last_probe_category: 'ready', ready_process_ms: 12000 }), context.tests[0])
  const row = context.read().backend_launches[0]
  assert.equal(row.test_id, 1)
  assert.equal(row.child_pid, 200)
  assert.equal(row.reported_server_pid, 201)
  assert.equal(row.ready_ms - row.spawn_process_ms, 11990)
  assert.equal(row.first_probe_ms, 12)
  assert.equal(row.last_probe_category, 'ready')
  assert.equal(row.close_ms, 13001)
  assert.equal(row.exit_code, 0)
  assert.equal(row.cwd_class, 'checkout_backend')
  assert.equal(row.interpreter_class, 'checkout_venv_python')
  assert.deepEqual(row.stderr_categories, ['server_process_started', 'application_startup_complete'])
  assert.equal(row.stderr_samples.length, 2)
  assert.ok(context.read().checkpoint_metrics.completed_writes > 0)
  assert.ok(context.read().checkpoint_metrics.total_write_ms >= context.read().checkpoint_metrics.max_write_ms)
}))

test('split diagnostic lines are reconstructed without retaining unclassified output', () => fixture(context => {
  context.env.LMWS_BACKEND_DIAGNOSTICS = '1'
  const reporter = begin(context)
  const line = 'LMWS_BACKEND_DIAGNOSTIC ' + JSON.stringify(spawnEvent()) + '\n'
  reporter.onStdOut(line.slice(0, 27), context.tests[0], { workerIndex: 3 })
  reporter.onStdOut(line.slice(27), context.tests[0], { workerIndex: 3 })
  reporter.onStdErr('Unclassified private machine narrative\n', context.tests[0])
  const report = context.read()
  assert.equal(report.backend_launches.length, 1)
  assert.ok(!JSON.stringify(report).includes('private machine narrative'))
  assert.equal(report.backend_launches[0].test_id, 1)
}))

test('ambiguous inherited launch output is explicit and cannot be attributed as a private child log', () => fixture(context => {
  context.env.LMWS_BACKEND_DIAGNOSTICS = '1'
  const reporter = begin(context)
  emitEvent(reporter, spawnEvent(), context.tests[0])
  emitEvent(reporter, spawnEvent({ child_pid: 300 }, 'd'.repeat(32)), context.tests[0])
  emitEvent(reporter, launchEvent('overlap', { previous_child_pid: 200, child_pid: 300 }, 'd'.repeat(32)), context.tests[0])
  reporter.onStdErr('ERROR:    Constructed startup failed.\n', context.tests[0])
  const rows = context.read().backend_launches
  assert.ok(rows.every(row => row.ambiguous_output))
  assert.ok(rows.every(row => row.stderr_samples.length === 0))
  assert.equal(rows[1].overlap_count, 1)
}))

test('startup summaries redact private paths and keep bounded first and final exception evidence', () => fixture(context => {
  context.env.LMWS_BACKEND_DIAGNOSTICS = '1'
  const reporter = begin(context)
  emitEvent(reporter, spawnEvent(), context.tests[0])
  const privatePath = String.fromCharCode(67, 58, 92) + ['Users', 'private', 'server.py'].join(String.fromCharCode(92))
  for (let index = 0; index < 7; index++) reporter.onStdErr('INFO:    startup phase ' + index + '\n', context.tests[0])
  reporter.onStdErr('RuntimeError: Failed loading ' + privatePath + '\n', context.tests[0])
  reporter.onStdErr('INFO:    "POST /api/history HTTP/1.1" 500 Internal Server Error\n', context.tests[0])
  reporter.onError({ message: 'Observed child failure.' })
  const row = context.read().backend_launches[0]
  assert.equal(row.stderr_samples.length, 4)
  assert.equal(row.stderr_samples[0], 'INFO:    startup phase 0')
  assert.ok(row.stderr_samples.at(-1).includes('[path]'))
  assert.ok(!JSON.stringify(row).includes(privatePath))
  assert.ok(!JSON.stringify(row).includes('POST /api/history'))
}))

test('startup diagnostic schema rejects raw paths, unexpected fields and invented successful health', () => fixture(context => {
  context.env.LMWS_BACKEND_DIAGNOSTICS = '1'
  const reporter = begin(context)
  for (const event of [spawnEvent({ app_import: 'unreviewed_module:app' }), spawnEvent({ environment: 'private' }),
    spawnEvent({ guard_env: { python_guard: true, node_guard: true, unknown: false } }),
    spawnEvent({ child_pid: -1 }), spawnEvent({ process_elapsed_ms: Number.NaN })]) {
    assert.throws(() => emitEvent(reporter, event, context.tests[0]), /LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC/)
  }
  emitEvent(reporter, spawnEvent(), context.tests[0])
  assert.throws(() => emitEvent(reporter, launchEvent('ready', { http_status: 200, exact_body: false }), context.tests[0]),
    /LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC/)
  assert.throws(() => emitEvent(reporter, launchEvent('probe', { category: 'provider_endpoint' }), context.tests[0]),
    /LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC/)
  assert.equal(context.read().backend_launches[0].ready_ms, null)
  assert.equal(Reporter.validateBackendDiagnostic(launchEvent('first_probe')).event, 'first_probe')
}))
