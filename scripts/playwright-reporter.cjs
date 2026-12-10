'use strict'

// A bounded checkpoint, not a copy of browser output or provider data.
const fs = require('node:fs')
const path = require('node:path')
const { createHash } = require('node:crypto')

const maxBytes = 65536
const harnessFiles = [
  'frontend/tests/backend-service.js',
  'frontend/tests/backtest.spec.js',
  'frontend/tests/historical-backtest.spec.js',
  'frontend/tests/ai-assistant.spec.js',
  'backend/tests/historical_fixture.py',
  'backend/tests/ai_fixture.py',
]
const secret = /gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|(?:AKIA|ASIA)[A-Z0-9]{16}|npm_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|\bBearer\s+\S+|(?:authorization|cookie|set-cookie|token|password|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*\S+/i
const unsafeContent = /[{}]|quoteResponse|raw_payload|provider_payload/i
const environmentAssignment = /\b[A-Z][A-Z0-9_]{2,}\s*=/
const stepCategories = new Set(['fixture', 'hook', 'pw:api', 'expect', 'test.step'])
const backendPrefix = 'LMWS_BACKEND_DIAGNOSTIC '
const backendApps = new Set(['app.main:app', 'tests.market_feed_demo:create_demo_app',
  'tests.replay_fixture:create_replay_test_app', 'tests.backtest_fixture:create_backtest_test_app',
  'tests.historical_fixture:create_historical_test_app', 'tests.paper_fixture:create_paper_test_app',
  'tests.ai_fixture:create_ai_test_app',
  'tests.pnl_fixture:create_pnl_test_app', 'tests.indicator_fixture:create_indicator_test_app',
  'tests.range_fixture:create_range_test_app', 'other'])
const probeCategories = new Set(['no_probe', 'ready', 'ECONNREFUSED', 'ECONNRESET', 'EACCES',
  'ETIMEDOUT', 'request_timeout', 'unexpected_health_body', 'http_status', 'local_http_error'])
const signalNames = new Set(['SIGTERM', 'SIGKILL', 'SIGINT', 'SIGABRT', 'other'])

function finiteMilliseconds(value) {
  return Number.isFinite(value) && value >= 0 && value <= 900000
}

function positivePid(value) { return Number.isInteger(value) && value > 0 && value <= 0x7fffffff }

function backendEvent(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || value.schema_version !== 1 ||
      !/^[a-f0-9]{32}$/.test(value.launch_id ?? '') || !positivePid(value.parent_pid) ||
      !(value.child_pid === null || positivePid(value.child_pid)) ||
      !/^\d{4}-\d\d-\d\dT\d\d[:]\d\d[:]\d\d\.\d{3}Z$/.test(value.at_utc ?? '') ||
      !finiteMilliseconds(value.process_elapsed_ms)) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  const envelope = ['schema_version', 'event', 'launch_id', 'parent_pid', 'child_pid', 'at_utc', 'process_elapsed_ms']
  const extras = {
    spawn: ['app_import', 'interpreter_class', 'cwd_class', 'offline_guard', 'guard_env'],
    first_probe: [], probe: ['category', 'http_status'], ready: ['http_status', 'exact_body'],
    spawn_error: ['category'], exit: ['exit_code', 'signal', 'last_probe_category', 'ready_process_ms'],
    close: ['exit_code', 'signal', 'last_probe_category', 'ready_process_ms'], overlap: ['previous_child_pid'],
  }
  if (!Object.hasOwn(extras, value.event) || Object.keys(value).some(key => ![...envelope, ...extras[value.event]].includes(key))) {
    throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  }
  if (value.event === 'spawn' && (!backendApps.has(value.app_import) ||
      !['checkout_venv_python', 'other'].includes(value.interpreter_class) ||
      !['checkout_backend', 'other'].includes(value.cwd_class) || value.offline_guard !== true ||
      !value.guard_env || Object.keys(value.guard_env).sort().join(',') !== 'node_guard,python_guard' ||
      Object.values(value.guard_env).some(item => typeof item !== 'boolean'))) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  if (value.event === 'probe' && (!probeCategories.has(value.category) || ['no_probe', 'ready'].includes(value.category) ||
      (value.http_status !== undefined && (!Number.isInteger(value.http_status) || value.http_status < 100 || value.http_status > 599)))) {
    throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  }
  if (value.event === 'ready' && (value.http_status !== 200 || value.exact_body !== true)) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  if (value.event === 'spawn_error' && !['ENOENT', 'EACCES', 'EINVAL', 'spawn_error'].includes(value.category)) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  if (['exit', 'close'].includes(value.event) &&
      (!(value.exit_code === null || Number.isInteger(value.exit_code) && value.exit_code >= -2147483648 && value.exit_code <= 4294967295) ||
       !(value.signal === null || signalNames.has(value.signal)) || !probeCategories.has(value.last_probe_category) ||
       !(value.ready_process_ms === null || finiteMilliseconds(value.ready_process_ms)))) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  if (value.event === 'overlap' && !positivePid(value.previous_child_pid)) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
  return value
}

