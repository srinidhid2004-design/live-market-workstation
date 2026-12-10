import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createContext, SourceTextModule, SyntheticModule } from 'node:vm'

const helperUrl = new URL('../tests/backend-service.js', import.meta.url)
const helperSource = await readFile(helperUrl, 'utf8')

class Clock {
  now = 0
  nextId = 0
  timers = new Map()

  setTimeout = (callback, milliseconds) => {
    const id = ++this.nextId
    this.timers.set(id, { callback, at: this.now + milliseconds })
    return id
  }

  clearTimeout = id => this.timers.delete(id)

  async settle(promise) {
    let failure
    let finished = false
    promise.then(() => { finished = true }, error => { failure = error; finished = true })
    for (let turn = 0; turn < 100; turn++) {
      // Drain promise continuations before advancing the next virtual timer.
      for (let microtask = 0; microtask < 20; microtask++) await Promise.resolve()
      if (finished) {
        if (failure) throw failure
        return
      }
      const next = [...this.timers].sort((a, b) => a[1].at - b[1].at)[0]
      assert.ok(next, 'Cleanup must have a bounded timer or a process event')
      const [id, timer] = next
      this.timers.delete(id)
      this.now = timer.at
      timer.callback()
    }
    throw new Error('Simulated cleanup exceeded its test guard')
  }
}

async function harness({
  treeFails = false, fallback = 'closes', port = 'closed', racedExit = false,
  closesDespiteFallbackFailure = false, boundedPortTimeout = false, holdHealth = false,
  readyAt = 0, healthResult = 'healthy', exitDuringHealth = false,
} = {}) {
  const clock = new Clock()
  const calls = []
  let child
  let firstPortCheck
  const pendingHealth = []
  const healthCalls = []
  const close = () => { child.exitCode = 0; child.emit('close', 0) }
  const context = createContext({
    Buffer, URL, queueMicrotask,
    AbortSignal: { timeout: milliseconds => ({ aborted: false, milliseconds }) },
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    performance: { now: () => clock.now },
    process: { platform: 'win32', env: {} },
  })
  const imports = {
    'node:child_process': {
      spawn(command, args, options) {
        calls.push({ action: 'spawn', command, args, options })
        child = new EventEmitter()
        Object.assign(child, { pid: 24680, exitCode: null, signalCode: null })
        child.kill = signal => {
          calls.push({ action: 'fallback', target: child, signal })
          assert.equal(signal, 'SIGKILL')
          if (closesDespiteFallbackFailure) clock.setTimeout(close, 3500)
          if (fallback === 'throws') throw new Error('Simulated child-handle failure')
          if (fallback === 'returns false') return false
          if (fallback === 'closes') clock.setTimeout(close, 3500)
          return true
        }
        return child
      },
      execFileSync(command, args, options) {
        calls.push({ action: 'tree', command, args, options })
        assert.equal(command, 'taskkill.exe')
        assert.deepEqual(Array.from(args), ['/PID', String(child.pid), '/T', '/F'])
        assert.equal(options.timeout, 3000)
        assert.equal(options.windowsHide, true)
        if (racedExit) close()
        if (treeFails) throw Object.assign(new Error('Simulated tree termination failure'), { code: 'ETIMEDOUT' })
        clock.setTimeout(close, 3500)
      },
    },
    'node:http': {
      get(url, _options, callback) {
        assert.equal(url, 'http://127.0.0.1:8000/api/health')
        healthCalls.push({ at: clock.now, timeout: _options.signal.milliseconds })
        const request = new EventEmitter()
        const deliver = outcome => {
          if (typeof outcome === 'string' && outcome !== 'healthy') {
            request.emit('error', Object.assign(new Error('Simulated health refusal'), { code: outcome }))
            return
          }
          const response = new EventEmitter()
          response.statusCode = typeof outcome === 'object' ? outcome.status : 200
          response.destroy = () => {}
          callback(response)
          response.emit('data', Buffer.from(typeof outcome === 'object' ? outcome.body : '{"status":"healthy"}'))
          response.emit('end')
        }
        if (holdHealth) pendingHealth.push(deliver)
        else if (readyAt > clock.now) {
          const milliseconds = Math.min(1000, _options.signal.milliseconds, readyAt - clock.now)
          clock.setTimeout(() => deliver(clock.now >= readyAt ? healthResult : 'ECONNREFUSED'), milliseconds)
        } else queueMicrotask(() => {
          if (exitDuringHealth) { child.exitCode = 1; child.emit('exit', 1); child.emit('close', 1) }
          deliver(healthResult)
        })
        return request
      },
    },
    'node:net': {
      createConnection(options) {
        firstPortCheck ??= clock.now
        calls.push({ action: 'port', options, at: clock.now })
        assert.notEqual(child.exitCode, null, 'Check the port only after owned-child closure')
        assert.equal(options.host, '127.0.0.1')
        assert.equal(options.port, 8000)
        const expectedTimeout = boundedPortTimeout ? Math.min(1000, 5000 - (clock.now - firstPortCheck)) : 1000
        assert.equal(options.timeout, expectedTimeout)
        const socket = new EventEmitter()
        socket.destroy = error => {
          if (error) queueMicrotask(() => socket.emit('error', error))
        }
        queueMicrotask(() => {
          const result = typeof port === 'function' ? port(clock.now - firstPortCheck) : port
          if (result === 'open') socket.emit('connect')
          else if (result === 'timeout') clock.setTimeout(() => socket.emit('timeout'), options.timeout)
          else socket.emit('error', Object.assign(new Error('Simulated port result'), {
            code: result === 'closed' ? 'ECONNREFUSED' : result === 'network-timeout' ? 'ETIMEDOUT' : 'EACCES',
          }))
        })
        return socket
      },
    },
    'node:path': { join },
    'node:timers/promises': { setTimeout: milliseconds => new Promise(resolve => clock.setTimeout(resolve, milliseconds)) },
    'node:url': { fileURLToPath },
  }
  const module = new SourceTextModule(helperSource, {
    context,
    initializeImportMeta(meta) { meta.url = helperUrl.href },
  })
  await module.link(name => {
    assert.ok(imports[name], 'Only explicit helper dependencies may load')
    const values = imports[name]
    return new SyntheticModule(Object.keys(values), function () {
      for (const [key, value] of Object.entries(values)) this.setExport(key, value)
    }, { context })
  })
  await module.evaluate()
  const service = module.namespace.backendService()
  return {
    calls, clock, close, healthCalls,
    exit: () => { child.exitCode = 1; child.emit('exit', 1); child.emit('close', 1) },
    failSpawn: () => {
      child.pid = undefined
      child.exitCode = 1
      child.emit('error', Object.assign(new Error('Simulated launch refusal'), { code: 'EACCES' }))
      child.emit('close', 1)
    },
    startupListeners: () => ({ exit: child.listenerCount('exit'), error: child.listenerCount('error') }),
    start: () => clock.settle(service.startBackend()),
    stop: () => clock.settle(service.stopBackend()),
    startRaw: () => service.startBackend(),
    stopRaw: () => service.stopBackend(),
    releaseHealth: outcome => {
      assert.equal(pendingHealth.length, 1)
      pendingHealth.shift()(outcome)
    },
    fallbackTargetsOwnedChild: () => calls.filter(call => call.action === 'fallback').every(call => call.target === child),
  }
}

