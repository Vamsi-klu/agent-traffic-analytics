// A session's timeline as one bar, on the session page and in each row of the session list (DESIGN.md §6.1, §6.4): who
// acted when over the whole visit, every tab on the one clock and no tab drawn. A minute or more in which none of its
// tabs was recording (from one tab's last recorded moment to the next tab's first) is shortened: drawn a fixed width, in
// the bar's own grey (no activity, as anywhere no one acted), and the session page writes how long it lasted, so a few
// seconds of activity in a long visit stay visible. Plain functions over the API's milliseconds (src/data/types.ts): the
// shortened stretches, who acted when across tabs, the pieces of the bar, where each piece goes on a bar so wide, and
// where a moment is on it and back.
// components/cake/timeline.tsx draws them.
import type { Handoff, Segment } from "@/data/types"

/** A stretch of a session, in ms on its clock. */
export type Stretch = { start_ms: number; end_ms: number }
/** What a session's timeline draws: who acted when, the hand-offs and the shortened stretches (idle); where the replay
 *  is; compact: a preview (hand-off labels without times, the times of the two ends only). */
export type TimelineView = {
  durationMs: number; segments: Segment[]; handoffs: Handoff[]; idle: Stretch[]; playheadMs?: number; compact?: boolean
}
/** A piece of the bar: a stretch of the visit drawn to scale, or a shortened one (idle). */
export type Piece = Stretch & { idle: boolean }
/** A piece at its place: left and width as percents of the bar. */
export type Placed = Piece & { left: number; width: number }
/** The least room a piece takes on the bar: a shortened stretch (on the session page its length is written in it) and
 *  any other. */
export type Room = { idle: number; piece: number }

/** At least a minute with no tab recording is shortened; a shorter pause stays to scale. */
export const IDLE_MIN_MS = 60_000

const point = (ms: number): Stretch => ({ start_ms: ms, end_ms: ms })
const lengthOf = (s: Stretch) => s.end_ms - s.start_ms

/** The stretches of at least minMs that none of `active` touches, before the first, between two or after the last,
 *  inside 0 … duration. */
export function idleStretches(active: Stretch[], durationMs: number, minMs = IDLE_MIN_MS): Stretch[] {
  const inside = (ms: number) => Math.min(durationMs, Math.max(0, ms))
  const found: Stretch[] = []
  let reach = 0
  for (const s of [...active].sort((a, b) => a.start_ms - b.start_ms)) {
    if (inside(s.start_ms) - reach >= minMs) found.push({ start_ms: reach, end_ms: inside(s.start_ms) })
    reach = Math.max(reach, inside(s.end_ms))
  }
  if (durationMs - reach >= minMs) found.push({ start_ms: reach, end_ms: durationMs })
  return found
}

/** The stretches a visit's timeline shortens: a minute or more in which none of its tabs was recording (`tabs`: when
 *  each tab's recording starts and ends, as the session list and the session page both have them); none for a session
 *  of one tab. */
export const breaksOf = (tabs: Stretch[] | undefined, durationMs: number): Stretch[] =>
  tabs && tabs.length > 1 ? idleStretches(tabs, durationMs) : []

/** Who acted when over all of a visit's tabs, as one bar shows it: the runs painted in time order, a later run over an
 *  earlier one where two tabs' runs overlap, a run of one moment over nothing (and left out inside a run of its own
 *  actor), and neighbours of one actor joined. */
export function flattenRuns(runs: Segment[]): Segment[] {
  let painted: Segment[] = []
  for (const run of [...runs].sort((a, b) => a.start_ms - b.start_ms)) {
    if (lengthOf(run) > 0) {
      painted = painted.flatMap((p) => (run.end_ms <= p.start_ms || p.end_ms <= run.start_ms ? [p]
        : [...(p.start_ms < run.start_ms ? [{ ...p, end_ms: run.start_ms }] : []), ...(run.end_ms < p.end_ms ? [{ ...p, start_ms: run.end_ms }] : [])]))
    } else if (painted.some((p) => p.who === run.who && lengthOf(p) > 0 && p.start_ms <= run.start_ms && run.start_ms <= p.end_ms)) continue
    painted.push(run)
  }
  const joined: Segment[] = []
  for (const p of painted.sort((a, b) => a.start_ms - b.start_ms)) {
    const last = joined[joined.length - 1]
    if (last && last.who === p.who && p.start_ms <= last.end_ms) joined[joined.length - 1] = { ...last, end_ms: Math.max(last.end_ms, p.end_ms) }
    else joined.push(p)
  }
  return joined
}

