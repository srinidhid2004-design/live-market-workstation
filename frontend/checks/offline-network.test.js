import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'

const require = createRequire(import.meta.url)
const guard = require('../../scripts/offline/node.cjs')
const browserGuard = require('../../scripts/offline/browser.cjs')
const preload = fileURLToPath(new URL('../../scripts/offline/node.cjs', import.meta.url))

function child(code) {
  const result = spawnSync(process.execPath, ['--require', preload, '-e', code], {
    encoding: 'utf8', timeout: 15000, windowsHide: true,
    cwd: fileURLToPath(new URL('../', import.meta.url)),
    env: { ...process.env, LMWS_TEST_OFFLINE: '1' },
  })
  assert.equal(result.status, 0, 'Guarded child failed: ' + result.stderr.slice(-1500))
  return result.stdout.trim()
}
function fakeContext() {
  return { routes: [], sockets: [], closed: false,
    async route(matcher, handler) { this.routes.push({ matcher, handler }) },
    async routeWebSocket(matcher, handler) { this.sockets.push({ matcher, handler }) },
    async close() { this.closed = true },
  }
}

test('offline host and URL policy allows loopback and rejects external without exposing URLs', () => {
  for (const host of ['127.0.0.1', '127.1.2.3', 'localhost', 'LOCALHOST.', '::1', '[::1]', '::ffff:127.0.0.1']) {
    assert.equal(guard.isLoopback(host), true)
    guard.checkHost(host)
  }
  for (const host of ['example.invalid', '8.8.8.8', '0.0.0.0', '::', undefined]) {
    assert.throws(() => guard.checkHost(host), error => error.code === guard.errorCode)
  }
  guard.checkURL('http://127.0.0.1:8000/api/health')
  guard.checkURL('ws://[::1]:5173/api/market-feed')
  assert.throws(() => guard.checkURL('https://example.invalid/?token=never-print'), error => (
    error.code === guard.errorCode && !error.message.includes('never-print')
  ))
})

test('socket option normalization covers public and normalized Node signatures', () => {
  assert.equal(guard.connectionHost([{ host: '127.0.0.1', port: 8000 }]), '127.0.0.1')
  assert.equal(guard.connectionHost([[{ host: 'localhost', port: 8000 }, () => {}]]), 'localhost')
  assert.equal(guard.connectionHost([8000, '::1']), '::1')
  assert.equal(guard.connectionHost([8000]), 'localhost')
  assert.equal(guard.connectionHost([{ path: 'local-pipe' }]), null)
})

test('custom child environments retain both guards, argument order, and existing options', () => {
  const args = guard.childArguments('execFile', ['python.exe', ['-B'], { env: { KEEP: 'yes', NODE_OPTIONS: '--trace-warnings' } }, () => {}])
  assert.equal(args[0], 'python.exe')
  assert.deepEqual(args[1], ['-B'])
  assert.equal(args[2].env.KEEP, 'yes')
  assert.equal(args[2].env.LMWS_TEST_OFFLINE, '1')
  assert(args[2].env.PYTHONPATH.includes('offline'))
  assert(args[2].env.NODE_OPTIONS.includes('node.cjs'))
  assert(args[2].env.NODE_OPTIONS.includes('--trace-warnings'))
  assert.equal(typeof args[3], 'function')
})

test('native Node DNS/socket/HTTP/TLS/fetch external operations are blocked before network', () => {
  assert.equal(child(`
const assert=require('node:assert/strict');
const guarded=require(${JSON.stringify(preload)});assert(guarded.installed());
for(const operation of [
 ()=>require('node:dns').lookup('example.invalid',()=>{}),
 ()=>require('node:net').connect({host:'example.invalid',port:443}),
 ()=>require('node:http').get('http://example.invalid/'),
 ()=>require('node:https').get('https://example.invalid/'),
 ()=>require('node:tls').connect({host:'example.invalid',port:443})]){
 assert.throws(operation,e=>e.code==='LMWS_EXTERNAL_NETWORK_BLOCKED');
}
fetch('https://example.invalid/').then(()=>{throw Error('unguarded')},e=>{
 assert.equal(e.code,'LMWS_EXTERNAL_NETWORK_BLOCKED');console.log('blocked-before-network');
});`), 'blocked-before-network')
})

test('a custom-env Node descendant retains the startup boundary', () => {
  assert.equal(child(`
const assert=require('node:assert/strict');
const code="try{require('node:dns').lookup('example.invalid',()=>{});throw Error('unguarded')}catch(e){if(e.code!=='LMWS_EXTERNAL_NETWORK_BLOCKED')throw e;console.log('child-blocked')}";
const r=require('node:child_process').spawnSync(process.execPath,['-e',code],{env:{SYSTEMROOT:process.env.SYSTEMROOT??''},encoding:'utf8',timeout:10000});
assert.equal(r.status,0,r.stderr);console.log(r.stdout.trim());`), 'child-blocked')
})

test('worker threads with custom env and execArgv also retain the startup boundary', () => {
  assert.equal(child(`
const {Worker}=require('node:worker_threads');
const w=new Worker("try{require('node:dns').lookup('example.invalid',()=>{});throw Error('unguarded')}catch(e){if(e.code!=='LMWS_EXTERNAL_NETWORK_BLOCKED')throw e;require('node:worker_threads').parentPort.postMessage('worker-blocked')}",{eval:true,env:{},execArgv:[]});
w.on('message',value=>console.log(value));w.on('error',()=>{process.exitCode=1});`), 'worker-blocked')
})