test('process-tree termination succeeds without exact-child fallback', async () => {
  const run = await harness()
  await run.start()
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
  assert.equal(run.clock.now, 3500)
  await run.stop()
  assert.equal(run.calls.length, 3)
})

test('tree failure uses the exact spawned child handle and waits for closure', async () => {
  const run = await harness({ treeFails: true })
  await run.start()
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'fallback', 'port'])
  assert.ok(run.fallbackTargetsOwnedChild())
  assert.equal(run.clock.now, 3500)
})

for (const fallback of ['throws', 'returns false']) {
  test(`both termination methods fail when the child handle ${fallback}`, async () => {
    const run = await harness({ treeFails: true, fallback })
    await run.start()
    await assert.rejects(run.stop(), /Could not stop the owned backend process tree/)
    assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'fallback'])
    assert.ok(run.fallbackTargetsOwnedChild())
    assert.equal(run.clock.now, 5000)
  })

  test(`a concurrent exit is confirmed even when the child handle ${fallback}`, async () => {
    const run = await harness({ treeFails: true, fallback, closesDespiteFallbackFailure: true })
    await run.start()
    await run.stop()
    assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'fallback', 'port'])
    assert.ok(run.fallbackTargetsOwnedChild())
    assert.equal(run.clock.now, 3500)
  })
}

test('a successful fallback return cannot replace actual process closure', async () => {
  const run = await harness({ treeFails: true, fallback: 'does not close' })
  await run.start()
  await assert.rejects(run.stop(), /Could not stop the owned backend process tree/)
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'fallback'])
  assert.equal(run.clock.now, 5000)
})

for (const treeFails of [false, true]) {
  test(`an open port fails cleanup after ${treeFails ? 'exact-child fallback' : 'tree termination'}`, async () => {
    const run = await harness({ treeFails, port: 'open', boundedPortTimeout: true })
    await run.start()
    await assert.rejects(run.stop(), /Port 8000 still accepts connections/)
    assert.equal(run.calls.at(-1).action, 'port')
    assert.ok(run.fallbackTargetsOwnedChild())
    assert.equal(run.clock.now, 8500)
  })
}

