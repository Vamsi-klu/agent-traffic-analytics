// The replay page in Chromium, against the built app and the recorded samples: the player reads a chunk only
// when it needs it, "Jump to hand-off" lands the API's lead before a hand-off, the cursor carries the name of who acts,
// the timeline's segments sit where the segments say, a replay recorded without its page says so while it has none,
// a chunk that fails can be tried again, and nothing is asked of any other address. Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { openTab, sample, sessionSample, startApp } from "./app.mjs"

const MIXED = "7f3a-c1" // a human, Claude in Chrome from 0:38, the human again: two hand-offs
const AGENT = "6e0f-13" // 48 s of an agent, five chunks, starts at the beginning
const AUTOMATED = "19fc-90" // 13 s of an automated browser
const FREED = "2b9e-c4" // a human; the replay was deleted to make room, the timeline stays
const TABS = "4c2d-71" // two tabs, overlapping in the middle
const HALF_SECOND_MS = 500
const WAIT_MS = 15000
let app
before(async () => { app = await startApp() })
after(() => app?.close())

const range = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i)
const chunkAt = (chunks, ms) => chunks.reduce((found, chunk, n) => (chunk.start_ms <= ms ? n : found), 0)
const chunksAsked = (requests, id) => requests.map((u) => new URL(u)).filter((u) => u.pathname === `/api/session/${id}/replay`)
  .map((u) => Number(u.searchParams.get("chunk"))).sort((a, b) => a - b)
const position = (page) => page.getAttribute("[role=slider]", "aria-valuenow").then(Number)
const address = (page) => page.locator("[data-address]").innerText()

/** Picks an item of a Select by the Select's name and the item's text. */
async function pick(page, name, item) {
  await page.getByRole("combobox", { name }).click()
  await page.getByRole("option", { name: item, exact: true }).click()
}

/** The session page in a fresh tab, once its stage is past loading; `detail` replaces the sample's answer and
 *  `chunk(n, body, tabId)` changes each replay chunk's. */
async function open(id, { detail, width, chunk } = {}) {
  const tab = await openTab(app, { width })
  if (detail) await tab.page.route(`**/api/session/${id}`, (route) => route.fulfill({ json: detail }))
  if (chunk) {
    await tab.page.route(`**/api/session/${id}/replay*`, async (route) => {
      const url = new URL(route.request().url())
      const n = Number(url.searchParams.get("chunk")), tabId = url.searchParams.get("tab")
      await route.fulfill({ json: chunk(n, sample(`replay/${tabId ?? id}/${n}`), tabId) })
    })
  }
  await tab.page.goto(app.url(`#/sessions/${id}`))
  await tab.page.waitForSelector('[data-replay]:not([data-replay="loading"])', { timeout: WAIT_MS })
  return tab
}

/** Clicks the timeline at a session moment and waits until the replay is there (to the timeline's pixel). */
async function clickTimelineAt(page, ms, durationMs) {
  const bar = await page.$("[data-timeline-bar]")
  await bar.scrollIntoViewIfNeeded() // a note under the stage can push it out of the window
  const { x, y, width } = await bar.evaluate((el) => {
    const box = el.getBoundingClientRect()
    return { x: box.left + el.clientLeft, y: box.top + box.height / 2, width: el.clientWidth }
  })
  await page.mouse.click(x + (width * ms) / durationMs, y)
  const pixelMs = durationMs / width
  await page.waitForFunction(([target, slack]) => Math.abs(Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) - target) <= slack,
    [ms, pixelMs], { timeout: WAIT_MS })
}

/** Every value the timeline's position takes from now on, in order (window.positions). */
const notePositions = (page) => page.evaluate(() => {
  const slider = document.querySelector("[role=slider]")
  window.positions = []
  new MutationObserver(() => window.positions.push(Number(slider.getAttribute("aria-valuenow")))).observe(slider, { attributes: true, attributeFilter: ["aria-valuenow"] })
})
const firstPosition = (page) => page.waitForFunction(() => window.positions.length && window.positions[0], undefined, { timeout: WAIT_MS }).then((h) => h.jsonValue())

test("the player opens with the chunks its first moment needs and the next one, and shows the recorded page", async () => {
  const d = sessionSample(AGENT), tab = await open(AGENT)
  try {
    assert.equal(await tab.page.getAttribute("[data-replay]", "data-replay"), "ready")
    assert.deepEqual(chunksAsked(tab.requests, AGENT), range(0, chunkAt(d.replay.chunks, d.replay.start_ms) + 1))
    const shown = await tab.page.frameLocator(".cake-replay iframe").locator("body").innerText()
    assert.match(shown, /Classic T-shirt/, "the stage shows the recorded shop, not a blank frame")
  } finally { await tab.close() }
})

