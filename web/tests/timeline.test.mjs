// A session's timeline as one bar without the tabs (src/lib/timeline-bar.ts, components/cake/timeline.tsx; DESIGN.md
// §6.1, §6.4): a minute or more in which none of a visit's tabs was recording is cut out of the bar, a moment of activity
// between two breaks keeps a piece of its own, the pieces share the bar by how long they last with a least width each,
// a moment and a place on the bar map to each other, and every tab's runs are painted on the one bar. In Chromium,
// against the built app and the sample of a long visit across six tabs (session/3c8e-50, scripts/idle-sample.mjs): one
// bar shortened in three places, each the bar's own grey with no seam and how long it lasted written in it, the legend
// naming the grey No activity and nothing else for it, no tab drawn, the share in words only, every run drawn (a single
// action as a sliver) outside the shortened stretches, a click in one or elsewhere moves the replay there, and the
// visit's row in the list is one line shortened in the same places.
// Usage: node --test tests/
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { IDLE_MIN_MS, breaksOf, flattenRuns, idleStretches, msAt, pctAt, piecesOf, placePieces } from "../src/lib/timeline-bar.ts"
import { openTab, sessionSample, startApp } from "./app.mjs"

const LONG = "3c8e-50"
const WAIT_MS = 15000
const ROOM = { idle: 72, piece: 8 }
const kinds = (pieces) => pieces.map((p) => (p.idle ? "idle" : p.start_ms === p.end_ms ? "moment" : "active"))
const at = (ms) => ({ start_ms: ms, end_ms: ms })

test("a minute or more that nothing touches is a break, before the first moment and after the last too; a shorter pause is not", () => {
  assert.deepEqual(idleStretches([{ start_ms: 0, end_ms: 10_000 }, { start_ms: 70_000, end_ms: 80_000 }, { start_ms: 139_000, end_ms: 150_000 }], 150_000),
    [{ start_ms: 10_000, end_ms: 70_000 }])
  assert.deepEqual(idleStretches([{ start_ms: 100_000, end_ms: 110_000 }], 300_000), [{ start_ms: 0, end_ms: 100_000 }, { start_ms: 110_000, end_ms: 300_000 }])
  assert.equal(IDLE_MIN_MS, 60_000)
})

test("a visit's breaks are the minutes between its tabs' recordings, its pieces what is left; a session of one tab has none", () => {
  const d = sessionSample(LONG)
  const idle = breaksOf(d.tabs, d.timeline.duration_ms)
  assert.deepEqual(idle.map((s) => [s.start_ms, s.end_ms]), [[9_504, 1_040_000], [1_170_000, 1_480_000], [1_555_000, 2_160_000]])
  assert.deepEqual(kinds(piecesOf(d.timeline.duration_ms, idle)), ["active", "idle", "active", "idle", "active", "idle", "active"])
  assert.deepEqual(breaksOf([{ start_ms: 0, end_ms: 100 }], 3_600_000), [], "one tab")
  assert.deepEqual(breaksOf(undefined, 3_600_000), [])
})

test("a moment of activity between two breaks keeps a piece; with nothing but moments there is no break at all", () => {
  const pieces = piecesOf(300_000, [{ start_ms: 10_000, end_ms: 100_000 }, { start_ms: 100_000, end_ms: 250_000 }])
  assert.deepEqual(kinds(pieces), ["active", "idle", "moment", "idle", "active"])
  assert.equal(pieces[2].start_ms, 100_000)
  assert.deepEqual(kinds(piecesOf(200_000, [{ start_ms: 0, end_ms: 200_000 }])), ["active"])
})

test("the pieces fill the bar: breaks as wide as their room, the activity shared by length, no piece under its room", () => {
  const pieces = piecesOf(400_000, [{ start_ms: 30_000, end_ms: 300_000 }, { start_ms: 300_100, end_ms: 400_000 }])
  assert.deepEqual(kinds(pieces), ["active", "idle", "active", "idle", "moment"])
  const placed = placePieces(pieces, 600, ROOM), px = (p) => (p.width * 600) / 100
  assert.ok(Math.abs(placed.reduce((sum, p) => sum + p.width, 0) - 100) < 1e-9)
  placed.forEach((p) => assert.ok(Math.abs(px(p) - (p.idle ? ROOM.idle : px(p))) < 1e-9 && px(p) >= (p.idle ? ROOM.idle : ROOM.piece) - 1e-9))
  // 30 s, a tenth of a second and a moment: the short two take their room, the first the rest
  assert.deepEqual([px(placed[0]), px(placed[2]), px(placed[4])].map(Math.round), [600 - 2 * ROOM.idle - 2 * ROOM.piece, ROOM.piece, ROOM.piece])
  placed.forEach((p, i) => i && assert.ok(Math.abs(p.left - (placed[i - 1].left + placed[i - 1].width)) < 1e-9, "each piece starts where the last ends"))
})

