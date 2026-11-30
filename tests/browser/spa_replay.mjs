// End-to-end Chromium driver for GitHub Issue #17 SPA navigation & replay tests (tests/browser/test_spa_replay.py).
//
// Usage:
//   node tests/browser/spa_replay.mjs --mode visit  --site <spa_base> --cake <cake_base>
//   node tests/browser/spa_replay.mjs --mode silent --site <spa_base> --cake <cake_base>
//   node tests/browser/spa_replay.mjs --mode replay --url  <cake_base>/#/sessions/<id>
//
// Prints one JSON report line on stdout. Uses CAKE_PLAYWRIGHT (or web/node_modules/playwright-core) and chromium.mjs.
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import zlib from 'node:zlib'
import { executablePath } from './chromium.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const args = Object.fromEntries(
  process.argv.slice(2).reduce((pairs, a, i, all) => (a.startsWith('--') ? [...pairs, [a.slice(2), all[i + 1]]] : pairs), []),
)
const playwright = process.env.CAKE_PLAYWRIGHT || path.join(here, '..', '..', 'web', 'node_modules', 'playwright-core')
const { chromium } = createRequire(import.meta.url)(playwright)

const GZIP_MAGIC = Buffer.from([0x1f, 0x8b])
const CLOSED = /has been closed/
const WAIT_MS = 20000
const EXIT_WAIT_MS = 1500
const POLL_MS = 15

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