/** The pieces of the bar in time order: cut at each shortened stretch's ends. A moment of activity between two of them,
 *  or between one and an end of the bar, is a piece of its own. With no activity long enough to draw, nothing is
 *  shortened. */
export function piecesOf(durationMs: number, idle: Stretch[]): Piece[] {
  const cuts = [...new Set([0, durationMs, ...idle.flatMap((s) => [s.start_ms, s.end_ms])])]
    .filter((ms) => ms >= 0 && ms <= durationMs).sort((a, b) => a - b)
  const pieces: Piece[] = []
  for (let i = 1; i < cuts.length; i++) {
    const [start_ms, end_ms] = [cuts[i - 1], cuts[i]], gap = idle.some((s) => s.start_ms <= start_ms && end_ms <= s.end_ms)
    if (gap && (pieces.length === 0 || pieces[pieces.length - 1].idle)) pieces.push({ ...point(start_ms), idle: false })
    pieces.push({ start_ms, end_ms, idle: gap })
    if (gap && i === cuts.length - 1) pieces.push({ ...point(end_ms), idle: false })
  }
  if (idle.length && !pieces.some((p) => !p.idle && lengthOf(p) > 0)) return piecesOf(durationMs, [])
  return pieces.length ? pieces : [{ start_ms: 0, end_ms: durationMs, idle: false }]
}

/** A view's pieces (piecesOf). */
export const viewPieces = (view: Pick<TimelineView, "durationMs" | "idle">) => piecesOf(view.durationMs, view.idle)

/** Each piece at its place on a bar widthPx wide: every shortened stretch as wide as its room; the other pieces share
 *  the rest by how long they last, each at least its room. When the rooms alone are wider than the bar, each gives up
 *  the same share. */
export function placePieces(pieces: Piece[], widthPx: number, room: Room): Placed[] {
  const least = (p: Piece) => (p.idle ? room.idle : room.piece)
  const need = pieces.reduce((sum, p) => sum + least(p), 0)
  const squeeze = need > widthPx ? widthPx / need : 1
  const px = pieces.map((p) => (p.idle ? least(p) * squeeze : 0))
  const active = pieces.flatMap((p, i) => (p.idle ? [] : [i]))
  const free = widthPx - px.reduce((a, b) => a + b, 0)
  const fixed = new Set<number>()
  if (active.reduce((sum, i) => sum + least(pieces[i]) * squeeze, 0) >= free) active.forEach((i) => fixed.add(i))
  for (;;) { // the pieces too short for their room take it; the others share what is left by their length
    const open = active.filter((i) => !fixed.has(i))
    const budget = free - [...fixed].reduce((sum, i) => sum + least(pieces[i]) * squeeze, 0)
    const scale = budget / Math.max(1, open.reduce((sum, i) => sum + lengthOf(pieces[i]), 0))
    const short = open.filter((i) => lengthOf(pieces[i]) * scale < least(pieces[i]) * squeeze)
    if (short.length) { short.forEach((i) => fixed.add(i)); continue }
    for (const i of active) px[i] = fixed.has(i) ? least(pieces[i]) * squeeze : lengthOf(pieces[i]) * scale
    break
  }
  let left = 0
  return pieces.map((p, i) => {
    const placed = { ...p, left: (left * 100) / widthPx, width: (px[i] * 100) / widthPx }
    left += px[i]
    return placed
  })
}

/** Where a moment is on the bar, as a percent of its width. */
export function pctAt(placed: Placed[], ms: number): number {
  const piece = placed.find((p) => ms <= p.end_ms) ?? placed[placed.length - 1]
  if (!piece) return 0
  const share = lengthOf(piece) > 0 ? Math.min(1, Math.max(0, (ms - piece.start_ms) / lengthOf(piece))) : 0
  return piece.left + share * piece.width
}

/** The moment at a percent of the bar's width. */
export function msAt(placed: Placed[], pct: number): number {
  const piece = placed.find((p) => pct <= p.left + p.width) ?? placed[placed.length - 1]
  if (!piece) return 0
  const share = piece.width > 0 ? Math.min(1, Math.max(0, (pct - piece.left) / piece.width)) : 0
  return piece.start_ms + share * lengthOf(piece)
}
