/** The session categories, as agentcake/data/judging.en.json names them, read when the pages are built
 *  (vite.config.ts), so every page, badge and filter says the same word as the API and the categories block:
 *  1 a verdict for each session (Human, Agent, Bot), a Human session cake couldn't tell marked thin evidence, an Agent
 *  session split into Agent only and Human + agent; 2 which agent: its label (the API writes it: the product's or
 *  tool's name, or what the evidence shows of one no name fits, and gives its parts beside it: the name, the operator
 *  and the form, which the pages read, never the label's words) and how sure a name is. A stretch the behavior model
 *  couldn't tell is unsure ("Unknown" in bars, timelines and layers). */
import type { AgentForm, AgentName, AgentTurns, Certainty, Evidence, SessionSummary, Verdict } from "@/data/types"

/** One category: its name and a sentence on what it means. */
export type Category = { label: string; about: string }
export type Taxonomy = {
  title: string
  /** Which visits get a session at all, and which crawlers never do: the paragraphs under the categories block. */
  counted: string[]
  verdicts: Record<Verdict, Category>
  unsure: Category
  evidence: Record<Evidence, Category>
  turns: Record<AgentTurns, Category>
  /** How sure a name is, the word for an agent no name fits, and what the labels the API writes are made of: each form
   *  a label can write after the name, the operator or Unnamed (kinds), an operator's agent range, the products that
   *  come in more than one form, and the separator between a label's parts. */
  names: Record<Certainty | "unnamed", Category> & {
    kinds: Record<AgentForm, Category>
    operator: { about: string }
    forms: { products: string[]; kinds: Record<string, AgentForm> }
    separator: string
  }
}

export const TAXONOMY: Taxonomy = import.meta.env.VITE_TAXONOMY

/** In the order the filters, the top block and the categories block list them. */
export const VERDICT_ORDER: Verdict[] = ["human", "agent", "bot"]
export const TURNS_ORDER: AgentTurns[] = ["agent_only", "human_agent"]

/** The word for an agent no product name fits. */
export const UNNAMED = TAXONOMY.names.unnamed.label

/** Whose avatar an agent gets, its label's first part as the API gives it: its name, else the operator of the agent
 *  range it came from, else Unnamed (the one grey avatar), whatever form follows. */
export const avatarName = (agent: Pick<AgentName, "name" | "operator">) => agent.name ?? agent.operator ?? UNNAMED

/** What an agent's label says on hover and on focus, a sentence a line: how sure a named agent's name is (none when
 *  that isn't known); for an agent from an operator's agent range, the range's sentence and, when the label goes on,
 *  what its form shows; for an unnamed one, what its form shows, or Unnamed's sentence. From the label's parts the API
 *  gives (operator, form), never its words. */
export function agentAbout(agent: Pick<AgentName, "name" | "operator" | "form" | "certainty">): string[] {
  const { names } = TAXONOMY
  if (agent.name) return agent.certainty ? [names[agent.certainty].about] : []
  const form = agent.form ? [names.kinds[agent.form].about] : []
  if (agent.operator) return [names.operator.about.replace("{operator}", agent.operator), ...form]
  return form.length ? form : [names.unnamed.about]
}

/** The agents a session or a tab names, as AgentName: every one of a session more than one acted in, else its one. */
export const agentsOf = (s: Pick<SessionSummary, "agent" | "agent_label" | "agent_category" | "agent_operator" | "agent_form" | "certainty" | "agents">): AgentName[] =>
  s.agents ?? [{ name: s.agent, label: s.agent_label ?? UNNAMED, category: s.agent_category, operator: s.agent_operator,
    form: s.agent_form, certainty: s.certainty }]