function safeText(value, limit) {
  const clean = String(value ?? '').replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, '')
  return clean.split(/\r?\n/).map(line => {
    line = line.replace(/[\p{C}\p{Z}]/gu, value => value === ' ' ? ' ' : '')
    if (secret.test(line) || unsafeContent.test(line) || environmentAssignment.test(line)) return '[redacted]'
    return line
      .replace(/file:\/\/[^\r\n]*/gi, '[path]')
      .replace(/\b[a-z]:[\\/][^\r\n]*/gi, '[path]')
      .replace(/(?:\\\\[^\r\n]*|\/(?:Users|home)\/[^\r\n]*)/g, '[path]')
      .replace(/(?:https?|wss?):\/\/[^\s"'<>]+/gi, '[url]')
  }).join(' | ').slice(0, limit)
}

function comparable(value) {
  const resolved = path.resolve(value)
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved
}

function inside(root, value) {
  const relative = path.relative(root, value)
  return relative !== '' && relative !== '..' && !relative.startsWith('..' + path.sep) && !path.isAbsolute(relative)
}

function noLinks(root, value, createParents = false) {
  if (!inside(root, value)) throw new Error('LMWS_BROWSER_REPORT_BOUNDARY')
  if (fs.lstatSync(root).isSymbolicLink() || comparable(fs.realpathSync.native(root)) !== comparable(root)) {
    throw new Error('LMWS_BROWSER_REPORT_REPARSE')
  }
  const parts = path.relative(root, value).split(path.sep)
  let cursor = root
  for (let index = 0; index < parts.length; index++) {
    cursor = path.join(cursor, parts[index])
    if (!fs.existsSync(cursor)) {
      if (createParents && index < parts.length - 1) fs.mkdirSync(cursor)
      else continue
    }
    const info = fs.lstatSync(cursor)
    if (info.isSymbolicLink() || comparable(fs.realpathSync.native(cursor)) !== comparable(cursor)) {
      throw new Error('LMWS_BROWSER_REPORT_REPARSE')
    }
    if (index < parts.length - 1 && !info.isDirectory()) throw new Error('LMWS_BROWSER_REPORT_PARENT')
  }
}

function relativeSource(root, value, testFile = false) {
  if (typeof value !== 'string' || !path.isAbsolute(value) || !inside(root, value)) return null
  const relative = path.relative(root, value).replace(/\\/g, '/')
  const allowed = testFile
    ? /^frontend\/tests\/[A-Za-z0-9_./-]+\.spec\.js$/
    : /^(?:frontend\/(?:tests|src)\/[A-Za-z0-9_./-]+\.(?:js|vue)|backend\/(?:tests|app)\/[A-Za-z0-9_./-]+\.py)$/
  return allowed.test(relative) && !relative.split('/').includes('..') ? relative : null
}

function category(message) {
  if (/LMWS_EXTERNAL_NETWORK_BLOCKED/.test(message)) return 'offline'
  if (/readiness|Backend startup|health probe/i.test(message)) return 'readiness'
  if (/teardown|tearing down|did not exit|Could not stop|still accepts connections/i.test(message)) return 'teardown'
  if (/fixture|Before Hooks|beforeEach|beforeAll/i.test(message)) return 'fixture'
  if (/expect\(|AssertionError|assertion/i.test(message)) return 'assertion'
  if (/timeout|timed out|timedout/i.test(message)) return 'timeout'
  return 'other'
}

function publicError(error) {
  const message = typeof error?.message === 'string' ? error.message : ''
  return new Error(/^LMWS_BROWSER_REPORT_[A-Z_]{1,80}$/.test(message) ? message : 'LMWS_BROWSER_REPORT_IO')
}

class ProgressReporter {
  constructor(options = {}) {
    this.now = options.now ?? (() => performance.now())
    this.env = options.env ?? process.env
    this.cwd = options.cwd ?? (() => process.cwd())
    this.write = options.write ?? (line => process.stdout.write(line + '\n'))
    this.origin = this.now()
    this.root = path.resolve(this.env.LMWS_CHECKOUT_ROOT ?? '')
    this.output = path.resolve(this.env.LMWS_BROWSER_PROGRESS_FILE ?? '')
    const runId = this.env.LMWS_BROWSER_RUN_ID ?? ''
    const commit = this.env.LMWS_EXPECTED_COMMIT ?? ''
    if (!path.isAbsolute(this.env.LMWS_CHECKOUT_ROOT ?? '') || !path.isAbsolute(this.env.LMWS_BROWSER_PROGRESS_FILE ?? '') ||
        !/^[a-f0-9]{32}$/.test(runId) || !/^[a-f0-9]{40}$/.test(commit) ||
        comparable(this.output) !== comparable(path.join(this.root, 'frontend/.cache/ci-results/playwright-summary.json'))) {
      throw new Error('LMWS_BROWSER_REPORT_ENVIRONMENT')
    }
    this.rows = new Map()
    this.steps = []
    this.diagnosticBuffers = new Map()
    this.launchRows = new Map()
    this.checkpointMetrics = { completed_writes: 0, total_write_ms: 0, max_write_ms: 0 }
    this.report = {
      schema_version: 1, kind: 'playwright_progress', run_id: runId, tested_commit: commit,
      status: 'running', channel: 'chrome', global_timeout_ms: 300000, elapsed_ms: 0,
      total_tests: 0, tests: [], active_test: null, active_step: null, errors: [],
      io: { stdout_bytes: 0, stderr_bytes: 0, markers: [] },
      provenance: { test_root_matches: false, cwd_matches: false, backend_python_inside_checkout: false, harness: [] },
    }
    if (this.env.LMWS_BACKEND_DIAGNOSTICS === '1') {
      this.report.backend_launches = []
      this.report.checkpoint_metrics = { ...this.checkpointMetrics }
    }
    try {
      noLinks(this.root, this.output, true)
      this.checkpoint()
    } catch (error) { throw publicError(error) }
  }

  printsToStdio() { return true }

  elapsed() {
    const value = Math.round(this.now() - this.origin)
    if (!Number.isFinite(value) || value < 0 || value > 360000) throw new Error('LMWS_BROWSER_REPORT_TIMING')
    return value
  }

  checkpoint() {
    const start = performance.now()
    if (this.report.checkpoint_metrics) this.report.checkpoint_metrics = { ...this.checkpointMetrics }
    try {
      this.writeCheckpoint()
      const elapsed = Math.max(0, performance.now() - start)
      this.checkpointMetrics.completed_writes++
      this.checkpointMetrics.total_write_ms += elapsed
      this.checkpointMetrics.max_write_ms = Math.max(this.checkpointMetrics.max_write_ms, elapsed)
    } catch (error) { throw publicError(error) }
  }

  writeCheckpoint() {
    this.report.elapsed_ms = this.elapsed()
    // Resolving the immediate parent detects a replaced ancestor as well, without
    // repeatedly walking every directory for thousands of API-step checkpoints.
    const parent = path.dirname(this.output)
    if (fs.lstatSync(parent).isSymbolicLink() || comparable(fs.realpathSync.native(parent)) !== comparable(parent)) {
      throw new Error('LMWS_BROWSER_REPORT_REPARSE')
    }
    if (fs.existsSync(this.output) && (fs.lstatSync(this.output).isSymbolicLink() || !fs.statSync(this.output).isFile())) {
      throw new Error('LMWS_BROWSER_REPORT_REPARSE')
    }
    const bytes = Buffer.from(JSON.stringify(this.report) + '\n')
    if (bytes.length > maxBytes) throw new Error('LMWS_BROWSER_REPORT_SIZE')
    // A killed writer must not leave an unapproved file inside upload inputs.
    const temporary = path.join(path.dirname(parent), '.playwright-' + this.report.run_id + '.tmp')
    let created = false
    try {
      fs.writeFileSync(temporary, bytes, { flag: 'wx', mode: 0o600 })
      created = true
      if (fs.existsSync(this.output) && fs.lstatSync(this.output).isSymbolicLink()) throw new Error('LMWS_BROWSER_REPORT_REPARSE')
      fs.renameSync(temporary, this.output)
      created = false
    } finally {
      if (created) fs.unlinkSync(temporary)
    }
  }

  onBegin(config, suite) {
    const inventory = suite.allTests()
    if (inventory.length < 1 || inventory.length > 64) throw new Error('LMWS_BROWSER_REPORT_TEST_COUNT')
    const expectedFrontend = path.join(this.root, 'frontend')
    const rootMatches = [expectedFrontend, path.join(expectedFrontend, 'tests')].some(value => comparable(value) === comparable(config.rootDir))
    let sourcesMatch = true
    inventory.forEach((test, index) => {
      const file = relativeSource(this.root, test.location?.file, true)
      if (!file) sourcesMatch = false
      const row = { id: index + 1, file: file ?? 'frontend/tests/unknown.spec.js',
        line: Number.isInteger(test.location?.line) && test.location.line > 0 ? test.location.line : 1,
        title: safeText(test.title, 256), status: 'pending', start_ms: null, duration_ms: null, end_ms: null }
      this.rows.set(test, row)
      this.report.tests.push(row)
    })
    this.report.total_tests = inventory.length
    this.report.provenance.test_root_matches = rootMatches && sourcesMatch
    this.report.provenance.cwd_matches = comparable(this.cwd()) === comparable(expectedFrontend)
    const python = path.join(this.root, 'backend/.venv/Scripts/python.exe')
    noLinks(this.root, python)
    this.report.provenance.backend_python_inside_checkout = fs.existsSync(python) && fs.statSync(python).isFile()
    for (const file of harnessFiles) {
      try {
        const absolute = path.join(this.root, file)
        noLinks(this.root, absolute)
        const content = fs.readFileSync(absolute, 'utf8').replace(/\r\n/g, '\n')
        this.report.provenance.harness.push({ file, sha256: createHash('sha256').update(content).digest('hex') })
      } catch (error) {
        this.report.status = 'failed'
        this.addError({ message: 'Fixture source fingerprint is unavailable.' })
        this.checkpoint()
        throw publicError(error)
      }
    }
    const projects = config.projects ?? []
    const correctRuntime = config.globalTimeout === 300000 && projects.length > 0 && projects.every(project => project.use?.channel === 'chrome')
    if (!Object.values(this.report.provenance).slice(0, 3).every(value => value === true) || !correctRuntime) {
      this.report.status = 'failed'
      this.addError({ message: 'Fixture provenance or runtime does not match the expected checkout.' })
      this.checkpoint()
      throw new Error('LMWS_BROWSER_REPORT_PROVENANCE')
    }
    this.checkpoint()
    this.write('LMWS_BROWSER begin ' + inventory.length + ' tests')
  }

  row(test) {
    const row = this.rows.get(test)
    if (!row) throw new Error('LMWS_BROWSER_REPORT_UNKNOWN_TEST')
    return row
  }

  onTestBegin(test) {
    const row = this.row(test)
    if (row.status !== 'pending') throw new Error('LMWS_BROWSER_REPORT_UNEXPECTED_RETRY')
    row.status = 'running'
    row.start_ms = this.elapsed()
    this.report.active_test = row.id
    this.steps = []
    this.report.active_step = null
    this.checkpoint()
    this.write('LMWS_BROWSER start ' + row.id + '/' + this.report.total_tests + ' ' + row.title)
  }

  onStepBegin(test, _result, step) {
    if (this.report.active_test !== this.row(test).id) return
    const record = { title: safeText(step.title, 256), category: stepCategories.has(step.category) ? step.category : 'other', start_ms: this.elapsed() }
    this.steps.push({ step, record })
    this.report.active_step = record
    this.checkpoint()
  }

  onStepEnd(test, _result, step) {
    if (this.report.active_test !== this.row(test).id) return
    this.steps = this.steps.filter(entry => entry.step !== step)
    this.report.active_step = this.steps.at(-1)?.record ?? null
    this.checkpoint()
  }

  addError(error, test = null) {
    if (this.report.errors.length >= 8) this.report.errors.shift()
    const message = typeof error?.message === 'string' ? error.message : 'Unspecified Playwright error.'
    const details = typeof error?.stack === 'string' ? error.stack : message
    const file = relativeSource(this.root, error?.location?.file ?? test?.location?.file)
    const line = error?.location?.line ?? test?.location?.line
    this.report.errors.push({ test_id: test ? this.row(test).id : null, category: category(message),
      headline: safeText(message.split(/\r?\n/)[0], 300), details: safeText(details, 2000), file,
      line: Number.isInteger(line) && line > 0 ? line : null })
  }

  onTestEnd(test, result) {
    const row = this.row(test)
    if (!['passed', 'failed', 'timedOut', 'interrupted', 'skipped'].includes(result.status)) throw new Error('LMWS_BROWSER_REPORT_TEST_STATUS')
    if (!Number.isFinite(result.duration) || result.duration < 0 || result.duration > 360000) throw new Error('LMWS_BROWSER_REPORT_TIMING')
    row.status = result.status
    row.duration_ms = result.duration
    row.end_ms = this.elapsed()
    for (const error of result.errors ?? []) this.addError(error, test)
    if (['failed', 'timedOut', 'interrupted'].includes(result.status)) {
      this.report.status = 'failed'
      if (!(result.errors ?? []).length) this.addError({ message: 'Test ended with status ' + result.status + '.' }, test)
    } else if (this.report.active_test === row.id) {
      this.report.active_test = null
      this.report.active_step = null
      this.steps = []
    }
    this.checkpoint()
    this.write('LMWS_BROWSER end ' + row.id + ' ' + row.status + ' ' + row.duration_ms + 'ms')
  }

  onError(error) {
    this.report.status = 'failed'
    this.addError(error)
    this.checkpoint()
  }

  onStdOut(chunk, test, result) { this.outputBytes('stdout_bytes', chunk, test, result) }
  onStdErr(chunk, test, result) { this.outputBytes('stderr_bytes', chunk, test, result) }

  recordBackendEvent(value, test) {
    const event = backendEvent(value)
    let row = this.launchRows.get(event.launch_id)
    if (event.event === 'spawn') {
      if (row || this.launchRows.size >= 32) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
      row = { launch_id: event.launch_id, test_id: test ? this.row(test).id : this.report.active_test,
        parent_pid: event.parent_pid, child_pid: event.child_pid, app_import: event.app_import,
        interpreter_class: event.interpreter_class, cwd_class: event.cwd_class,
        offline_guard: event.offline_guard, guard_env: { ...event.guard_env },
        spawn_utc: event.at_utc, spawn_process_ms: event.process_elapsed_ms,
        first_probe_ms: null, ready_ms: null, last_probe_ms: null, last_probe_category: 'no_probe',
        exit_ms: null, close_ms: null, exit_code: null, signal: null, spawn_error: null,
        overlap_count: 0, stdout_categories: [], stderr_categories: [], ambiguous_output: false,
        stdout_samples: [], stderr_samples: [], reported_server_pid: null }
      this.launchRows.set(event.launch_id, row)
      this.report.backend_launches.push(row)
    } else {
      if (!row || row.parent_pid !== event.parent_pid || row.child_pid !== event.child_pid ||
          event.process_elapsed_ms < row.spawn_process_ms) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
      if (event.event === 'first_probe') row.first_probe_ms ??= event.process_elapsed_ms
      if (event.event === 'probe') {
        row.last_probe_ms = event.process_elapsed_ms
        row.last_probe_category = event.category
      }
      if (event.event === 'ready') {
        row.ready_ms ??= event.process_elapsed_ms
        row.last_probe_ms = event.process_elapsed_ms
        row.last_probe_category = 'ready'
      }
      if (event.event === 'spawn_error') row.spawn_error = event.category
      if (event.event === 'overlap') row.overlap_count++
      if (event.event === 'exit' || event.event === 'close') {
        row[event.event + '_ms'] = event.process_elapsed_ms
        row.exit_code = event.exit_code
        row.signal = event.signal
        row.last_probe_category = event.last_probe_category
        row.ready_ms ??= event.ready_process_ms
      }
    }
    return row
  }

  backendOutput(field, text, test, result) {
    if (!this.report.backend_launches) return false
    let changed = false
    const key = field + ':' + (result?.workerIndex ?? 'unknown')
    const combined = (this.diagnosticBuffers.get(key) ?? '') + text
    const lines = combined.split(/\r?\n/)
    let remainder = lines.pop()
    if (remainder.length > 8192) {
      if (remainder.startsWith(backendPrefix)) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
      remainder = ''
    }
    this.diagnosticBuffers.set(key, remainder)
    for (const line of lines) {
      if (line.startsWith(backendPrefix)) {
        if (line.length > 8192) throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC')
        try { this.recordBackendEvent(JSON.parse(line.slice(backendPrefix.length)), test) }
        catch { throw new Error('LMWS_BROWSER_REPORT_BACKEND_DIAGNOSTIC') }
        changed = true
        continue
      }
      const testId = test ? this.row(test).id : this.report.active_test
      const candidates = [...this.launchRows.values()].filter(row => row.close_ms === null && row.test_id === testId)
      const categories = {
        server_process_started: /Started server process \[\d+\]/,
        waiting_for_application_startup: /Waiting for application startup/,
        application_startup_complete: /Application startup complete/,
        uvicorn_running: /Uvicorn running/,
        shutting_down: /Shutting down/,
        waiting_for_application_shutdown: /Waiting for application shutdown/,
        application_shutdown_complete: /Application shutdown complete/,
        server_process_finished: /Finished server process/,
        import_error: /\b(?:ImportError|ModuleNotFoundError)\b/,
        permission_error: /\bPermissionError\b/,
        os_error: /\bOSError\b/,
        address_in_use: /(?:10048|EADDRINUSE|address already in use)/i,
        offline_blocked: /LMWS_EXTERNAL_NETWORK_BLOCKED/,
        traceback: /Traceback \(most recent call last\)/,
      }
      const observed = Object.entries(categories).filter(([, expression]) => expression.test(line)).map(([name]) => name)
      const sample = /^(?:INFO|WARNING|ERROR):\s|^[A-Z][A-Za-z]*(?:Error|Exception):/.test(line) &&
        !/\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) \/api\//.test(line) ? safeText(line, 300) : null
      if ((!observed.length && !sample) || !candidates.length) continue
      for (const row of candidates) {
        if (candidates.length !== 1) row.ambiguous_output = true
        const target = row[field === 'stdout_bytes' ? 'stdout_categories' : 'stderr_categories']
        for (const category of observed) if (!target.includes(category)) target.push(category)
        // Inherited output belongs to the worker context. Preserve summaries
        // only with one active owned launch; overlapping launches stay explicit.
        if (sample && candidates.length === 1) {
          const samples = row[field === 'stdout_bytes' ? 'stdout_samples' : 'stderr_samples']
          if (!samples.includes(sample)) {
            if (samples.length === 4) samples.splice(2, 1)
            samples.push(sample)
          }
        }
        const serverPid = /Started server process \[(\d+)\]/.exec(line)
        if (serverPid && candidates.length === 1 && positivePid(Number(serverPid[1]))) row.reported_server_pid = Number(serverPid[1])
      }
      changed = true
    }
    return changed
  }

  outputBytes(field, chunk, test, result) {
    this.report.io[field] += Buffer.byteLength(chunk)
    if (this.report.io[field] > 8388608) throw new Error('LMWS_BROWSER_REPORT_OUTPUT_SIZE')
    const text = Buffer.isBuffer(chunk) ? chunk.toString('utf8') : chunk
    const markers = {
      backend_started: /Uvicorn running|Application startup complete/,
      backend_ready: /GET \/api\/health[^\r\n]*200/,
      backend_stopped: /Application shutdown complete|Finished server process/,
      connection_refused: /ECONNREFUSED/,
      connection_reset: /ECONNRESET/,
      readiness_failure: /Backend readiness timed out|Backend startup failed/,
      external_blocked: /LMWS_EXTERNAL_NETWORK_BLOCKED/,
    }
    let changed = this.backendOutput(field, text, test, result)
    for (const [name, pattern] of Object.entries(markers)) {
      if (pattern.test(text) && !this.report.io.markers.includes(name)) {
        this.report.io.markers.push(name)
        changed = true
      }
    }
    // New diagnostic categories are persisted immediately; ordinary verbose HTTP
    // output updates only bounded counters until the next framework checkpoint.
    if (changed) this.checkpoint()
  }

  onEnd(result) {
    if (!['passed', 'failed', 'timedout', 'interrupted'].includes(result.status)) throw new Error('LMWS_BROWSER_REPORT_STATUS')
    this.report.status = result.status
    if (result.status !== 'passed') {
      for (const row of this.report.tests) {
        if (row.status === 'running') {
          row.status = 'interrupted'
          row.end_ms = this.elapsed()
          row.duration_ms = row.end_ms - row.start_ms
        }
      }
      if (!this.report.errors.length) this.addError({ message: result.status === 'timedout'
        ? 'Global browser timeout reached.' : 'Browser run ended with status ' + result.status + '.' })
    } else {
      if (this.report.errors.length || this.report.tests.some(row => !['passed', 'skipped'].includes(row.status))) {
        this.report.status = 'failed'
        this.checkpoint()
        throw new Error('LMWS_BROWSER_REPORT_INCONSISTENT_PASS')
      }
      this.report.active_test = null
      this.report.active_step = null
    }
    this.checkpoint()
    this.write('LMWS_BROWSER finish ' + this.report.status + ' ' + this.report.elapsed_ms + 'ms')
  }
}

ProgressReporter.safeText = safeText
ProgressReporter.validateBackendDiagnostic = backendEvent
module.exports = ProgressReporter
