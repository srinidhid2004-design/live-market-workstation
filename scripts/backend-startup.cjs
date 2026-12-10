'use strict'

// Passive, opt-in diagnostics for the exact test-owned direct Uvicorn launch.
// Never change its arguments, environment, streams, timing, or shutdown policy.
const path = require('node:path')
const { randomUUID } = require('node:crypto')

const marker = Symbol.for('lmws.backend.startup.diagnostics')
const prefix = 'LMWS_BACKEND_DIAGNOSTIC '
const healthy = Buffer.from('{"status":"healthy"}')
const applications = new Set([
  'app.main:app', 'tests.market_feed_demo:create_demo_app',
  'tests.replay_fixture:create_replay_test_app',
  'tests.backtest_fixture:create_backtest_test_app',
  'tests.historical_fixture:create_historical_test_app',
  'tests.ai_fixture:create_ai_test_app',
  'tests.paper_fixture:create_paper_test_app', 'tests.pnl_fixture:create_pnl_test_app',
  'tests.indicator_fixture:create_indicator_test_app',
  'tests.range_fixture:create_range_test_app',
])
const networkCategories = new Set(['ECONNREFUSED', 'ECONNRESET', 'EACCES', 'ETIMEDOUT'])

function equivalent(left, right) {
  if (typeof left !== 'string' || typeof right !== 'string') return false
  const normalize = value => path.resolve(value).replaceAll('\\', '/').toLowerCase()
  return normalize(left) === normalize(right)
}

function install(options = {}) {
  const env = options.env ?? process.env
  if (env.LMWS_TEST_OFFLINE !== '1' || env.LMWS_BACKEND_DIAGNOSTICS !== '1') return false
  if (typeof env.LMWS_CHECKOUT_ROOT !== 'string' || !path.isAbsolute(env.LMWS_CHECKOUT_ROOT)) return false
  const childProcess = options.childProcess ?? require('node:child_process')
  const http = options.http ?? require('node:http')
  if (childProcess[marker]) return false
  childProcess[marker] = true
  const root = path.resolve(env.LMWS_CHECKOUT_ROOT)
  const expectedPython = path.join(root, 'backend/.venv/Scripts/python.exe')
  const expectedCwd = path.join(root, 'backend')
  const guard = path.join(__dirname, 'offline')
  const now = options.now ?? (() => Math.round(performance.now()))
  const utc = options.utc ?? (() => new Date().toISOString())
  const id = options.id ?? (() => randomUUID().replaceAll('-', ''))
  const write = options.write ?? (line => process.stdout.write(line + '\n'))
  const parentPid = options.parentPid ?? process.pid
  const active = new Set()
  let launchCount = 0, eventCount = 0

  function emit(record, event, values = {}) {
    if (++eventCount > 512) return
    write(prefix + JSON.stringify({ schema_version: 1, event, launch_id: record.id,
      parent_pid: parentPid, child_pid: record.child?.pid ?? null,
      at_utc: utc(), process_elapsed_ms: now(), ...values }))
  }

  const originalSpawn = childProcess.spawn
  childProcess.spawn = function (...args) {
    const [command, argv, settings = {}] = args
    const relevant = typeof command === 'string' && path.basename(command).toLowerCase() === 'python.exe'
      && Array.isArray(argv) && argv[0] === '-B' && argv[1] === '-m' && argv[2] === 'uvicorn'
      && typeof argv[3] === 'string' && applications.has(argv[3])
    if (!relevant || launchCount >= 64) return originalSpawn.apply(this, args)
    launchCount += 1
    const record = { id: id(), child: null, exited: false, ready: null,
      firstProbe: false, lastProbe: 'no_probe' }
    const spawnUtc = utc(), spawnTime = now()
    try { record.child = originalSpawn.apply(this, args) } catch (error) {
      emit(record, 'spawn_error', { category: ['ENOENT', 'EACCES', 'EINVAL'].includes(error.code) ? error.code : 'spawn_error' })
      throw error
    }
    const childEnv = settings.env ?? env
    emit(record, 'spawn', { at_utc: spawnUtc, process_elapsed_ms: spawnTime,
      app_import: argv[3], interpreter_class: equivalent(command, expectedPython) ? 'checkout_venv_python' : 'other',
      cwd_class: equivalent(settings.cwd, expectedCwd) ? 'checkout_backend' : 'other', offline_guard: true,
      guard_env: {
        python_guard: String(childEnv.PYTHONPATH ?? '').split(path.delimiter).some(value => equivalent(value, guard)),
        node_guard: String(childEnv.NODE_OPTIONS ?? '').replaceAll('\\', '/').toLowerCase()
          .includes(path.join(guard, 'node.cjs').replaceAll('\\', '/').toLowerCase()),
      } })
    for (const previous of active) {
      if (!previous.exited && previous.child?.pid) emit(record, 'overlap', { previous_child_pid: previous.child.pid })
    }
    active.add(record)
    const outcome = (event, code, signal) => {
      if (event === 'exit') record.exited = true
      if (event === 'close') { record.exited = true; active.delete(record) }
      emit(record, event, { exit_code: Number.isInteger(code) ? code : null,
        signal: signal == null ? null : ['SIGTERM', 'SIGKILL', 'SIGINT', 'SIGABRT'].includes(signal) ? signal : 'other',
        last_probe_category: record.lastProbe, ready_process_ms: record.ready })
    }
    record.child.on('error', error => emit(record, 'spawn_error', {
      category: ['ENOENT', 'EACCES', 'EINVAL'].includes(error.code) ? error.code : 'spawn_error',
    }))
    record.child.once('exit', (code, signal) => outcome('exit', code, signal))
    record.child.once('close', (code, signal) => outcome('close', code, signal))
    return record.child
  }

  const originalGet = http.get
  http.get = function (...args) {
    const record = [...active].at(-1)
    // Observe the helper's fixed URL only, never arbitrary application traffic.
    if (!record || record.exited || record.ready !== null || args[0] !== 'http://127.0.0.1:8000/api/health'
        || typeof args[2] !== 'function') {
      return originalGet.apply(this, args)
    }
    if (!record.firstProbe) { record.firstProbe = true; emit(record, 'first_probe') }
    const request = originalGet.apply(this, args)
    const reportProbe = (category, status) => {
      if (record.ready !== null || category === record.lastProbe) return
      record.lastProbe = category
      emit(record, 'probe', { category, ...(Number.isInteger(status) ? { http_status: status } : {}) })
    }
    const failure = error => reportProbe(args[1]?.signal?.aborted ? 'request_timeout'
      : networkCategories.has(error.code) ? error.code : 'local_http_error')
    request.on('error', failure)
    request.on('response', response => {
      if (response.statusCode !== 200) { reportProbe('http_status', response.statusCode); return }
      // Node registers get's callback first. Observe only a body the helper is
      // already consuming; this listener must never start a response flowing.
      if (response.listenerCount('data') === 0) return
      let length = 0, matches = true
      response.on('error', failure)
      response.on('data', chunk => {
        if (!Buffer.isBuffer(chunk) || length + chunk.length > healthy.length
            || !chunk.equals(healthy.subarray(length, length + chunk.length))) matches = false
        length += chunk.length
      })
      response.on('end', () => {
        if (!matches || length !== healthy.length) { reportProbe('unexpected_health_body'); return }
        if (record.ready !== null) return
        record.ready = now(); record.lastProbe = 'ready'
        emit(record, 'ready', { http_status: 200, exact_body: true })
      })
    })
    return request
  }
  if (!options.childProcess && !options.http) require('node:module').syncBuiltinESMExports()
  return true
}

exports.install = install
exports.prefix = prefix
