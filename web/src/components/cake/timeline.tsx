// Who acted when: the segmented bar (rows) and the session timeline (replay page). DESIGN.md §6
// The components draw percents; spansOf() turns the API's milliseconds (src/data/types.ts) into them, and
// lib/timeline-bar.ts places the pieces of a shortened bar. A session's timeline is one bar for the whole visit, every
// tab on the one clock and no tab drawn. Its grey track means no activity: no one acted then. A minute or more in which
// none of its tabs was recording is shortened: the same grey, with no seam, and on the session page it says how long it
// lasted. On the replay page the session timeline is also the replay's position control: click or drag to move the
// replay, arrow keys step, Home and End go to the ends.
import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type RefObject } from "react"
import type { Segment, SessionSummary, Timeline } from "@/data/types"
import { clock, duration, shortDuration } from "@/lib/format"
import { TAXONOMY } from "@/lib/taxonomy"
import { breaksOf, flattenRuns, msAt, pctAt, piecesOf, placePieces, viewPieces, type Placed, type Room, type Stretch, type TimelineView } from "@/lib/timeline-bar"
import { cn } from "@/lib/utils"
import { WORDS } from "@/lib/words"

export type { TimelineView }
export type SegKind = "h" | "a" | "u"
/** A stretch of a bar drawn in time order (rows: widths only). */
export type Seg = { kind: SegKind; pct: number }
/** A stretch of a timeline at its place: left and width as percents of the bar, gaps left empty. */
export type Span = { kind: SegKind; left: number; width: number }
/** A hand-off on the session timeline: where (percent), its label, and the label's row (1 when it would touch the
 *  label before it, so no two labels overlap at any width). */
export type HandoffMark = { at: number; label: string; row: 0 | 1 }

const KIND: Record<Segment["who"], SegKind> = { human: "h", agent: "a", unsure: "u" }
/** Each kind's fill, in bars, timelines and the legend's swatches: the verdict colours, Unknown's dots. */
export const segClass: Record<SegKind, string> = { h: "bg-human", a: "bg-agent", u: "pattern-dots" }
const segName: Record<SegKind, string> = { h: TAXONOMY.verdicts.human.label, a: TAXONOMY.verdicts.agent.label, u: TAXONOMY.unsure.label }
/** How far an arrow key moves the replay. */
const KEY_STEP_MS = 5000
/** Hand-off labels closer than this share of the timeline would touch at the narrowest width (485 px): the later one
 *  takes the other row. ("Hand-off to agent 0:38" is a little longer than the earlier "Agent takes over 0:38".) */
const LABEL_ROOM_PCT = 50
/** The least room of each piece of the session timeline (px): a shortened stretch with its whole length in it
 *  ("18m 26s"), any other piece; on a bar too narrow for these, a shortened stretch with whole minutes ("18m"). */
const ROOMS: Room[] = [{ idle: 72, piece: 8 }, { idle: 44, piece: 6 }]
/** A row's shortened stretches and pieces, as percents of the row's line (no length is written there). */
const ROW_ROOM: Room = { idle: 4, piece: 1 }
/** What a shortened stretch needs for its length in full and in whole minutes; the least width of a run (a single
 *  action is a run of one moment); the width laid out before the bar is measured (px). */
const FULL_PX = 64, SHORT_PX = 40, SLIVER_PX = 8, UNMEASURED_PX = 640

/** A length or position as a percent of a session (ms × 100 first, so whole percents stay exact). */
export const pctOf = (ms: number, totalMs: number) => (totalMs > 0 ? (ms * 100) / totalMs : 0)

/** How a bar drawn in time reads aloud: who acted from when to when ("Agent 0:00–0:31, Human 0:40–1:27"). */
export const timeLabel = (segments: Segment[]) =>
  segments.map((s) => `${segName[KIND[s.who]]} ${clock(s.start_ms)}–${clock(s.end_ms)}`).join(", ")

/** The API's segments at their places in the session (a row's timeline). */
export const spansOf = (segments: Segment[], durationMs: number): Span[] =>
  segments.map((s) => ({ kind: KIND[s.who], left: pctOf(s.start_ms, durationMs), width: pctOf(s.end_ms - s.start_ms, durationMs) }))

