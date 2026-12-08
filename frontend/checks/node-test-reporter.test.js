import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import test from 'node:test'
import reporter from '../../scripts/node-test-reporter.cjs'

const reporterFile = fileURLToPath(new URL('../../scripts/node-test-reporter.cjs', import.meta.url))
const preload = fileURLToPath(new URL('../../scripts/offline/node.cjs', import.meta.url))
const root = path.resolve('constructed-node-checkout')
const file = path.join(root, 'frontend/checks/reference.test.js')
const counts = { tests: 2, passed: 1, failed: 1, cancelled: 0, skipped: 0, todo: 0 }
const summary = (extra = {}) => ({ type: 'test:summary', data: { counts, duration_ms: 25, ...extra } })
const failure = (extra = {}) => ({ type: 'test:fail', data: { name: 'Exact constructed assertion', file, line: 7,
  details: { duration_ms: 4, error: { cause: { code: 'ERR_ASSERTION', name: 'AssertionError',
    message: 'Exact expected comparison failed.', stack: 'AssertionError: Exact expected comparison failed.' } } }, ...extra } })

async function collect(events) {
  const rows = []
  for await (const line of reporter.createReporter({ root })(events)) {
    assert.equal(reporter.validateLine(line.trimEnd()), line.trimEnd())
    rows.push(JSON.parse(line.slice(reporter.prefix.length)))
  }
  return rows
}

test('structured failures unwrap the assertion cause and retain exact safe source, name, message and timing', async () => {
  const rows = await collect([failure(), summary({ file }), summary()])
  assert.equal(rows.length, 2)
  assert.deepEqual(rows[0], { schema_version: 1, kind: 'failure', test: 'Exact constructed assertion',
    file: 'frontend/checks/reference.test.js', line: 7, duration_ms: 4, category: 'assertion',
    message: 'Exact expected comparison failed.', details: 'AssertionError: Exact expected comparison failed.' })
  assert.deepEqual(rows[1], { schema_version: 1, kind: 'summary', ...counts, duration_ms: 25 })
})

test('nested import causes and cycles remain bounded and retain the actual safe error', async () => {
  const cause = { code: 'ERR_MODULE_NOT_FOUND', message: 'Cannot find constructed module.',
    stack: 'Error: Cannot find constructed module.' }
  const rows = await collect([failure({ details: { error: { message: 'test failed', cause: { cause } } } })])
  assert.equal(rows[0].category, 'other')
  assert.equal(rows[0].message, 'Cannot find constructed module.')
  cause.cause = cause
  const cyclic = await collect([failure({ details: { error: cause } })])
  assert.equal(cyclic[0].message, 'Cannot find constructed module.')
})

test('stdout, stderr, environment content, provider dumps and unsafe locations are never forwarded', async () => {
  const privatePath = String.fromCharCode(67, 58, 92) + ['Users', 'private', 'fixture.js'].join(String.fromCharCode(92))
  const token = 'ghp_' + 'A'.repeat(30)
  const narrative = ['AssertionError: safe first line', privatePath, 'NODE_OPTIONS=private',
    'provider_payload: constructed', 'https://example.invalid/private', token].join('\n')
  const rows = await collect([{ type: 'test:stdout', data: { message: narrative } },
    { type: 'test:stderr', data: { message: narrative } }, failure({ file: privatePath,
      details: { error: { message: narrative, stack: narrative } } }), summary()])
  const encoded = JSON.stringify(rows)
  assert.equal(rows.length, 2)
  assert.equal(rows[0].file, null)
  assert.equal(rows[0].line, null)
  assert.equal(rows[0].message, 'AssertionError: safe first line')
  for (const forbidden of [privatePath, 'NODE_OPTIONS', 'provider_payload', 'example.invalid', token]) {
    assert.ok(!encoded.includes(forbidden))
  }
})

test('diagnostics are bounded to eight failures and fixed safe categories without changing final counts', async () => {
  const rows = await collect([...Array.from({ length: 20 }, (_, index) => failure({ name: 'x'.repeat(1000),
    details: { error: { code: index === 0 ? 'LMWS_EXTERNAL_NETWORK_BLOCKED' : 'other',
      message: index === 1 ? 'Test timed out.' : 'y'.repeat(5000), stack: 'z'.repeat(5000) } } })),
  summary({ counts: { ...counts, tests: 20, passed: 0, failed: 20 } })])
  assert.equal(rows.length, 9)
  assert.equal(rows[0].category, 'offline')
  assert.equal(rows[1].category, 'timeout')
  assert.equal(rows[2].category, 'other')
  assert.ok(rows.slice(0, 8).every(row => row.test.length === 300 && row.details.length === 2000))
  assert.equal(rows.at(-1).failed, 20)
})

