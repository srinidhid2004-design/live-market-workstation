import { execFileSync, spawn } from 'node:child_process'
import { get } from 'node:http'
import { createConnection } from 'node:net'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

export const backendDir = fileURLToPath(new URL('../../backend/', import.meta.url))
export const python = join(backendDir, '.venv', 'Scripts', 'python.exe')
export const healthUrl = 'http://127.0.0.1:8000/api/health'
const healthyBody = Buffer.from('{"status":"healthy"}')
const networkErrors = new Set(['ECONNREFUSED', 'ECONNRESET', 'EACCES', 'ETIMEDOUT'])
const retryableReadiness = new Set(['ECONNREFUSED', 'ECONNRESET', 'ETIMEDOUT', 'request timeout'])
// Windows tree termination can finish before Node receives the owned child's close event.
const backendCloseTimeout = 5000
const openPortMessage = 'Port 8000 still accepts connections.'

function healthProbe(milliseconds) {
  return new Promise(resolve => {
    const signal = AbortSignal.timeout(milliseconds)
    const fail = error => resolve(signal.aborted ? 'request timeout' : (
      networkErrors.has(error.code) ? error.code : 'local HTTP error'
    ))
    const request = get(healthUrl, { agent: false, signal }, response => {
      response.on('error', fail)
      if (response.statusCode !== 200) {
        resolve(`HTTP ${response.statusCode}`)
        response.destroy()
        return
      }
      let offset = 0
      response.on('data', chunk => {
        const end = offset + chunk.length
        if (end > healthyBody.length || !chunk.equals(healthyBody.subarray(offset, end))) {
          resolve('unexpected health body')
          response.destroy()
          return
        }
        offset = end
      })
      response.on('end', () => resolve(offset === healthyBody.length ? null : 'unexpected health body'))
    })
    request.on('error', fail)
  })
}

function waitForClose(closed, milliseconds) {
  let timer
  const deadline = new Promise(resolve => { timer = setTimeout(() => resolve(false), milliseconds) })
  return Promise.race([closed, deadline]).finally(() => clearTimeout(timer))
}

export function assertBackendPortClosed(timeout = 1000) {
  return new Promise((resolve, reject) => {
    const socket = createConnection({ host: '127.0.0.1', port: 8000, timeout })
    socket.once('connect', () => {
      socket.destroy()
      reject(new Error(openPortMessage))
    })
    socket.once('timeout', () => socket.destroy(new Error('Port 8000 shutdown check timed out.')))
    socket.once('error', error => {
      if (['ECONNREFUSED', 'ECONNRESET'].includes(error.code)) resolve()
      else reject(error)
    })
  })
}

async function waitForBackendPortClosed() {
  const deadline = performance.now() + backendCloseTimeout
  let lastOpenError = new Error(openPortMessage)
  while (performance.now() < deadline) {
    const remaining = Math.floor(deadline - performance.now())
    if (remaining <= 0) break
    try {
      await assertBackendPortClosed(Math.min(1000, remaining))
      return
    } catch (error) {
      if (error.message !== openPortMessage) throw error
      lastOpenError = error
    }
    const pause = Math.min(100, deadline - performance.now())
    if (pause > 0) await delay(pause)
  }
  throw lastOpenError
}

export function backendService(app = 'app.main:app', extraArgs = [], extraEnv = {}, options = {}) {
  let child
  let closed
  let stopping
  let generation = 0
  // Clean-checkout measurement: exact health arrived at 12.482 seconds.
  // This bounds test-process readiness, independently of Playwright assertions.
  const startupTimeout = options.startupTimeout ?? 15_000

  async function startBackend() {
    if (child || stopping) throw new Error('The test backend already has an owned process.')
    const startupGeneration = ++generation
    const ownedChild = spawn(python, [
      '-B', '-m', 'uvicorn', app, ...extraArgs,
      '--host', '127.0.0.1', '--port', '8000', '--timeout-graceful-shutdown', '2',
    ], {
      cwd: backendDir, stdio: ['ignore', 'inherit', 'inherit'], windowsHide: true,
      env: { ...process.env, ...extraEnv },
    })
    child = ownedChild
    closed = new Promise(resolve => ownedChild.once('close', () => resolve(true)))
    let spawnFailed = false
    ownedChild.once('error', () => { spawnFailed = true })
    let lastError = 'no health response'
    const assertCurrentStartup = () => {
      if (generation !== startupGeneration || child !== ownedChild) throw new Error('Backend startup was retired.')
      if (spawnFailed || ownedChild.exitCode !== null || ownedChild.signalCode !== null) {
        const reason = spawnFailed ? 'process launch failed' : 'process exited'
        throw new Error(`Backend startup failed (${reason}, last probe: ${lastError}).`)
      }
    }
    const deadline = performance.now() + startupTimeout
    let notifyFailure
    const processFailed = new Promise(resolve => { notifyFailure = () => resolve(null) })
    ownedChild.once('exit', notifyFailure)
    ownedChild.once('error', notifyFailure)
    try {
      while (performance.now() < deadline) {
        assertCurrentStartup()
        const remaining = Math.ceil(deadline - performance.now())
        if (remaining <= 0) break
        const result = await Promise.race([healthProbe(Math.min(1000, remaining)), processFailed])
        assertCurrentStartup()
        if (result === null) {
          if (performance.now() < deadline) return
          break
        }
        lastError = result
        if (!retryableReadiness.has(result)) throw new Error(`Backend startup failed (invalid health probe, last probe: ${lastError}).`)
        const wait = Math.min(100, deadline - performance.now())
        if (wait > 0) await delay(wait)
      }
      assertCurrentStartup()
      throw new Error(`Backend readiness timed out after ${startupTimeout / 1000} seconds (last probe: ${lastError}).`)
    } finally {
      ownedChild.removeListener('exit', notifyFailure)
      ownedChild.removeListener('error', notifyFailure)
    }
  }

  async function stopOwnedBackend(ownedChild, ownedClosed) {
    const running = ownedChild.pid && ownedChild.exitCode === null && ownedChild.signalCode === null
    if (running) {
      if (process.platform === 'win32') {
        // Node cannot reliably signal a hidden Windows venv interpreter through its launcher.
        try {
          execFileSync('taskkill.exe', ['/PID', String(ownedChild.pid), '/T', '/F'], {
            stdio: 'ignore', windowsHide: true, timeout: 3000,
          })
        } catch {
          if (ownedChild.exitCode === null && ownedChild.signalCode === null) {
            try {
              ownedChild.kill('SIGKILL')
            } catch {
              // A raced exit still requires the close event and port confirmation below.
            }
          }
          if (!await waitForClose(ownedClosed, backendCloseTimeout)) throw new Error('Could not stop the owned backend process tree.')
        }
      } else {
        ownedChild.kill('SIGTERM')
        if (!await waitForClose(ownedClosed, 4000)) ownedChild.kill('SIGKILL')
      }
    }
    if (!await waitForClose(ownedClosed, backendCloseTimeout)) throw new Error('The test backend did not exit.')
    await waitForBackendPortClosed()
    if (child === ownedChild) { child = undefined; closed = undefined }
  }

  function stopBackend() {
    if (stopping) return stopping
    const ownedChild = child
    const ownedClosed = closed
    if (!ownedChild) return Promise.resolve()
    generation += 1
    stopping = stopOwnedBackend(ownedChild, ownedClosed).finally(() => { stopping = undefined })
    return stopping
  }

  return { startBackend, stopBackend }
}