test("on a bar narrower than the pieces' rooms, every piece gives up the same share and the bar is still filled", () => {
  const placed = placePieces(piecesOf(1_000_000, [{ start_ms: 1_000, end_ms: 400_000 }, { start_ms: 401_000, end_ms: 999_000 }]), 100, ROOM)
  assert.ok(Math.abs(placed.reduce((sum, p) => sum + p.width, 0) - 100) < 1e-9)
  const gaps = placed.filter((p) => p.idle)
  assert.ok(gaps.every((p) => Math.abs(p.width - gaps[0].width) < 1e-9))
})

test("a moment and a place on the bar map to each other, in order, inside the breaks too", () => {
  const d = sessionSample(LONG)
  const placed = placePieces(piecesOf(d.timeline.duration_ms, breaksOf(d.tabs, d.timeline.duration_ms)), 640, ROOM)
  let before = -1
  for (const ms of [0, 5_000, 9_504, 500_000, 1_040_000, 1_067_140, 1_200_000, 1_520_000, 2_000_000, 2_180_000, 2_205_000]) {
    const pct = pctAt(placed, ms)
    assert.ok(pct > before, `${ms} ms at ${pct}%`)
    before = pct
    assert.ok(Math.abs(msAt(placed, pct) - ms) < 1, `${ms} ms back from ${pct}%`)
  }
  assert.equal(pctAt(placed, 0), 0)
  assert.ok(Math.abs(pctAt(placed, d.timeline.duration_ms) - 100) < 1e-9)
})

test("every tab's runs on one bar: a later run over an earlier one, one actor's neighbours joined, another actor's moment kept", () => {
  const human = (start_ms, end_ms) => ({ who: "human", start_ms, end_ms }), agent = (start_ms, end_ms) => ({ who: "agent", start_ms, end_ms })
  assert.deepEqual(flattenRuns([human(0, 40), agent(20, 60), agent(30, 80), human(70, 100)]), [human(0, 20), agent(20, 70), human(70, 100)])
  assert.deepEqual(flattenRuns([agent(10, 30), human(15, 20)]), [agent(10, 15), human(15, 20), agent(20, 30)], "the earlier run shows again after")
  assert.deepEqual(flattenRuns([agent(10, 30), { who: "unsure", ...at(20) }, { who: "agent", ...at(25) }]), [agent(10, 30), { who: "unsure", ...at(20) }])
})

let app
before(async () => { app = await startApp() })
after(() => app?.close())

/** The long visit's page in a fresh tab, once its stage is past loading. */
async function open(width) {
  const tab = await openTab(app, { width })
  await tab.page.goto(app.url(`#/sessions/${LONG}`))
  await tab.page.waitForSelector('[data-replay]:not([data-replay="loading"])', { timeout: WAIT_MS })
  return tab
}
/** The Activity timeline's card. */
const card = (page) => page.locator("[data-timeline-bar]").locator("xpath=ancestor::*[@data-slot='card'][1]")
/** Where each of these is drawn: [left, right] in px. */
const boxes = (page, selector) => page.locator(selector).evaluateAll((els) => els.map((el) => { const r = el.getBoundingClientRect(); return [r.left, r.right] }))