function decodeBatch(body) {
  if (!body) return null
  try {
    const raw = body.subarray(0, GZIP_MAGIC.length).equals(GZIP_MAGIC) ? zlib.gunzipSync(body) : body
    const parsed = JSON.parse(raw.toString('utf8'))
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

function summarize(batch, at, status = null) {
  const paths = (batch.x || []).filter((r) => r && r.ty === 'path').map((r) => r.p)
  return {
    at,
    why: batch.why || null,
    u: batch.u || null,
    s: batch.s || null,
    bs: batch.bs || null,
    pv: batch.pv || null,
    seq: batch.seq ?? null,
    status,
    paths,
  }
}

function watchBatches(context) {
  const sent = []
  const finished = []
  context.on('request', (request) => {
    if (request.method() !== 'POST' || !new URL(request.url()).pathname.endsWith('/collect')) return
    const batch = decodeBatch(request.postDataBuffer())
    if (batch) sent.push(summarize(batch, sent.length))
  })
  context.on('requestfinished', async (request) => {
    if (request.method() !== 'POST' || !new URL(request.url()).pathname.endsWith('/collect')) return
    const batch = decodeBatch(request.postDataBuffer())
    if (!batch) return
    try {
      const response = await request.response()
      if (!response) return
      finished.push(summarize(batch, finished.length, response.status()))
    } catch (error) {
      if (CLOSED.test(String(error?.message))) return
      throw error
    }
  })
  return { sent, finished }
}

async function until(predicate, timeoutMs = WAIT_MS) {
  const deadline = Date.now() + timeoutMs
  for (;;) {
    const found = predicate()
    if (found) return found
    if (Date.now() >= deadline) return null
    await pause(POLL_MS)
  }
}

function trackErrors(page) {
  const consoleErrors = []
  const pageErrors = []
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('pageerror', (err) => {
    pageErrors.push(String(err))
  })
  return { consoleErrors, pageErrors }
}

// Wait for cake.js startup flushes (including probes) to finish, then trigger one harmless mousemove on "/" and catch
// the exact request event of the next timer flush so we enter a fresh ~2 s transport.js window immediately.
async function syncTimerWindow(page, watcher) {
  const probes = await until(() => watcher.finished.find((b) => b.why === 'probes'))
  if (!probes) throw new Error('timed out waiting for initial probes batch')
  const afterProbes = watcher.sent.length
  await page.mouse.move(10, 10)
  await page.mouse.move(20, 20)
  const timer = await until(() => watcher.sent.slice(afterProbes).find((b) => b.why === 'timer'))
  if (!timer) throw new Error('timed out waiting for timer sync batch')
  return timer
}

async function leaveCleanly(page, watcher) {
  const beforeExit = watcher.finished.length
  await page.goto('about:blank')
  await until(() => watcher.finished.slice(beforeExit).some((b) => b.why === 'exit'), EXIT_WAIT_MS)
  await pause(150)
}

async function runVisit(context) {
  const page = await context.newPage()
  const { consoleErrors, pageErrors } = trackErrors(page)
  const watcher = watchBatches(context)

  await page.goto(`${args.site}/`, { waitUntil: 'load' })
  const box = await page.locator('#act-btn').boundingBox()
  if (!box) throw new Error('#act-btn bounding box not found')
  const btnX = Math.round(box.x + box.width / 2)
  const btnY = Math.round(box.y + box.height / 2)

  await syncTimerWindow(page, watcher)
  const startedMs = Date.now()

  // Issue #17 sequence inside one transport.js batch window (~0.95 s total, well inside 2 s):
  //   / -> pushState /pricing (click) -> pushState /signup (click) -> replaceState /checkout (click) -> back (/pricing)
  await pause(20)
  await page.evaluate(() => window.__go('/pricing', 'push'))
  await pause(25)
  await page.mouse.click(btnX, btnY)

  await pause(180)
  await page.evaluate(() => window.__go('/signup', 'push'))
  await pause(25)
  await page.mouse.click(btnX, btnY)

  await pause(180)
  await page.evaluate(() => window.__go('/checkout', 'replace'))
  await pause(25)
  await page.mouse.click(btnX, btnY)

  await pause(180)
  await page.evaluate(() => history.back())
  await page.waitForFunction(() => location.pathname === '/pricing' && document.querySelector('h1')?.textContent === 'Pricing', {
    timeout: WAIT_MS,
  })
  await pause(180)
  // Trailing mousemove gives rrweb a timestamp on the final /pricing view without creating a visitor action.
  await page.mouse.move(30, 30)
  await pause(20)

  const ids = await page.evaluate(() => ({
    sessionId: sessionStorage.getItem('cake_sid'),
    browserSessionId: localStorage.getItem('cake_bsid'),
  }))
  const elapsedMs = Date.now() - startedMs
  await leaveCleanly(page, watcher)

  return { mode: 'visit', ...ids, elapsedMs, batches: watcher.finished, consoleErrors, pageErrors }
}

async function runSilent(context) {
  const page = await context.newPage()
  const { consoleErrors, pageErrors } = trackErrors(page)
  const watcher = watchBatches(context)

  await page.goto(`${args.site}/`, { waitUntil: 'load' })
  const syncTimer = await syncTimerWindow(page, watcher)

  // Truly silent SPA transition: pushState with no DOM mutation and no subsequent user input.
  await page.evaluate(() => history.pushState({}, '', '/pricing'))
  const silentBatch = await until(() => watcher.finished.find((b) => b.why === 'timer' && b.seq > syncTimer.seq))
  if (!silentBatch) throw new Error('timed out waiting for timer flush after silent pushState')

  const ids = await page.evaluate(() => ({
    sessionId: sessionStorage.getItem('cake_sid'),
    browserSessionId: localStorage.getItem('cake_bsid'),
  }))
  await leaveCleanly(page, watcher)

  return { mode: 'silent', ...ids, silentBatch, batches: watcher.finished, consoleErrors, pageErrors }
}

async function runReplay(context) {
  const page = await context.newPage()
  const { consoleErrors, pageErrors } = trackErrors(page)

  await page.goto(args.url, { waitUntil: 'load' })
  await page.locator('[data-replay="ready"]').waitFor({ timeout: WAIT_MS })

  const header = (await page.locator('h1 + p').innerText()).trim()
  const initialAddress = (await page.locator('[data-address]').innerText()).trim()
  const rows = page.locator('[data-pages] [data-page-row]')
  const rowCount = await rows.count()
  const addresses = []

  for (let i = 0; i < rowCount; i++) {
    // Clicking a page row calls jumpTo(at_ms) which starts playback; pause in-page the instant the Pause control
    // appears so slow CDP round-trips cannot advance playback across short (~230 ms) SPA route intervals.
    await page.evaluate(() => {
      window.__stopAutoPause?.()
      const obs = new MutationObserver(() => {
        const pauseBtn = document.querySelector('button[aria-label="Pause"]')
        if (!pauseBtn) return
        obs.disconnect()
        window.__stopAutoPause = null
        pauseBtn.click()
      })
      obs.observe(document.body, { subtree: true, attributes: true, attributeFilter: ['aria-label'], childList: true })
      window.__stopAutoPause = () => {
        obs.disconnect()
        window.__stopAutoPause = null
      }
    })
    await rows.nth(i).click()
    await page.evaluate(() => new Promise((resolve) => setTimeout(() => requestAnimationFrame(resolve), 40)))
    await page.evaluate(() => {
      window.__stopAutoPause?.()
      const pauseBtn = document.querySelector('button[aria-label="Pause"]')
      if (pauseBtn) pauseBtn.click()
    })
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)))
    addresses.push((await page.locator('[data-address]').innerText()).trim())
  }

  return { mode: 'replay', header, initialAddress, rowCount, addresses, consoleErrors, pageErrors }
}

const browser = await chromium.launch({ executablePath: executablePath() })
let report
try {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' })
  try {
    if (args.mode === 'visit') report = await runVisit(context)
    else if (args.mode === 'silent') report = await runSilent(context)
    else if (args.mode === 'replay') report = await runReplay(context)
    else throw new Error(`unknown --mode: ${args.mode}`)
  } finally {
    await context.close()
  }
} finally {
  await browser.close()
}
console.log(JSON.stringify(report))