// Tick labels: the first step from this list that cuts the session into at most MAX_TICK_STEPS parts; an inner tick
// closer to the end than half a step is left out so two labels never touch.
const TICK_STEPS_MS = [5_000, 10_000, 15_000, 30_000, 60_000, 120_000, 300_000, 600_000, 900_000, 1_800_000, 3_600_000]
const MAX_TICK_STEPS = 4

function ticks(durationMs: number) {
  const step = TICK_STEPS_MS.find((s) => durationMs / s <= MAX_TICK_STEPS) ?? TICK_STEPS_MS[TICK_STEPS_MS.length - 1]
  const inner: number[] = []
  for (let t = step; t < durationMs - step / 2; t += step) inner.push(t)
  return [0, ...inner, durationMs].map(clock)
}

/** A session's timeline from the API as SessionTimeline's view. tabs: when each tab's recording starts and ends, for a
 *  session of more than one: every tab's runs on the one bar (flattenRuns) and its shortened stretches (breaksOf);
 *  compact = previews. */
export function timelineView(t: Timeline, { playheadMs, compact = false, tabs }: { playheadMs?: number; compact?: boolean; tabs?: Stretch[] } = {}): TimelineView {
  const several = tabs !== undefined && tabs.length > 1
  return { durationMs: t.duration_ms, segments: several ? flattenRuns(t.segments) : t.segments, handoffs: t.handoffs,
    idle: breaksOf(tabs, t.duration_ms), playheadMs, compact }
}

/** A row's timeline as the session page draws it: one line, every tab's runs, shortened in the same places. */
export function rowView(s: Pick<SessionSummary, "duration_ms" | "segments" | "tabs">): TimelineView {
  const runs = s.tabs ? s.tabs.flatMap((t) => t.segments) : s.segments ?? []
  return timelineView({ duration_ms: s.duration_ms, segments: runs, handoffs: [] }, { tabs: s.tabs })
}

function segsFrom(human: number, agent: number, unsure: number): Seg[] {
  return ([["h", human], ["a", agent], ["u", unsure]] as [SegKind, number][]).filter(([, p]) => p > 0).map(([kind, pct]) => ({ kind, pct }))
}

/** Each run at its place, as percents of the bar. A run too short to see is a sliver `least` px wide (of a bar widthPx
 *  wide), kept inside the piece it starts in, so it never reaches into a shortened stretch. */
function placeRuns(placed: Placed[], runs: Segment[], widthPx: number, least: number) {
  return runs.map((s, i) => {
    const p = placed.find((q) => !q.idle && q.start_ms <= s.start_ms && s.start_ms <= q.end_ms) ?? { left: 0, width: 100 }
    let left = pctAt(placed, s.start_ms), width = pctAt(placed, s.end_ms) - left
    const sliver = Math.min((least * 100) / widthPx, p.width)
    if (width < sliver) { width = sliver; left = Math.min(Math.max(left, p.left), p.left + p.width - sliver) }
    return { i, kind: KIND[s.who], left, width }
  })
}

/** The line's frame in a row: its height and its look, the session timeline's own, smaller. */
const ROW_LINE = "h-3.5 minimal:h-2"
const ROW_FRAME = "border-2 border-line bg-card minimal:border-0 minimal:bg-secondary"

/** Small segmented bar. With spans: a row's timeline, each stretch at its place in the session with the gaps between
 *  them (spansOf); with view: a row's timeline as the session page draws it, shortened in the same places (rowView);
 *  without: shares of who acted, read as those shares. The label is the bar's text for screen readers
 *  only (DESIGN.md §11), no hover box: the rows show who acted where. */
export function MiniTimeline({ human = 0, agent = 0, unsure = 0, spans, view, label: given, className }: {
  human?: number; agent?: number; unsure?: number; spans?: Span[]; view?: TimelineView; label?: string; className?: string
}) {
  const label = given ?? `${segName.h} ${human}%, ${segName.a} ${agent}%, ${segName.u} ${unsure}%`
  const frame = cn("w-full min-w-20 overflow-hidden rounded-full", ROW_FRAME, ROW_LINE, className)
  if (view) {
    // a row is laid out in percents: its shortened stretches and slivers take a share of the line
    const placed = placePieces(viewPieces(view), 100, ROW_ROOM)
    return (
      <div role="img" aria-label={label} data-mini-timeline="" className={cn("relative", frame)}>
        {placeRuns(placed, view.segments, 100, ROW_ROOM.piece).map((r) => <i key={r.i} className={cn("absolute inset-y-0 block", segClass[r.kind])} style={{ left: `${r.left}%`, width: `${r.width}%` }} />)}
      </div>
    )
  }
  if (spans) {
    return (
      <div role="img" aria-label={label} data-mini-timeline="" className={cn("relative", frame)}>
        {spans.map((s, i) => <i key={i} className={cn("absolute inset-y-0 block", segClass[s.kind])} style={{ left: `${s.left}%`, width: `${s.width}%` }} />)}
      </div>
    )
  }
  return (
    <div role="img" aria-label={label} className={cn("flex gap-0.5", frame)}>
      {segsFrom(human, agent, unsure).map((s, i) => (
        <i key={i} className={cn("block h-full", segClass[s.kind])} style={{ width: `${s.pct}%` }} />
      ))}
    </div>
  )
}

