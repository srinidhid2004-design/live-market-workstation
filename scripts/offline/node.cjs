/* Opt-in instrumentation for controlled Node application tests, not an OS firewall. */
'use strict'
const net = require('node:net')
const dns = require('node:dns')
const http = require('node:http')
const https = require('node:https')
const tls = require('node:tls')
const childProcess = require('node:child_process')
const workerThreads = require('node:worker_threads')
const path = require('node:path')
const Module = require('node:module')
const { syncBuiltinESMExports } = require('node:module')
const { promisify } = require('node:util')
const marker = Symbol.for('lmws.offline.node')
const code = 'LMWS_EXTERNAL_NETWORK_BLOCKED'
const message = `${code}: offline application tests allow loopback traffic only.`

function isLoopback(host) {
  if (Buffer.isBuffer(host)) host = host.toString('utf8')
  if (typeof host !== 'string') return false
  host = host.trim().replace(/^\[|\]$/g, '').replace(/\.$/, '').toLowerCase()
  if (host === 'localhost' || host === '::1' || host === '0:0:0:0:0:0:0:1') return true
  if (host.startsWith('::ffff:')) return isLoopback(host.slice(7))
  return net.isIP(host) === 4 && host.split('.')[0] === '127'
}
function fail() {
  const error = new Error(message)
  error.code = code
  throw error
}
function checkHost(host) { if (!isLoopback(host)) fail() }
function checkURL(value) {
  let url
  try { url = value instanceof URL ? value : new URL(value) } catch { fail() }
  if (!['http:', 'https:', 'ws:', 'wss:'].includes(url.protocol)) fail()
  checkHost(url.hostname)
  return url
}
function connectionHost(args) {
  // Socket.connect receives Node's normalized [options, callback] array too.
  if (Array.isArray(args[0])) return connectionHost(args[0])
  const options = args[0]
  if (typeof options === 'object' && options !== null) {
    if (options.path != null) return null // Local named-pipe / Unix IPC, not IP traffic.
    return options.host ?? options.hostname ?? 'localhost'
  }
  if (typeof options === 'string' && !/^\d+$/.test(options)) return null
  return typeof args[1] === 'string' ? args[1] : 'localhost'
}
function childEnvironment(environment) {
  const result = { ...process.env, ...environment, LMWS_TEST_OFFLINE: '1' }
  const guard = __dirname
  const paths = String(result.PYTHONPATH ?? '').split(path.delimiter).filter(Boolean)
  if (!paths.includes(guard)) paths.unshift(guard)
  result.PYTHONPATH = paths.join(path.delimiter)
  const option = '--require=' + JSON.stringify(path.join(guard, 'node.cjs').replaceAll('\\', '/'))
  const options = String(result.NODE_OPTIONS ?? '')
  result.NODE_OPTIONS = options.includes(option) ? options : option + (options ? ' ' + options : '')
  return result
}
function childArguments(kind, values) {
  const args = [...values]
  const index = ['exec', 'execSync'].includes(kind) ? 1 : Array.isArray(args[1]) ? 2 : 1
  if (typeof args[index] === 'function') args.splice(index, 0, {})
  const options = args[index] ?? {}
  if (typeof options !== 'object') throw new TypeError('Offline child options must be an object.')
  args[index] = { ...options, env: childEnvironment(options.env) }
  return args
}
function preserveProperties(wrapper, original) {
  for (const key of Reflect.ownKeys(original)) {
    if (['length', 'name', 'prototype'].includes(key) || key === promisify.custom) continue
    Object.defineProperty(wrapper, key, Object.getOwnPropertyDescriptor(original, key))
  }
  return wrapper
}

function install() {
  if (process.env.LMWS_TEST_OFFLINE !== '1' || globalThis[marker]) return false
  globalThis[marker] = true
  const inherited = childEnvironment(process.env)
  process.env.PYTHONPATH = inherited.PYTHONPATH
  process.env.NODE_OPTIONS = inherited.NODE_OPTIONS
  const originalConnect = net.Socket.prototype.connect
  net.Socket.prototype.connect = function (...args) {
    const host = connectionHost(args)
    if (host !== null) checkHost(host)
    return originalConnect.apply(this, args)
  }
  for (const object of [dns, dns.promises]) {
    for (const key of ['lookup', 'lookupService', 'resolve', 'resolve4', 'resolve6', 'resolveAny',
      'resolveCaa', 'resolveCname', 'resolveMx', 'resolveNaptr', 'resolveNs', 'resolvePtr',
      'resolveSoa', 'resolveSrv', 'resolveTxt', 'reverse']) {
      if (typeof object[key] !== 'function') continue
      const original = object[key]
      object[key] = function (host, ...args) { checkHost(host); return original.call(this, host, ...args) }
    }
  }
  for (const object of [http, https]) {
    for (const key of ['request', 'get']) {
      const original = object[key]
      object[key] = function (...args) {
        const target = args[0]
        if (typeof target === 'string' || target instanceof URL) checkURL(target)
        else if (!target?.socketPath) checkHost(target?.hostname ?? target?.host ?? 'localhost')
        const extra = args[1]
        if (extra && typeof extra === 'object' && !extra.socketPath && (extra.hostname || extra.host)) {
          checkHost(extra.hostname ?? extra.host)
        }
        return original.apply(this, args)
      }
    }
  }
  const originalTLS = tls.connect
  tls.connect = function (...args) {
    const host = connectionHost(args)
    if (host !== null) checkHost(host)
    return originalTLS.apply(this, args)
  }
  if (typeof globalThis.fetch === 'function') {
    const originalFetch = globalThis.fetch
    globalThis.fetch = function (input, options) {
      try { checkURL(typeof input === 'object' && input !== null && 'url' in input ? input.url : input) }
      catch (error) { return Promise.reject(error) }
      return originalFetch(input, options)
    }
  }
  for (const kind of ['spawn', 'spawnSync', 'exec', 'execSync', 'execFile', 'execFileSync', 'fork']) {
    const original = childProcess[kind]
    const wrapper = function (...args) { return original.apply(this, childArguments(kind, args)) }
    preserveProperties(wrapper, original)
    if (original[promisify.custom]) {
      Object.defineProperty(wrapper, promisify.custom, { configurable: true, value: function (...args) {
        return original[promisify.custom].apply(this, childArguments(kind, args))
      } })
    }
    childProcess[kind] = wrapper
  }
  const OriginalWorker = workerThreads.Worker
  workerThreads.Worker = class OfflineWorker extends OriginalWorker {
    constructor(filename, options = {}) {
      const extra = { ...options }
      if (extra.env !== workerThreads.SHARE_ENV) extra.env = childEnvironment(extra.env)
      if (extra.execArgv !== undefined) extra.execArgv = ['--require', __filename, ...extra.execArgv]
      super(filename, extra)
    }
  }
  const originalLoad = Module._load
  Module._load = function (...args) {
    const result = originalLoad.apply(this, args)
    if (['playwright', 'playwright-core', '@playwright/test', 'playwright/test'].includes(args[0])) {
      require('./browser.cjs').wrapPlaywright(result)
    }
    return result
  }
  require('../backend-startup.cjs').install()
  syncBuiltinESMExports()
  return true
}

exports.isLoopback = isLoopback
exports.checkHost = checkHost
exports.checkURL = checkURL
exports.connectionHost = connectionHost
exports.childEnvironment = childEnvironment
exports.childArguments = childArguments
exports.install = install
exports.installed = () => Boolean(globalThis[marker])
exports.errorCode = code
install()