test("a jump reads every chunk up to the moment and one more, and none past that", async () => {
  const d = sessionSample(AGENT), chunks = d.replay.chunks, tab = await open(AGENT)
  try {
    const target = Math.round((chunks[2].start_ms + chunks[2].end_ms) / 2)
    await clickTimelineAt(tab.page, target, d.timeline.duration_ms)
    await tab.page.waitForFunction(() => document.querySelector("[data-replay]").dataset.replay === "ready")
    assert.deepEqual(chunksAsked(tab.requests, AGENT), range(0, chunkAt(chunks, target) + 1))
  } finally { await tab.close() }
})

test("playing reads the next chunk only once playback enters the chunk before it", async () => {
  const d = sessionSample(AGENT), chunks = d.replay.chunks, tab = await open(AGENT)
  try {
    // inside chunk 1: a click on its first millisecond can round into the pause before it, which belongs to chunk 0
    await clickTimelineAt(tab.page, Math.round((chunks[1].start_ms + chunks[1].end_ms) / 2), d.timeline.duration_ms)
    assert.deepEqual(chunksAsked(tab.requests, AGENT), [0, 1, 2])
    await tab.page.locator('[aria-label="Playback speed"]').getByText("4×").click()
    const third = tab.page.waitForRequest((r) => r.url().endsWith(`/replay?chunk=3`), { timeout: WAIT_MS })
    await tab.page.getByRole("button", { name: "Play" }).click()
    await third
    const at = await position(tab.page)
    assert.ok(at >= chunks[2].start_ms, `chunk 3 was asked for at ${at} ms, before playback reached chunk 2 (${chunks[2].start_ms} ms)`)
    assert.ok(!chunksAsked(tab.requests, AGENT).includes(4), "chunk 4 was asked for too early")
  } finally { await tab.close() }
})

test("Jump to hand-off starts the player the API's lead before the next hand-off, then goes round to the first", async () => {
  const d = sessionSample(MIXED), lead = d.replay.handoff_lead_ms, [first, second] = d.timeline.handoffs
  assert.ok(d.replay.start_ms > first.at_ms && d.replay.start_ms < second.at_ms - lead, "the sample opens between the two hand-offs")
  const tab = await open(MIXED)
  try {
    await notePositions(tab.page)
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    assert.equal(await firstPosition(tab.page), second.at_ms - lead)
    await tab.page.getByRole("button", { name: "Pause" }).click() // a playing replay moves the position by itself
    await notePositions(tab.page)
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    assert.equal(await firstPosition(tab.page), first.at_ms - lead)
  } finally { await tab.close() }
})

test("a row of Pages visited starts the player where its page opened, by pointer or by keyboard", async () => {
  const d = sessionSample(MIXED), [, product, cart] = d.pages
  const tab = await open(MIXED)
  try {
    await notePositions(tab.page)
    await tab.page.locator("[data-pages] [data-page-row]").nth(2).click()
    assert.equal(await firstPosition(tab.page), cart.at_ms)
    await tab.page.getByRole("button", { name: "Pause" }).click() // it plays from there, as Jump to hand-off does
    await notePositions(tab.page)
    await tab.page.locator("[data-pages] [data-page-row]").nth(1).getByRole("button").press("Enter")
    assert.equal(await firstPosition(tab.page), product.at_ms)
  } finally { await tab.close() }
})

test("the lead before a hand-off is the API's setting, not a number of the page's own", async () => {
  const d = sessionSample(MIXED), lead = 5000, second = d.timeline.handoffs[1]
  const tab = await open(MIXED, { detail: { ...d, replay: { ...d.replay, handoff_lead_ms: lead } } })
  try {
    await notePositions(tab.page)
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    assert.equal(await firstPosition(tab.page), second.at_ms - lead)
  } finally { await tab.close() }
})

test("the cursor carries the name of who acts, and the name changes as playback crosses the hand-off", async () => {
  const d = sessionSample(MIXED), first = d.timeline.handoffs[0]
  const tab = await open(MIXED, { detail: { ...d, replay: { ...d.replay, start_ms: 0 } } })
  try {
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    const human = await tab.page.waitForSelector('.replayer-mouse[data-label="A human"]', { timeout: WAIT_MS })
    assert.equal(await human.getAttribute("data-who"), "human")
    await tab.page.waitForSelector(`.replayer-mouse[data-label="${d.session.agent}"][data-who="agent"]`, { timeout: WAIT_MS })
    assert.ok(await position(tab.page) >= first.at_ms, "the agent's name appeared before the hand-off")
  } finally { await tab.close() }
})