/** The replay's position on the timeline: where it is (ms), how it reads ("0:52 of 1:36 · Agent") and where to go. */
export type TimelineSeek = { durationMs: number; valueMs: number; valueText: string; onSeek: (ms: number) => void }

/** The timeline as the replay's position control: the slider's props (role, value, keys) and the pointer's (click or
 *  drag) for the bar, a pointer's place measured inside the bar's frame and turned into a moment by `toMs`. */
function useSeekControl(seek: TimelineSeek | undefined, bar: RefObject<HTMLDivElement | null>, toMs: (share: number) => number) {
  const dragging = useRef(false)
  const msAtPointer = (clientX: number) => {
    const el = bar.current
    if (!el || !seek || !el.clientWidth) return 0
    return toMs(Math.min(1, Math.max(0, (clientX - el.getBoundingClientRect().left - el.clientLeft) / el.clientWidth)))
  }
  const press = (e: PointerEvent<HTMLDivElement>) => {
    if (!seek) return
    dragging.current = true
    e.currentTarget.setPointerCapture(e.pointerId)
    seek.onSeek(msAtPointer(e.clientX))
  }
  const drag = (e: PointerEvent<HTMLDivElement>) => { if (dragging.current) seek?.onSeek(msAtPointer(e.clientX)) }
  const release = () => { dragging.current = false }
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!seek) return
    const to = { ArrowLeft: seek.valueMs - KEY_STEP_MS, ArrowDown: seek.valueMs - KEY_STEP_MS, ArrowRight: seek.valueMs + KEY_STEP_MS,
      ArrowUp: seek.valueMs + KEY_STEP_MS, Home: 0, End: seek.durationMs }[e.key]
    if (to === undefined) return
    e.preventDefault()
    seek.onSeek(Math.min(seek.durationMs, Math.max(0, to)))
  }
  return seek && {
    role: "slider", tabIndex: 0, "aria-label": WORDS.replayPosition, "aria-valuemin": 0, "aria-valuemax": Math.round(seek.durationMs),
    "aria-valuenow": Math.round(seek.valueMs), "aria-valuetext": seek.valueText, onKeyDown: key,
    onPointerDown: press, onPointerMove: drag, onPointerUp: release, onPointerCancel: release,
  }
}

/** The bar's width in px, measured (the first layout before it is measured takes UNMEASURED_PX). */
function useWidth(bar: RefObject<HTMLDivElement | null>) {
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const el = bar.current
    if (!el) return
    const measure = () => setWidth(el.clientWidth)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [bar])
  return width || UNMEASURED_PX
}

/** A shortened stretch's length as it fits in its width (px): in full, in whole minutes, or not at all. */
function shortenedText(p: Placed, widthPx: number) {
  const px = (p.width * widthPx) / 100, ms = p.end_ms - p.start_ms
  return px >= FULL_PX ? duration(ms) : px >= SHORT_PX ? shortDuration(ms) : ""
}

/** The hand-off marks with their labels, each at `at` (where the new actor's first run starts on the bar). */
function handoffMarks(view: TimelineView, at: (ms: number) => number): HandoffMark[] {
  return view.handoffs.reduce<HandoffMark[]>((marks, h) => {
    const word = h.to === "agent" ? WORDS.toAgent : WORDS.toHuman
    const x = at(h.at_ms), before = marks[marks.length - 1]
    const row = before && x - before.at < LABEL_ROOM_PCT ? ((1 - before.row) as 0 | 1) : 0
    return [...marks, { at: x, label: view.compact ? word : `${word} ${clock(h.at_ms)}`, row }]
  }, [])
}