test('line validation rejects unknown fields, raw paths, malformed counts, controls and unsafe source names', async () => {
  const row = (await collect([failure()]))[0]
  const bad = [null, { ...row, unexpected: 'private' }, { ...row, category: 'invented' },
    { ...row, file: 'frontend/checks/../private.test.js' }, { ...row, line: -1 },
    { ...row, details: 'Cookie=constructed' }, { ...row, test: 'name\nprivate' },
    { schema_version: 1, kind: 'summary', ...counts, failed: -1, duration_ms: 1 }]
  for (const value of bad) assert.throws(() => reporter.validateLine(reporter.prefix + JSON.stringify(value)),
    /^Error: LMWS_NODE_TEST_DIAGNOSTIC_INVALID$/)
  assert.throws(() => reporter.validateLine('ordinary raw output'), /LMWS_NODE_TEST_DIAGNOSTIC_INVALID/)
})

function nativeFixture(passing) {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'lmw-node-reporter-'))
  try {
    const target = path.join(base, 'frontend/checks/native.test.js')
    fs.mkdirSync(path.dirname(target), { recursive: true })
    const text = ["const test = require('node:test'); const assert = require('node:assert/strict');" +
      'assert.equal(require(' + JSON.stringify(preload) + ').installed(), true);',
      "test('Native exact comparison', () => {",
      "console.log('provider_payload: never-forward'); console.error('NODE_OPTIONS=never-forward');",
      passing ? 'assert.equal(1, 1);' : "assert.fail('Native exact assertion failed.');", '});'].join('\n')
    fs.writeFileSync(target, text)
    const wrapper = path.join(base, 'reporter.cjs')
    fs.writeFileSync(wrapper, 'module.exports=require(' + JSON.stringify(reporterFile) +
      ').createReporter({root:' + JSON.stringify(base) + '});\n')
    const result = spawnSync(process.execPath, ['--require', preload, '--test', '--test-reporter', pathToFileURL(wrapper).href, target],
      { cwd: base, encoding: 'utf8', timeout: 15000, windowsHide: true,
        env: { ...process.env, LMWS_TEST_OFFLINE: '1', NODE_TEST_CONTEXT: undefined } })
    assert.equal(result.error, undefined)
    assert.equal(result.signal, null)
    assert.equal(result.stderr, '')
    const lines = result.stdout.trim().split(/\r?\n/)
    const rows = lines.map(line => {
      assert.equal(reporter.validateLine(line), line)
      return JSON.parse(line.slice(reporter.prefix.length))
    })
    assert.ok(!result.stdout.includes(base))
    assert.ok(!result.stdout.includes('provider_payload'))
    assert.ok(!result.stdout.includes('NODE_OPTIONS'))
    return { result, rows }
  } finally {
    assert.equal(path.dirname(base), path.resolve(os.tmpdir()))
    fs.rmSync(base, { recursive: true, force: true })
  }
}

test('native guarded Node failure preserves exit failure and emits exact diagnostic plus final counts', () => {
  const { result, rows } = nativeFixture(false)
  assert.equal(result.status, 1)
  assert.equal(rows.length, 2)
  assert.equal(rows[0].test, 'Native exact comparison')
  assert.equal(rows[0].message, 'Native exact assertion failed.')
  assert.equal(rows[0].category, 'assertion')
  assert.equal(rows[0].file, 'frontend/checks/native.test.js')
  assert.equal(rows[0].line, 2)
  assert.equal(rows[1].tests, 1)
  assert.equal(rows[1].failed, 1)
  assert.equal(rows[1].passed, 0)
})

test('native guarded Node pass emits only its successful final summary', () => {
  const { result, rows } = nativeFixture(true)
  assert.equal(result.status, 0)
  assert.equal(rows.length, 1)
  assert.equal(rows[0].kind, 'summary')
  assert.equal(rows[0].tests, 1)
  assert.equal(rows[0].passed, 1)
  assert.equal(rows[0].failed, 0)
})