test('unknown port status fails cleanup', async () => {
  const run = await harness({ treeFails: true, port: 'unknown' })
  await run.start()
  await assert.rejects(run.stop(), /Simulated port result/)
  assert.equal(run.calls.at(-1).action, 'port')
})

test('already-exited child is never terminated again', async () => {
  const run = await harness()
  await run.start()
  run.close()
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'port'])
})

test('exit racing with tree termination skips the child-handle fallback', async () => {
  const run = await harness({ treeFails: true, racedExit: true })
  await run.start()
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
})

test('no child started produces no termination or network calls', async () => {
  const run = await harness()
  await run.stop()
  assert.deepEqual(run.calls, [])
})

test('a healthy probe arriving after teardown starts cannot revive retired startup', async () => {
  const run = await harness({ holdHealth: true })
  const starting = run.startRaw()
  const retired = assert.rejects(starting, /Backend startup was retired/)
  const stopping = run.stopRaw()
  run.releaseHealth('healthy')
  await run.clock.settle(Promise.all([retired, stopping]))
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
  assert.equal(run.clock.now, 3500)
})

test('a refused probe after complete teardown rejects safely without reading a cleared child', async () => {
  const run = await harness({ holdHealth: true })
  const starting = run.startRaw()
  const retired = assert.rejects(starting, /Backend startup was retired/)
  await run.stop()
  run.releaseHealth('ECONNREFUSED')
  await run.clock.settle(retired)
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
  assert.equal(run.clock.now, 3500)
})

test('a second start cannot replace an owned process awaiting explicit cleanup', async () => {
  const run = await harness()
  await run.start()
  await assert.rejects(run.start(), /already has an owned process/)
  await run.stop()
  assert.equal(run.calls.filter(call => call.action === 'spawn').length, 1)
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
})

test('simultaneous teardown callers share one owned termination and port confirmation', async () => {
  const run = await harness()
  await run.start()
  const first = run.stopRaw(), second = run.stopRaw()
  assert.equal(first, second)
  await run.clock.settle(Promise.all([first, second]))
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
  assert.equal(run.clock.now, 3500)
})

test('simultaneous teardown callers share a real cleanup failure without retrying termination', async () => {
  const run = await harness({ treeFails: true, fallback: 'does not close' })
  await run.start()
  const first = run.stopRaw(), second = run.stopRaw()
  assert.equal(first, second)
  await run.clock.settle(assert.rejects(first, /Could not stop the owned backend process tree/))
  await assert.rejects(second, /Could not stop the owned backend process tree/)
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'fallback'])
  assert.equal(run.clock.now, 5000)
})

test('a transient listener after child closure is observed closed without another termination', async () => {
  const run = await harness({ port: elapsed => elapsed < 300 ? 'open' : 'closed' })
  await run.start()
  await run.stop()
  const probes = run.calls.filter(call => call.action === 'port')
  assert.deepEqual(probes.map(call => call.at), [3500, 3600, 3700, 3800])
  assert.deepEqual(run.calls.filter(call => ['tree', 'fallback'].includes(call.action)).map(call => call.action), ['tree'])
  assert.equal(run.clock.now, 3800)
})

test('a raced process exit still waits for transient listener release without killing again', async () => {
  const run = await harness({ treeFails: true, racedExit: true, port: elapsed => elapsed < 200 ? 'open' : 'closed' })
  await run.start()
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port', 'port', 'port'])
  assert.equal(run.clock.now, 200)
})

test('a permission failure after an open result fails immediately without consuming the release budget', async () => {
  const run = await harness({ port: elapsed => elapsed === 0 ? 'open' : 'unknown' })
  await run.start()
  await assert.rejects(run.stop(), /Simulated port result/)
  assert.equal(run.clock.now, 3600)
  assert.equal(run.calls.filter(call => call.action === 'port').length, 2)
})

test('an unknown network timeout fails on its first probe without retrying', async () => {
  const run = await harness({ port: 'network-timeout' })
  await run.start()
  await assert.rejects(run.stop(), /Simulated port result/)
  assert.equal(run.clock.now, 3500)
  assert.equal(run.calls.filter(call => call.action === 'port').length, 1)
})

test('the final socket probe is clamped to the remaining release budget and a timeout fails', async () => {
  const run = await harness({
    port: elapsed => elapsed < 4900 ? 'open' : 'timeout', boundedPortTimeout: true,
  })
  await run.start()
  await assert.rejects(run.stop(), /Port 8000 shutdown check timed out/)
  assert.equal(run.clock.now, 8500)
  assert.equal(run.calls.filter(call => call.action === 'port').at(-1).options.timeout, 100)
  assert.equal(run.calls.filter(call => call.action === 'tree').length, 1)
})