test("the cursor's label is drawn in the colours of who acts, from the theme's tokens", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED, { detail: { ...d, replay: { ...d.replay, start_ms: 0 } } })
  /** The label's colours when `who` acts, and the colours of that side's soft and text tokens. */
  const drawn = async (who) => {
    await tab.page.waitForSelector(`.replayer-mouse[data-who="${who}"]`, { timeout: WAIT_MS })
    return tab.page.evaluate((side) => {
      const token = (name) => {
        const probe = document.body.appendChild(document.createElement("i"))
        probe.style.color = `var(${name})`
        const colour = getComputedStyle(probe).color
        probe.remove()
        return colour
      }
      const label = getComputedStyle(document.querySelector(".replayer-mouse"), "::before")
      return { drawn: [label.backgroundColor, label.color], tokens: [token(`--${side}-soft`), token(`--${side}-foreground`)] }
    }, who)
  }
  try {
    const human = await drawn("human")
    assert.deepEqual(human.drawn, human.tokens)
    const stretch = d.timeline.segments.find((s) => s.who === "agent")
    await clickTimelineAt(tab.page, Math.round((stretch.start_ms + stretch.end_ms) / 2), d.timeline.duration_ms)
    const agent = await drawn("agent")
    assert.deepEqual(agent.drawn, agent.tokens)
    assert.notDeepEqual(agent.drawn, human.drawn)
  } finally { await tab.close() }
})

for (const [id, width] of [[MIXED, 1280], [MIXED, 485], [AGENT, 1280], [AUTOMATED, 485], [FREED, 1280]]) {
  test(`${id} at ${width} px: the timeline's segments and hand-offs sit within half a second of the API's times`, async () => {
    const d = sessionSample(id), tab = await open(id, { width })
    try {
      const drawn = await tab.page.evaluate(() => {
        const bar = document.querySelector("[data-timeline-bar]"), box = bar.getBoundingClientRect()
        const share = (x) => (x - box.left - bar.clientLeft) / bar.clientWidth
        return {
          segments: [...bar.querySelectorAll("[data-segment]")].map((s) => { const r = s.getBoundingClientRect(); return [share(r.left), share(r.right)] }),
          handoffs: [...document.querySelectorAll("[data-handoff]")].map((h) => share(h.getBoundingClientRect().left)),
        }
      })
      const duration = d.timeline.duration_ms
      assert.equal(drawn.segments.length, d.timeline.segments.length)
      d.timeline.segments.forEach((s, i) => {
        for (const [edge, ms] of [[drawn.segments[i][0], s.start_ms], [drawn.segments[i][1], s.end_ms]]) {
          assert.ok(Math.abs(edge * duration - ms) < HALF_SECOND_MS, `segment ${i} edge drawn at ${Math.round(edge * duration)} ms, the API says ${ms}`)
        }
      })
      d.timeline.handoffs.forEach((h, i) => assert.ok(Math.abs(drawn.handoffs[i] * duration - h.at_ms) < HALF_SECOND_MS, `hand-off ${i}`))
    } finally { await tab.close() }
  })
}

const FULL_SNAPSHOT = 2 // rrweb EventType.FullSnapshot: a whole page
const withoutPages = (body) => ({ ...body, events: body.events.filter((e) => e.type !== FULL_SNAPSHOT) })
const NO_PAGE_NOTE = '[data-replay-note="no-page"]'
const stageElements = (page) => page.evaluate(() => document.querySelector(".cake-replay iframe")?.contentDocument?.body?.querySelectorAll("*").length ?? 0)

test("a replay recorded without its page plays the pointer and says so under the stage, wherever it is", async () => {
  const d = sessionSample(AGENT), tab = await open(AGENT, { chunk: (n, body) => withoutPages(body) })
  try {
    assert.equal(await tab.page.getAttribute("[data-replay]", "data-replay"), "ready")
    await tab.page.waitForSelector(NO_PAGE_NOTE, { timeout: WAIT_MS })
    assert.equal(await stageElements(tab.page), 0, "the stage has no page to show")
    await clickTimelineAt(tab.page, d.replay.chunks.at(-1).start_ms + HALF_SECOND_MS, d.timeline.duration_ms) // the last chunk
    assert.equal(await tab.page.locator(NO_PAGE_NOTE).count(), 1)
  } finally { await tab.close() }
})

