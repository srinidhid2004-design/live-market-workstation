'use strict'
const { checkURL, isLoopback, errorCode } = require('./node.cjs')
const contexts = new WeakMap()
const wrapped = Symbol.for('lmws.offline.playwright')
// A function matcher becomes Playwright's catch-all pattern and round-trips even
// local assets through the worker. Exclude only these provably local project
// endpoints in a serializable pattern; the URL parser decides every other case.
const externalCandidates = /^(?:https?|wss?):\/\/(?!(?:localhost\.?|127\.0\.0\.1|\[::1\]):(?:8000|5173)(?:[/?#]|$))/i
const backgroundFlags = [
  '--disable-background-networking', '--disable-component-update', '--disable-domain-reliability',
  '--disable-sync', '--no-default-browser-check', '--metrics-recording-only', '--no-first-run',
  '--disable-client-side-phishing-detection', '--disable-component-extensions-with-background-pages',
  '--disable-features=MediaRouter,OptimizationHints,AutofillServerCommunication',
]

function isExternal(value) {
  const url = value instanceof URL ? value : new URL(value)
  return ['http:', 'https:', 'ws:', 'wss:'].includes(url.protocol) && !isLoopback(url.hostname)
}
function shouldBlock(value) {
  try { return isExternal(value) } catch { return true }
}
async function installBrowserBoundary(context) {
  if (contexts.has(context)) return contexts.get(context)
  const state = { blocked: 0 }
  contexts.set(context, state)
  try {
    await context.route(externalCandidates, async route => {
      if (!shouldBlock(route.request().url())) { await route.fallback(); return }
      state.blocked += 1
      await route.abort('blockedbyclient')
    })
    await context.routeWebSocket(externalCandidates, async socket => {
      if (!shouldBlock(socket.url())) { socket.connectToServer(); return }
      state.blocked += 1
      await socket.close({ code: 1008, reason: errorCode })
    })
    const close = context.close
    context.close = async function (...args) {
      await close.apply(this, args)
      if (state.blocked) throw new Error(`${errorCode}: browser attempted non-loopback application traffic.`)
    }
  } catch (error) {
    contexts.delete(context)
    throw error
  }
  return state
}
function launchOptions(type, options) {
  if (type.name?.() !== 'chromium') return options
  return { ...options, args: [...new Set([...(options?.args ?? []), ...backgroundFlags])] }
}
function wrapBrowser(browser) {
  if (browser[wrapped]) return browser
  browser[wrapped] = true
  const newContext = browser.newContext
  browser.newContext = async function (...args) {
    const context = await newContext.apply(this, args)
    try { await installBrowserBoundary(context) } catch (error) { await context.close(); throw error }
    return context
  }
  const newPage = browser.newPage
  browser.newPage = async function (...args) {
    const page = await newPage.apply(this, args)
    await installBrowserBoundary(page.context())
    return page
  }
  return browser
}
function wrapPlaywright(playwright) {
  for (const type of [playwright?.chromium, playwright?.firefox, playwright?.webkit]) {
    if (!type || type[wrapped]) continue
    type[wrapped] = true
    const launch = type.launch
    type.launch = async function (options) { return wrapBrowser(await launch.call(this, launchOptions(this, options))) }
    for (const method of ['connect', 'connectOverCDP']) {
      if (typeof type[method] !== 'function') continue
      const original = type[method]
      type[method] = async function (endpoint, ...args) {
        checkURL(typeof endpoint === 'object' ? endpoint.wsEndpoint ?? endpoint.endpointURL : endpoint)
        return wrapBrowser(await original.call(this, endpoint, ...args))
      }
    }
    const persistent = type.launchPersistentContext
    type.launchPersistentContext = async function (directory, options) {
      const context = await persistent.call(this, directory, launchOptions(this, options))
      await installBrowserBoundary(context)
      return context
    }
  }
  return playwright
}

exports.isExternal = isExternal
exports.externalCandidates = externalCandidates
exports.installBrowserBoundary = installBrowserBoundary
exports.wrapBrowser = wrapBrowser
exports.wrapPlaywright = wrapPlaywright
exports.marker = wrapped
