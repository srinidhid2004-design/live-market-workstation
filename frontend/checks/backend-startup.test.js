import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { createRequire } from 'node:module'
import { dirname, join, resolve, delimiter } from 'node:path'
import test from 'node:test'

const require = createRequire(import.meta.url)
const { install, prefix } = require('../../scripts/backend-startup.cjs')
const root = resolve('diagnostic-fixture')
const guard = dirname(require.resolve('../../scripts/offline/node.cjs'))

function harness(extraEnv = {}) {
  const events = [], calls = [], children = [], requests = []
  let time = 100
  const env = { LMWS_TEST_OFFLINE: '1', LMWS_BACKEND_DIAGNOSTICS: '1', LMWS_CHECKOUT_ROOT: root, ...extraEnv }
  const childProcess = { spawn(...args) {
    calls.push(args)
    const child = Object.assign(new EventEmitter(), { pid: 200 + children.length })
    children.push(child); return child
  } }
  const http = { get(...args) {
    calls.push(args)
    const request = new EventEmitter()
    if (typeof args[2] === 'function') request.on('response', args[2])
    requests.push(request); return request
  } }
  const options = { env, childProcess, http, now: () => time,
    utc: () => '2026-12-08T15:00:00.000Z', id: () => String(children.length + 1).padStart(32, '0'),
    parentPid: 100, write: line => { assert(line.startsWith(prefix)); events.push(JSON.parse(line.slice(prefix.length))) } }
  const enabled = install(options)
  const settings = { cwd: join(root, 'backend'), stdio: ['ignore', 'inherit', 'inherit'],
    windowsHide: true, env: { LMWS_TEST_OFFLINE: '1', PYTHONPATH: guard + delimiter + 'unchanged',
      NODE_OPTIONS: '--require="' + join(guard, 'node.cjs').replaceAll('\\', '/') + '"' } }
  const argv = ['-B', '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000']
  return { events, calls, children, requests, enabled, env, childProcess, http, options, argv, settings,
    tick: value => { time += value },
    spawn: (command = join(root, 'backend/.venv/Scripts/python.exe'), config = settings) => childProcess.spawn(command, argv, config),
    probe: (body = '{"status":"healthy"}', statusCode = 200) => {
      const request = http.get('http://127.0.0.1:8000/api/health', { agent: false }, response => response.on('data', () => {}))
      const response = Object.assign(new EventEmitter(), { statusCode })
      request.emit('response', response); response.emit('data', Buffer.from(body)); response.emit('end')
      return request
    } }
}

test('observer is opt-in and never changes ordinary or unguarded startup', () => {
  for (const env of [{ LMWS_BACKEND_DIAGNOSTICS: '0' }, { LMWS_TEST_OFFLINE: '0' }, { LMWS_CHECKOUT_ROOT: '' }]) {
    const h = harness(env)
    assert.equal(h.enabled, false); h.spawn(); assert.deepEqual(h.events, [])
  }
})

test('owned launch and exact health result preserve every original call and inherited stream', () => {
  const h = harness(), child = h.spawn()
  assert.equal(h.calls[0][1], h.argv); assert.equal(h.calls[0][2], h.settings)
  assert.deepEqual(h.settings.stdio, ['ignore', 'inherit', 'inherit'])
  h.tick(250); h.probe(); h.tick(100); child.emit('exit', 0, null); child.emit('close', 0, null)
  assert.deepEqual(h.events.map(row => row.event), ['spawn', 'first_probe', 'ready', 'exit', 'close'])
  assert.equal(h.events[0].interpreter_class, 'checkout_venv_python')
  assert.equal(h.events[0].cwd_class, 'checkout_backend')
  assert.deepEqual(h.events[0].guard_env, { python_guard: true, node_guard: true })
  assert.equal(h.events[2].http_status, 200); assert.equal(h.events[2].exact_body, true)
  assert.equal(h.events[3].exit_code, 0); assert.equal(h.events[4].last_probe_category, 'ready')
  assert(!JSON.stringify(h.events).includes(root))
})

test('cold startup measurements do not change readiness deadlines or schedule work', () => {
  const h = harness(); h.spawn(); h.tick(11_500); h.probe()
  assert.equal(h.events.find(row => row.event === 'ready').process_elapsed_ms - h.events[0].process_elapsed_ms, 11_500)
  assert.equal(h.calls.length, 2)
})

test('probe errors are classified and bounded while exact response body remains required', () => {
  const h = harness(); h.spawn()
  for (let index = 0; index < 100; index++) {
    const request = h.http.get('http://127.0.0.1:8000/api/health', {}, () => {})
    request.emit('error', { code: 'ECONNREFUSED', message: 'never retain private detail' })
  }
  assert.equal(h.events.filter(row => row.event === 'probe').length, 1)
  h.probe('{"status":"wrong"}'); h.probe('{"status":"healthy"}', 500)
  assert.equal(h.events.some(row => row.event === 'ready'), false)
  assert.deepEqual(h.events.filter(row => row.event === 'probe').map(row => row.category), ['ECONNREFUSED', 'unexpected_health_body', 'http_status'])
  h.probe(); assert.equal(h.events.at(-1).event, 'ready')
  assert(!JSON.stringify(h.events).includes('never retain'))
})

test('early child errors and exits preserve original events without changing ownership', () => {
  const h = harness(), child = h.spawn()
  child.emit('error', { code: 'ENOENT', message: 'private location' }); child.emit('exit', 86, null); child.emit('close', 86, null)
  assert.equal(h.events[1].category, 'ENOENT'); assert.equal(h.events[2].exit_code, 86)
  assert.equal(h.events.at(-1).last_probe_category, 'no_probe')
  assert(!JSON.stringify(h.events).includes('private location'))
})

test('simultaneous owned launches are reported but exited children create no false overlap', () => {
  const h = harness(), first = h.spawn(); h.spawn()
  assert.equal(h.events.find(row => row.event === 'overlap').previous_child_pid, first.pid)
  h.children.forEach(child => child.emit('exit', 0, null)); h.spawn()
  assert.equal(h.events.filter(row => row.event === 'overlap').length, 1)
})

test('wrong interpreter or cwd is diagnosed without redirecting the child', () => {
  const h = harness(), settings = { ...h.settings, cwd: resolve('elsewhere') }
  h.spawn(join(root, 'different/python.exe'), settings)
  assert.equal(h.events[0].interpreter_class, 'other'); assert.equal(h.events[0].cwd_class, 'other')
  assert.equal(h.calls[0][2], settings)
  h.childProcess.spawn('unrelated.exe', ['private-argument'], {})
  assert.equal(h.events.length, 1)
})

test('unrelated HTTP and duplicate installation leave the original API untouched', () => {
  const h = harness(); h.spawn()
  const get = h.http.get, spawn = h.childProcess.spawn
  assert.equal(install(h.options), false); assert.equal(h.http.get, get); assert.equal(h.childProcess.spawn, spawn)
  h.http.get('http://127.0.0.1:8000/api/other', {}); assert.equal(h.events.length, 1)
})

test('observer never starts consuming a health response the caller has not consumed', () => {
  const h = harness(); h.spawn()
  const request = h.http.get('http://127.0.0.1:8000/api/health', {}, () => {})
  const response = Object.assign(new EventEmitter(), { statusCode: 200 })
  request.emit('response', response)
  assert.equal(response.listenerCount('data'), 0)
  assert.deepEqual(h.events.map(row => row.event), ['spawn', 'first_probe'])
})