test("one bar for the whole visit, shortened where no tab was recording: its own grey with no seam, and the length", async () => {
  const d = sessionSample(LONG), { page, close } = await open(1280)
  try {
    assert.equal(await page.locator("[data-timeline-bar]").count(), 1)
    assert.deepEqual(await page.locator("[data-idle]").allInnerTexts(), ["17m 10s", "5m 10s", "10m 05s"])
    assert.equal(await page.locator("[data-timeline-bar] svg").count(), 0, "no mark beside the lengths")
    const grey = await page.locator("[data-timeline-bar]").evaluate((bar) => getComputedStyle(bar).backgroundColor)
    for (const stretch of await page.locator("[data-idle]").all()) {
      assert.equal(await stretch.evaluate((el) => getComputedStyle(el).backgroundColor), "rgba(0, 0, 0, 0)", "no fill of its own: the bar's grey")
    }
    assert.notEqual(grey, "rgba(0, 0, 0, 0)")
    for (const mark of ["[data-tab-label]", "[data-tab-start]", "[data-piece]", "[data-cut]"]) assert.equal(await page.locator(mark).count(), 0, mark)
    const legend = await card(page).locator("[data-slot=card-action]").innerText()
    assert.deepEqual(legend.split("\n").filter(Boolean), ["Human", "Agent", "Unknown", "No activity"])
    assert.equal(await card(page).getByRole("img").count(), 0, "no bar of shares beside the timeline")
    const { human, agent, unsure } = d.session.share
    assert.match(await card(page).innerText(), new RegExp(`Share of actions: Human ${human}%, Agent ${agent}%, Unknown ${unsure}%`))
  } finally {
    await close()
  }
})

test("every run shows outside the shortened stretches, a single action as a sliver, and the hand-off where it happened", async () => {
  const d = sessionSample(LONG), { page, close } = await open(1280)
  try {
    const runs = await boxes(page, "[data-segment]"), shortened = await boxes(page, "[data-idle]")
    assert.equal(runs.length, flattenRuns(d.timeline.segments).length)
    const inside = ([left, right]) => shortened.some(([from, to]) => left > from + 0.5 && right < to - 0.5)
    runs.forEach((run, i) => {
      assert.ok(run[1] - run[0] >= 7.5, `run ${i} is ${run[1] - run[0]} px wide`)
      assert.ok(!inside(run), `run ${i} lies outside the shortened stretches`)
    })
    const [handoff] = await boxes(page, "[data-handoff]")
    assert.ok(handoff[0] > shortened[0][1] && handoff[0] < shortened[1][0], "the hand-off to the agent comes after the first shortened stretch")
  } finally {
    await close()
  }
})

test("at 485 px the shortened stretches keep their lengths and the page scrolls only down", async () => {
  const { page, close } = await open(485)
  try {
    assert.deepEqual(await page.locator("[data-idle]").allInnerTexts(), ["17m 10s", "5m 10s", "10m 05s"])
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
  } finally {
    await close()
  }
})

test("a click in a shortened stretch or between two moves the replay there", async () => {
  const { page, close } = await open(1280)
  const clickAt = async (x) => {
    const bar = await page.locator("[data-timeline-bar]").boundingBox()
    await page.mouse.click(x, bar.y + bar.height / 2)
  }
  const lands = (from, to) => page.waitForFunction(([low, high]) => {
    const ms = Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow"))
    return ms > low && ms < high
  }, [from, to], { timeout: WAIT_MS })
  try {
    await page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
    const [first, second, third] = await boxes(page, "[data-idle]")
    await clickAt((first[0] + first[1]) / 2) // the middle of the 17 minutes shortened
    await lands(9_504 + IDLE_MIN_MS, 1_040_000 - IDLE_MIN_MS)
    await clickAt((second[1] + third[0]) / 2) // between the second and the third: Tab 4's recording, no one acting
    await lands(1_480_000, 1_555_000)
  } finally {
    await close()
  }
})

test("the visit's row in the session list is one line shortened in the same places, no line of its own for a tab", async () => {
  const d = sessionSample(LONG), tab = await openTab(app)
  try {
    await tab.page.route("**/api/sessions*", async (route) => {
      const page = await (await route.fetch()).json()
      await route.fulfill({ json: { ...page, results: [d.session, ...page.results] } })
    })
    await tab.page.goto(app.url("#/sessions"))
    const row = tab.page.locator(`a[href="#/sessions/${LONG}"]`)
    await row.waitFor({ timeout: WAIT_MS })
    assert.equal(await row.locator("[data-mini-timeline]").count(), 1)
    assert.equal(await row.locator("[data-cut]").count(), 0, "no cut: the shortened stretches are the line's own grey")
    const widths = await row.locator("[data-mini-timeline] i").evaluateAll((els) => els.map((el) => parseFloat(el.style.width)))
    assert.ok(widths[0] > 2, `the human's first 9 seconds take ${widths[0]}% of the line, not their 0.4% of 36 minutes`)
    assert.equal(await row.locator('[aria-label^="Tab "]').count(), 0)
  } finally {
    await tab.close()
  }
})