test('measured readiness after ten seconds succeeds within the bounded fifteen-second startup allowance', async () => {
  const run = await harness({ readyAt: 12_482 })
  await run.start()
  assert.equal(run.clock.now, 12_482)
  assert.ok(run.healthCalls.length > 1)
  assert.equal(run.calls.filter(call => call.action === 'spawn').length, 1)
  assert.deepEqual(run.startupListeners(), { exit: 0, error: 1 })
  await run.stop()
  assert.equal(run.clock.now, 15_982)
  assert.deepEqual(run.calls.filter(call => call.action !== 'spawn').map(call => call.action), ['tree', 'port'])
})

test('readiness beyond fifteen seconds fails at the deadline and still requires owned cleanup', async () => {
  const run = await harness({ readyAt: 15_001 })
  await assert.rejects(run.start(), /readiness timed out after 15 seconds \(last probe: ECONNREFUSED\)/)
  assert.equal(run.clock.now, 15_000)
  const finalProbe = run.healthCalls.at(-1)
  assert.equal(finalProbe.at + finalProbe.timeout, 15_000)
  await assert.rejects(run.start(), /already has an owned process/)
  assert.equal(run.calls.filter(call => call.action === 'spawn').length, 1)
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
  assert.equal(run.clock.now, 18_500)
})

test('a failed readiness deadline cannot hide an owned cleanup failure or open listener', async () => {
  const run = await harness({ readyAt: 15_001, port: 'open', boundedPortTimeout: true })
  await assert.rejects(run.start(), /readiness timed out after 15 seconds/)
  await assert.rejects(run.stop(), /Port 8000 still accepts connections/)
  assert.equal(run.clock.now, 23_500)
  assert.equal(run.calls.filter(call => call.action === 'tree').length, 1)
  assert.ok(run.calls.some(call => call.action === 'port'))
})

test('a child exiting during an otherwise healthy probe fails immediately and its closure is confirmed', async () => {
  const run = await harness({ exitDuringHealth: true })
  await assert.rejects(run.start(), /Backend startup failed \(process exited/)
  assert.equal(run.clock.now, 0)
  assert.equal(run.healthCalls.length, 1)
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'port'])
})

test('an early owned exit interrupts a held health probe immediately without retaining startup listeners', async () => {
  const run = await harness({ holdHealth: true })
  const starting = run.startRaw()
  const rejected = assert.rejects(starting, /Backend startup failed \(process exited/)
  run.exit()
  await run.clock.settle(rejected)
  assert.equal(run.clock.now, 0)
  assert.equal(run.healthCalls.length, 1)
  assert.deepEqual(run.startupListeners(), { exit: 0, error: 1 })
  await run.stop()
  run.releaseHealth('healthy')
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'port'])
})

test('an abort-ignoring health response beyond the deadline cannot become successful readiness', async () => {
  const run = await harness({ holdHealth: true })
  const starting = run.startRaw()
  const rejected = assert.rejects(starting, /readiness timed out after 15 seconds/)
  run.clock.now = 15_001
  run.releaseHealth('healthy')
  await run.clock.settle(rejected)
  assert.equal(run.clock.now, 15_001)
  assert.deepEqual(run.startupListeners(), { exit: 0, error: 1 })
  await run.stop()
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
})

test('an owned launch error interrupts a held health probe without an unhandled error or a later kill', async () => {
  const run = await harness({ holdHealth: true })
  const starting = run.startRaw()
  const rejected = assert.rejects(starting, /Backend startup failed \(process launch failed/)
  run.failSpawn()
  await run.clock.settle(rejected)
  assert.equal(run.clock.now, 0)
  assert.equal(run.healthCalls.length, 1)
  assert.deepEqual(run.startupListeners(), { exit: 0, error: 0 })
  await run.stop()
  run.releaseHealth('healthy')
  assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'port'])
})

for (const [label, healthResult, category] of [
  ['HTTP status', { status: 503, body: '{"status":"healthy"}' }, 'HTTP 503'],
  ['health body', { status: 200, body: '{"status":"wrong"}' }, 'unexpected health body'],
  ['truncated health body', { status: 200, body: '{"status":' }, 'unexpected health body'],
  ['access denial', 'EACCES', 'EACCES'],
  ['unknown local failure', 'UNEXPECTED', 'local HTTP error'],
]) {
  test(`invalid ${label} fails the first readiness probe without spending the longer allowance`, async () => {
    const run = await harness({ healthResult })
    await assert.rejects(run.start(), error => error.message.includes('invalid health probe') && error.message.includes(category))
    assert.equal(run.clock.now, 0)
    assert.equal(run.healthCalls.length, 1)
    await run.stop()
    assert.deepEqual(run.calls.map(call => call.action), ['spawn', 'tree', 'port'])
    assert.equal(run.clock.now, 3500)
  })
}