test('ordinary production startup leaves Node networking unmodified', () => {
  const net = require('node:net'), before = net.Socket.prototype.connect, exports = {}
  runInNewContext(readFileSync(preload, 'utf8'), {
    require, exports, process: { env: { LMWS_TEST_OFFLINE: '0' } },
    __filename: preload, __dirname: fileURLToPath(new URL('../../scripts/offline/', import.meta.url)),
    Buffer, URL,
  })
  assert.equal(exports.installed(), false)
  assert.equal(net.Socket.prototype.connect, before)
})

test('browser boundary installs route matchers that allow local HTTP and WebSockets', async () => {
  const context = fakeContext()
  await browserGuard.installBrowserBoundary(context)
  assert.equal(context.routes.length, 1)
  assert.equal(context.sockets.length, 1)
  assert(context.routes[0].matcher instanceof RegExp)
  assert(context.sockets[0].matcher instanceof RegExp)
  for (const value of ['http://localhost:8000/', 'http://127.0.0.1:5173/', 'ws://[::1]:8000/socket']) {
    assert.equal(context.routes[0].matcher.test(value), false)
    assert.equal(context.sockets[0].matcher.test(value), false)
  }
  await context.close()
  assert.equal(context.closed, true)
})

test('browser external request and retired socket attempts are blocked and fail cleanup', async () => {
  const context = fakeContext(), actions = []
  const state = await browserGuard.installBrowserBoundary(context)
  assert.equal(context.routes[0].matcher.test('https://example.invalid/'), true)
  await context.routes[0].handler({ request: () => ({ url: () => 'https://example.invalid/' }),
    abort: async reason => actions.push(reason) })
  await context.sockets[0].handler({ url: () => 'wss://example.invalid/',
    close: async options => actions.push(options.code) })
  assert.deepEqual(actions, ['blockedbyclient', 1008])
  assert.equal(state.blocked, 2)
  await assert.rejects(() => context.close(), /LMWS_EXTERNAL_NETWORK_BLOCKED/)
  assert.equal(context.closed, true)
})

test('the serialized project-loopback fast path never excludes an external or malformed authority', () => {
  for (const protocol of ['http:', 'https:', 'ws:', 'wss:']) {
    for (const host of ['localhost', 'LOCALHOST.', '127.0.0.1', '[::1]']) {
      for (const port of [8000, 5173]) {
        const value = `${protocol}//${host}:${port}/api/health?fixture=1`
        assert.equal(browserGuard.externalCandidates.test(value), false)
        assert.equal(browserGuard.isExternal(value), false)
      }
    }
  }
  for (const value of ['http://localhost.invalid:8000/', 'http://127.0.0.1@outside.invalid/',
    'http://localhost:8000@outside.invalid/', 'http://[::2]:8000/',
    'http://localhost:80000/', 'http://[::1]suffix:8000/']) {
    assert.equal(browserGuard.externalCandidates.test(value), true)
  }
})

test('uncommon loopback ports and credential forms retain URL-parser permission without blocking', async () => {
  const context = fakeContext(), forwarded = []
  const state = await browserGuard.installBrowserBoundary(context)
  for (const value of ['http://127.1.2.3:12345/', 'http://localhost/',
    'http://fixture-user:fixture-pass@localhost:5173/']) {
    assert.equal(browserGuard.externalCandidates.test(value), true)
    assert.equal(browserGuard.isExternal(value), false)
    await context.routes[0].handler({ request: () => ({ url: () => value }),
      fallback: async () => forwarded.push('http') })
    await context.sockets[0].handler({ url: () => value.replace('http:', 'ws:'),
      connectToServer: () => forwarded.push('websocket') })
  }
  assert.deepEqual(forwarded, ['http', 'websocket', 'http', 'websocket', 'http', 'websocket'])
  assert.equal(state.blocked, 0)
  await context.close()
})

test('malformed HTTP and WebSocket candidates fail closed before any fallback', async () => {
  const context = fakeContext(), actions = []
  const state = await browserGuard.installBrowserBoundary(context)
  await context.routes[0].handler({ request: () => ({ url: () => 'http://localhost:80000/' }),
    abort: async reason => actions.push(reason), fallback: () => assert.fail('Malformed URL forwarded') })
  await context.sockets[0].handler({ url: () => 'ws://[::1]suffix:8000/',
    close: async options => actions.push(options.code), connectToServer: () => assert.fail('Malformed socket forwarded') })
  assert.deepEqual(actions, ['blockedbyclient', 1008])
  assert.equal(state.blocked, 2)
  await assert.rejects(() => context.close(), /LMWS_EXTERNAL_NETWORK_BLOCKED/)
})

test('Playwright public launch/context factories receive the boundary before delivery', async () => {
  let options
  const first = fakeContext(), persistent = fakeContext(), pageContext = fakeContext()
  const browser = { async newContext() { return first }, async newPage() { return { context: () => pageContext } } }
  const type = { name: () => 'chromium', async launch(value) { options = value; return browser },
    async launchPersistentContext() { return persistent } }
  browserGuard.wrapPlaywright({ chromium: type })
  const actual = await type.launch({ channel: 'chrome', args: ['--existing-flag'] })
  assert.equal(options.channel, 'chrome')
  assert(options.args.includes('--existing-flag'))
  assert(options.args.includes('--disable-background-networking'))
  assert.equal(await actual.newContext(), first)
  assert.equal(first.routes.length, 1)
  await actual.newPage()
  assert.equal(pageContext.routes.length, 1)
  assert.equal(await type.launchPersistentContext('disposable'), persistent)
  assert.equal(persistent.routes.length, 1)
})

test('installed Playwright package is wrapped by the preload without launching a browser', () => {
  assert.equal(child(`
const assert=require('node:assert/strict');const {chromium}=require('@playwright/test');
assert.equal(chromium[Symbol.for('lmws.offline.playwright')],true);console.log('playwright-boundary-installed');`), 'playwright-boundary-installed')
})
