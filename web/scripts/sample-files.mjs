// What the sample scripts share (tab-sample.mjs, idle-sample.mjs): the fixtures folder the dev, screenshot, visual and
// test servers answer from, reading and writing a sample in it, and a session's share of actions as the API counts it.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const fixtures = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src", "data", "fixtures")

/** A sample: fixtures/<name>.json, as JSON. */
export const read = (name) => JSON.parse(readFileSync(path.join(fixtures, `${name}.json`), "utf8"))

/** Writes a sample as the others are written: two spaces, a newline at the end. */
export function write(name, value) {
  mkdirSync(path.dirname(path.join(fixtures, `${name}.json`)), { recursive: true })
  writeFileSync(path.join(fixtures, `${name}.json`), `${JSON.stringify(value, null, 2)}\n`)
}

/** Each actor's share of the actions (their page opens left out), whole percents adding up to 100; all 0 for a
 *  session with no action, as the API gives (agentcake/api/actions.py share). */
export function share(actions) {
  const taken = actions.filter((a) => !a.what.startsWith("Open "))
  if (!taken.length) return { human: 0, agent: 0, unsure: 0 }
  const counts = ["human", "agent", "unsure"].map((who) => taken.filter((a) => a.who === who).length)
  const exact = counts.map((n) => (n * 100) / taken.length), whole = exact.map(Math.floor)
  const order = exact.map((e, i) => [whole[i] - e, i]).sort((a, b) => a[0] - b[0]).map(([, i]) => i)
  for (const i of order.slice(0, 100 - whole.reduce((a, b) => a + b, 0))) whole[i] += 1
  return { human: whole[0], agent: whole[1], unsure: whole[2] }
}