test("a replay with its page from the start never shows the note", async () => {
  const d = sessionSample(AGENT), tab = await open(AGENT)
  try {
    assert.ok(await stageElements(tab.page) > 0)
    assert.equal(await tab.page.locator(NO_PAGE_NOTE).count(), 0)
    await clickTimelineAt(tab.page, d.timeline.duration_ms / 2, d.timeline.duration_ms)
    assert.equal(await tab.page.locator(NO_PAGE_NOTE).count(), 0)
  } finally { await tab.close() }
})

test("the note goes once the playhead reaches the first page that was recorded, and the page shows", async () => {
  // the first two chunks lose their pages, so the first page left is chunk 3's
  const d = sessionSample(AGENT), page3 = sample(`replay/${AGENT}/3`).events.find((e) => e.type === FULL_SNAPSHOT)
  const tab = await open(AGENT, { chunk: (n, body) => (n < 2 ? withoutPages(body) : body) })
  try {
    await tab.page.waitForSelector(NO_PAGE_NOTE, { timeout: WAIT_MS })
    await clickTimelineAt(tab.page, page3.timestamp - d.replay.epoch_ms + HALF_SECOND_MS, d.timeline.duration_ms)
    await tab.page.waitForSelector(NO_PAGE_NOTE, { state: "detached", timeout: WAIT_MS })
    assert.ok(await stageElements(tab.page) > 0, "the stage shows the page")
  } finally { await tab.close() }
})

test("a chunk that doesn't come shows what happened and Try again, which then plays", async () => {
  const tab = await openTab(app)
  try {
    await tab.page.route(`**/api/session/${AGENT}/replay?chunk=0`, (route) => route.fulfill({ status: 503, json: { error: "AgentCake is busy." } }))
    await tab.page.goto(app.url(`#/sessions/${AGENT}`))
    await tab.page.waitForSelector('[data-replay="failed"]', { timeout: WAIT_MS })
    assert.match(await tab.page.locator('[data-replay="failed"]').innerText(), /Couldn't load the replay\. AgentCake is busy\./)
    await tab.page.unroute(`**/api/session/${AGENT}/replay?chunk=0`)
    await tab.page.getByRole("button", { name: "Try again" }).click()
    await tab.page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
  } finally { await tab.close() }
})

test("playing a replay asks nothing of any address but the page's own", async () => {
  const tab = await open(MIXED)
  try {
    await tab.page.getByRole("button", { name: "Play" }).click()
    await tab.page.waitForFunction(() => Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) > 53000, undefined, { timeout: WAIT_MS })
    const elsewhere = tab.requests.filter((u) => !u.startsWith(app.origin) && !u.startsWith("about:") && !u.startsWith("data:"))
    assert.deepEqual(elsewhere, [])
  } finally { await tab.close() }
})

const RRWEB_META = 4 // rrweb EventType.Meta: page address on full loads
/** Keeps only chunk 0's landing Meta (pointing at `href`) and strips all later Meta events, modelling an SPA. */
const onlyLandingMeta = (n, body, href) => ({
  ...body,
  events: n === 0
    ? body.events.map((e) => (e.type === RRWEB_META ? { ...e, data: { ...e.data, href } } : e))
    : body.events.filter((e) => e.type !== RRWEB_META),
})

