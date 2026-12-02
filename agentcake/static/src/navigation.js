// AgentCake page script, part: a single-page app's page views.
//
// A page view is what PostHog counts as one ($pageview): each page load (cake.js's page record) and, as posthog-js
// does by default (capture_pageview 'history_change', packages/browser/src/extensions/history-autocapture.ts; MIT),
// each change of location.pathname within it, by pushState, replaceState or the back button; a change of the query
// string or the fragment alone is none. cake.js notes such a change with a "path" record (when, and the new path, which
// the address of every upload holds anyway). It compares the path whenever it records something and before each flush,
// so a navigation is seen with the first event after it or on the next timer/exit flush, and the page's history methods
// are left as they are. A path record is activity, as PostHog's $pageview is (session.js).

var path = null // the path of the last page view; null until the page record is made
var since = 0 // earliest valid time for the next path record (monotonic with the last page view)
var lastRaw = -1 // latest raw input timestamp seen on the current path

C.navigation = {
  /** From now on a new path is a page view (cake_main.js, right after the page record). */
  start: function () {
    path = location.pathname
    since = C.now()
    lastRaw = -1
  },
  /** A path record when the path changed since the last page view. `at`: a raw event's timestamp, bounded to
   * [since, now] and strictly after any raw input seen on the previous path, so the path record neither lands after
   * the event that triggered it nor steals an event from the previous route. Without a usable `at` it is now (never
   * before the last path record, so routes keep their order), or one clock step after that raw input while the clock
   * still shows its time (a coarse clock: a click whose handler changes the path, seen by the next replay record in
   * the same tick, stays on its own route). */
  check: function (at) {
    if (path === null) return
    if (location.pathname === path) {
      if (typeof at === 'number' && at > lastRaw && at <= C.now()) lastRaw = at
      return
    }
    path = location.pathname
    var now = C.now()
    var t = typeof at === 'number' && at >= since && at > lastRaw && at <= now ? at : Math.max(now, since)
    if (t <= lastRaw) t = C.round(lastRaw + 1 / CFG.time_precision)
    since = t
    lastRaw = typeof at === 'number' && at >= 0 && at <= now ? at : -1
    C.push('x', { t: t, ty: CFG.navigation.record, p: path })
  },
  /** The time of the last path record (or of the page view's start): a batch is never timed before it (transport.js),
   * so the batch that carries a new address does not open it before its path record. */
  last: function () {
    return since
  }
}
