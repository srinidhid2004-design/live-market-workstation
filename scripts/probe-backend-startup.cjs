/* Diagnostic only: run the selected checkout's unchanged owned-backend helper. */
'use strict'
const { execFileSync } = require('node:child_process')
const { mkdtemp, rm, rmdir, realpath } = require('node:fs/promises')
const { get } = require('node:http')
const path = require('node:path')
const { setTimeout: delay } = require('node:timers/promises')
const { pathToFileURL } = require('node:url')

const summaryPrefix = 'LMWS_STARTUP_PROBE_SUMMARY '
const expectedBody = '{"status":"healthy"}'

function category(error) {
  if (/readiness timed out/.test(error?.message ?? '')) return 'readiness_timed_out'
  if (/process exited/.test(error?.message ?? '')) return 'process_exited'
  if (/process launch failed/.test(error?.message ?? '')) return 'process_launch_failed'
  return 'diagnostic_failed'
}

function healthy(milliseconds) {
  return new Promise(resolve => {
    const request = get('http://127.0.0.1:8000/api/health', {
      agent: false, signal: AbortSignal.timeout(milliseconds),
    }, response => {
      let body = ''
      response.on('error', () => resolve(false))
      response.on('data', chunk => {
        body += chunk.toString('utf8')
        if (body.length > expectedBody.length) response.destroy()
      })
      response.on('end', () => resolve(response.statusCode === 200 && body === expectedBody))
    })
    request.on('error', () => resolve(false))
  })
}

async function main(root) {
  if (process.env.LMWS_TEST_OFFLINE !== '1' || process.env.LMWS_BACKEND_DIAGNOSTICS !== '1') {
    throw new Error('startup_diagnostics_require_offline_guard')
  }
  root = await realpath(root)
  const backend = path.join(root, 'backend')
  const helper = await import(pathToFileURL(path.join(root, 'frontend/tests/backend-service.js')).href)
  if (path.resolve(helper.backendDir) !== backend || path.resolve(helper.python) !== path.join(backend, '.venv/Scripts/python.exe')) {
    throw new Error('startup_helper_context_mismatch')
  }
  const summary = { schema_version: 1, status: 'passed', observation_bound_ms: 30000, cases: [] }
  for (const kind of ['synthetic', 'recorded', 'historical']) {
    let directory, service
    const row = { kind, outcome: 'failed', helper_bound_ms: 15000,
      seed_ms: 0, helper_ready_ms: null, late_ready_ms: null, failure_code: null, cleanup_confirmed: false }
    try {
      let app = 'app.main:app', args = [], environment = {}
      if (kind === 'recorded') {
        directory = await mkdtemp(path.join(backend, 'market-feed-smoke-startup-'))
        app = 'tests.market_feed_demo:create_demo_app'
        args = ['--factory']
        environment = { MARKET_FEED_TEST_DB: path.join(directory, 'observations.sqlite') }
      } else if (kind === 'historical') {
        directory = await mkdtemp(path.join(backend, 'backtest-smoke-historical-'))
        const database = path.join(directory, 'constructed.sqlite')
        const seeded = performance.now()
        execFileSync(helper.python, ['-B', '-m', 'tests.historical_fixture', 'create', database], {
          cwd: helper.backendDir, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true,
          timeout: 15000, maxBuffer: 8388608,
        })
        row.seed_ms = Math.round(performance.now() - seeded)
        app = 'tests.historical_fixture:create_historical_test_app'
        args = ['--factory']
        environment = { HISTORICAL_TEST_DB: database }
      }
      // Keep the test's existing infrastructure bound; a late probe is evidence,
      // never a successful start or a replacement for any browser assertion.
      service = helper.backendService(app, args, environment, { startupTimeout: row.helper_bound_ms })
      const started = performance.now()
      try {
        await service.startBackend()
        row.helper_ready_ms = Math.round(performance.now() - started)
        row.outcome = 'ready_within_existing_bound'
      } catch (error) {
        row.failure_code = category(error)
        while (row.failure_code === 'readiness_timed_out' && performance.now() - started < summary.observation_bound_ms) {
          const remaining = Math.floor(summary.observation_bound_ms - (performance.now() - started))
          if (remaining <= 0) break
          if (await healthy(Math.min(1000, remaining))) {
            row.late_ready_ms = Math.round(performance.now() - started)
            row.outcome = 'ready_after_failed_helper_bound'
            break
          }
          await delay(Math.min(100, Math.max(0, summary.observation_bound_ms - (performance.now() - started))))
        }
      }
    } catch (error) { row.failure_code = category(error) }
    finally {
      try {
        if (service) await service.stopBackend()
        await helper.assertBackendPortClosed()
        if (directory) {
          for (const name of ['observations.sqlite', 'constructed.sqlite', 'constructed-source.sqlite']) {
            for (const suffix of ['', '-journal', '-wal', '-shm']) await rm(path.join(directory, name + suffix), { force: true })
          }
          await rmdir(directory)
        }
        row.cleanup_confirmed = true
      } catch { row.failure_code = 'startup_probe_cleanup_unconfirmed' }
      if (row.outcome !== 'ready_within_existing_bound' || !row.cleanup_confirmed) summary.status = 'failed'
      summary.cases.push(row)
    }
    if (!row.cleanup_confirmed) break
  }
  console.log(summaryPrefix + JSON.stringify(summary))
  if (summary.status !== 'passed') process.exitCode = 1
}

main(process.argv[2]).catch(() => {
  console.log(summaryPrefix + JSON.stringify({ schema_version: 1, status: 'failed', failure_code: 'startup_probe_failed' }))
  process.exitCode = 1
})