test("SPA navigations update the address bar on Pages visited jumps, backward seeks and playback without extra rrweb Meta events", async () => {
  const d = sessionSample(AGENT), { origin, host } = new URL(d.replay.start_url)
  const pages = [
    { path: "/", at_ms: 134, duration_ms: 4866, actions: 1, who: "agent" },
    { path: "/pricing", at_ms: 5000, duration_ms: 10000, actions: 2, who: "agent" },
    { path: "/checkout?plan=pro", at_ms: 15000, duration_ms: 15000, actions: 2, who: "agent" },
    { path: "/", at_ms: 30000, duration_ms: 18000, actions: 2, who: "agent" },
  ]
  const detail = { ...d, pages, replay: { ...d.replay, start_url: `${origin}/` } }
  const tab = await open(AGENT, { detail, chunk: (n, body) => onlyLandingMeta(n, body, `${origin}/`) })
  const jumpAndPause = async (rowIndex) => {
    await tab.page.locator("[data-pages] [data-page-row]").nth(rowIndex).click()
    await tab.page.getByRole("button", { name: "Pause" }).click()
  }
  try {
    assert.equal(await address(tab.page), `${host}/`)
    await jumpAndPause(1)
    assert.equal(await address(tab.page), `${host}/pricing`)
    await jumpAndPause(2)
    assert.equal(await address(tab.page), `${host}/checkout?plan=pro`)
    await jumpAndPause(3)
    assert.equal(await address(tab.page), `${host}/`)
    // backward seek lands back on /checkout?plan=pro
    await clickTimelineAt(tab.page, 18000, d.timeline.duration_ms)
    assert.equal(await address(tab.page), `${host}/checkout?plan=pro`)
    // live playback crossing an SPA route boundary (4.5s -> 5s+) updates the address bar
    await clickTimelineAt(tab.page, 4500, d.timeline.duration_ms)
    assert.equal(await address(tab.page), `${host}/`)
    await tab.page.getByRole("button", { name: "Play" }).click()
    await tab.page.waitForFunction(
      (want) => Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) >= 5000 &&
        document.querySelector("[data-address]")?.textContent === want,
      `${host}/pricing`,
      { timeout: WAIT_MS },
    )
    await tab.page.getByRole("button", { name: "Pause" }).click()
  } finally { await tab.close() }
})

test("multi-tab SPA routes stay isolated per tab in the address bar across Follow and the tab picker", async () => {
  const d = sessionSample(TABS), { origin, host } = new URL(d.replay.start_url)
  const pages = [
    { path: "/tab1-home", at_ms: 140, duration_ms: 9860, actions: 2, who: "human", tab: 1 },
    { path: "/tab1-pricing", at_ms: 10000, duration_ms: 86400, actions: 5, who: "agent", tab: 1 },
    { path: "/tab2-home", at_ms: 20134, duration_ms: 9866, actions: 1, who: "agent", tab: 2 },
    { path: "/tab2-checkout", at_ms: 30000, duration_ms: 38000, actions: 3, who: "agent", tab: 2 },
  ]
  const tabs = [
    { ...d.tabs[0], replay: { ...d.tabs[0].replay, start_ms: 5000, start_url: `${origin}/tab1-home` } },
    { ...d.tabs[1], replay: { ...d.tabs[1].replay, start_url: `${origin}/tab2-home` } },
  ]
  const detail = { ...d, pages, tabs, replay: { ...d.replay, start_ms: 5000, start_url: `${origin}/tab1-home` } }
  const tab = await open(TABS, {
    detail,
    chunk: (n, body, tabId) => onlyLandingMeta(n, body, tabId === d.tabs[1].id ? `${origin}/tab2-home` : `${origin}/tab1-home`),
  })
  const waitTab = async (name) => {
    await tab.page.waitForFunction((want) => document.querySelector("[data-stage-tab]")?.textContent === want, name, { timeout: WAIT_MS })
    await tab.page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
  }
  try {
    assert.equal(await tab.page.locator("[data-stage-tab]").innerText(), "Tab 1")
    assert.equal(await address(tab.page), `${host}/tab1-home`)
    await clickTimelineAt(tab.page, 15000, d.timeline.duration_ms)
    assert.equal(await address(tab.page), `${host}/tab1-pricing`)
    // following the visitor into Tab 2's stretch shows Tab 2's SPA route
    await clickTimelineAt(tab.page, 40000, d.timeline.duration_ms)
    await waitTab("Tab 2")
    assert.equal(await address(tab.page), `${host}/tab2-checkout`)
    // switching to Tab 1 at the same overlapping moment (40s) keeps Tab 1's route and never leaks Tab 2's
    await pick(tab.page, "Tab shown in the replay", "Tab 1")
    await waitTab("Tab 1")
    assert.equal(await address(tab.page), `${host}/tab1-pricing`)
    // switching to Tab 2 via the tab picker updates back to Tab 2's SPA route
    await pick(tab.page, "Tab shown in the replay", "Tab 2")
    await waitTab("Tab 2")
    assert.equal(await address(tab.page), `${host}/tab2-checkout`)
    // returning to Follow after Tab 2 ends shows Tab 1's route, never Tab 2's
    await pick(tab.page, "Tab shown in the replay", "Follow the visitor")
    await clickTimelineAt(tab.page, 75000, d.timeline.duration_ms)
    await waitTab("Tab 1")
    assert.equal(await address(tab.page), `${host}/tab1-pricing`)
  } finally { await tab.close() }
})