function Ticks({ ticks }: { ticks: string[] }) {
  return <div className="mt-1 flex justify-between font-mono text-xs text-faint-foreground">{ticks.map((t) => <span key={t}>{t}</span>)}</div>
}

/** The session timeline: one bar for the whole visit with who acted when (a single action as a sliver) on its grey track
 *  (no activity), the hand-off marks with their labels above, and the playhead. A minute or more in which no tab was
 *  recording is shortened: the same grey with no seam, with how long it lasted written in it. With `seek`
 *  it is the replay's position control, which says who acts at its position (valueText). The segments' colours are the
 *  verdicts', named by the legend beside the timeline: no hover box on them. A bar shortened nowhere is drawn as it
 *  always was. */
export function SessionTimeline({ view, seek }: { view: TimelineView; seek?: TimelineSeek }) {
  const bar = useRef<HTMLDivElement>(null)
  const widthPx = useWidth(bar)
  const { durationMs, idle } = view
  // laid out again only when the bar's width or its shortened stretches change, never as the playhead moves
  const placed = useMemo(() => {
    const pieces = piecesOf(durationMs, idle)
    const need = (room: Room) => pieces.reduce((sum, p) => sum + (p.idle ? room.idle : room.piece), 0)
    return placePieces(pieces, widthPx, ROOMS.find((room) => need(room) <= widthPx) ?? ROOMS[ROOMS.length - 1])
  }, [durationMs, idle, widthPx])
  const at = (ms: number) => pctAt(placed, ms)
  const control = useSeekControl(seek, bar, (share) => msAt(placed, share * 100))
  // a hand-off is the new actor's first action: its mark goes where that run's sliver starts
  const marks = handoffMarks(view, (ms) => placeRuns(placed, [{ who: "agent", start_ms: ms, end_ms: ms }], widthPx, SLIVER_PX)[0].left)
  const shortened = placed.filter((p) => p.idle)
  return (
    <div>
      <div className={cn("relative", marks.some((h) => h.row) ? "pt-14" : "pt-7")}>
        <div ref={bar} {...control} data-timeline-bar=""
          className={cn("relative h-9 touch-none overflow-hidden rounded-xl border-2 border-line bg-card minimal:border-0 minimal:bg-secondary", seek && "cursor-pointer outline-none focus-visible:ring-3 focus-visible:ring-ring/50")}>
          {shortened.map((p) => (
            <span key={p.start_ms} data-idle="" className="absolute inset-y-0 flex items-center justify-center text-xs font-bold whitespace-nowrap text-muted-foreground minimal:font-medium" style={{ left: `${p.left}%`, width: `${p.width}%` }}>
              {shortenedText(p, widthPx)}
            </span>
          ))}
          {placeRuns(placed, view.segments, widthPx, SLIVER_PX).map((r) => (
            <div key={r.i} data-segment={r.kind} className={cn("absolute inset-y-0", segClass[r.kind], r.i > 0 && "border-l-2 border-card")} style={{ left: `${r.left}%`, width: `${r.width}%` }} />
          ))}
          {view.playheadMs !== undefined && <span aria-hidden data-playhead="" className="absolute inset-y-0 w-1 -translate-x-1/2 rounded-sm bg-foreground" style={{ left: `${at(view.playheadMs)}%` }} />}
        </div>
        <div aria-hidden className="pointer-events-none absolute inset-x-0.5 top-0 -bottom-1 minimal:inset-x-0">
          {marks.map((h) => (
            <span key={`${h.at}-${h.label}`} data-handoff="" className={cn("absolute bottom-0 border-l-3 border-dashed border-foreground minimal:border-l-2", h.row ? "top-7" : "top-0")} style={{ left: `${h.at}%` }}>
              <b className={cn("absolute top-0 z-10 rounded-full", h.at > 70 ? "-translate-x-full" : h.at < 30 ? "-translate-x-2" : "-translate-x-1/2", " border-2 border-line bg-highlight px-2 text-xs font-extrabold whitespace-nowrap text-highlight-foreground minimal:border-0 minimal:font-semibold")}>{h.label}</b>
            </span>
          ))}
        </div>
      </div>
      <Ticks ticks={view.compact || shortened.length ? [clock(0), clock(view.durationMs)] : ticks(view.durationMs)} />
    </div>
  )
}
