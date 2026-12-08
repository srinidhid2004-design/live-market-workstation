'use strict'

// Report failures from structured test events, never from test stdout or stderr.
const path = require('node:path')
const { fileURLToPath } = require('node:url')
const { safeText } = require('./playwright-reporter.cjs')
const prefix = 'LMWS_NODE_TEST '
const categories = new Set(['assertion', 'offline', 'timeout', 'other'])
const sourcePattern = /^frontend\/checks\/[A-Za-z0-9_.-]+\.test\.js$/
const failureFields = 'category,details,duration_ms,file,kind,line,message,schema_version,test'
const summaryFields = 'cancelled,duration_ms,failed,kind,passed,schema_version,skipped,tests,todo'
const countFields = ['tests', 'passed', 'failed', 'cancelled', 'skipped', 'todo']

function number(value, maximum) { return Number.isFinite(value) && value >= 0 && value <= maximum }
function duration(value) { return number(value, 180000) ? value : null }
function source(root, value) {
  if (typeof value !== 'string') return null
  try { if (value.startsWith('file:')) value = fileURLToPath(value) } catch { return null }
  if (!path.isAbsolute(value)) return null
  const relative = path.relative(root, value).replaceAll('\\', '/')
  return sourcePattern.test(relative) && !relative.split('/').some(part => ['.', '..'].includes(part)) ? relative : null
}
function actualError(error) {
  const seen = new Set()
  for (let index = 0; index < 8 && error && typeof error === 'object' && !seen.has(error); index++) {
    seen.add(error)
    if (!error.cause || typeof error.cause !== 'object' || seen.has(error.cause)) break
    error = error.cause
  }
  return error
}
function category(error) {
  const value = [error?.code, error?.name, error?.failureType, error?.message].join(' ')
  if (/LMWS_EXTERNAL_NETWORK_BLOCKED/.test(value)) return 'offline'
  if (/ERR_ASSERTION|AssertionError/.test(value)) return 'assertion'
  if (/timeout|timed out|testTimeoutFailure/i.test(value)) return 'timeout'
  return 'other'
}

function validateLine(line) {
  const reject = () => { throw new Error('LMWS_NODE_TEST_DIAGNOSTIC_INVALID') }
  if (typeof line !== 'string' || line.length > 8192 || !line.startsWith(prefix) || /[\r\n]/.test(line)) reject()
  let value
  try { value = JSON.parse(line.slice(prefix.length)) } catch { reject() }
  if (!value || typeof value !== 'object' || Array.isArray(value) || value.schema_version !== 1) reject()
  const fields = Object.keys(value).sort().join(',')
  if (value.kind === 'failure') {
    if (fields !== failureFields || !categories.has(value.category) ||
        !(value.duration_ms === null || duration(value.duration_ms) !== null) ||
        !(value.file === null || typeof value.file === 'string' && sourcePattern.test(value.file) && !value.file.split('/').some(part => ['.', '..'].includes(part))) ||
        !(value.line === null || Number.isInteger(value.line) && value.line > 0 && value.line <= 1000000)) reject()
    for (const [field, limit] of [['test', 300], ['message', 300], ['details', 2000]]) {
      if (typeof value[field] !== 'string' || value[field] !== safeText(value[field], limit)) reject()
    }
  } else if (value.kind === 'summary') {
    if (fields !== summaryFields || duration(value.duration_ms) === null || value.tests < 1 ||
        countFields.some(field => !Number.isInteger(value[field]) || !number(value[field], 10000)) ||
        value.tests !== value.passed + value.failed + value.cancelled + value.skipped + value.todo) reject()
  } else reject()
  return prefix + JSON.stringify(value)
}

function createReporter(options = {}) {
  const root = path.resolve(options.root ?? path.join(__dirname, '..'))
  return async function* report(events) {
    let failures = 0
    for await (const event of events) {
      const data = event?.data ?? {}
      if (event.type === 'test:fail' && failures++ < 8) {
        const error = actualError(data.details?.error)
        const message = typeof error?.message === 'string' ? error.message : 'Unspecified Node test failure.'
        const file = source(root, data.file)
        const row = { schema_version: 1, kind: 'failure', test: safeText(data.name, 300), file,
          line: file && Number.isInteger(data.line) && data.line > 0 && data.line <= 1000000 ? data.line : null,
          duration_ms: duration(data.details?.duration_ms), category: category(error),
          message: safeText(message.split(/\r?\n/)[0], 300),
          details: safeText(typeof error?.stack === 'string' ? error.stack : message, 2000) }
        yield validateLine(prefix + JSON.stringify(row)) + '\n'
      } else if (event.type === 'test:summary' && data.file === undefined) {
        const counts = data.counts ?? {}
        const row = { schema_version: 1, kind: 'summary' }
        for (const name of countFields) row[name] = counts[name]
        row.duration_ms = data.duration_ms
        yield validateLine(prefix + JSON.stringify(row)) + '\n'
      }
    }
  }
}

const reporter = createReporter()
reporter.createReporter = createReporter
reporter.validateLine = validateLine
reporter.prefix = prefix
module.exports = reporter
