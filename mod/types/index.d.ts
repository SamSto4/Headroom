// The mod's state contract: what it keeps in $.state. Must stand alone (no imports).

/** One rubric point as the panel shows it. */
export type Row = {
  label: string
  isMet: boolean
  text: string
  /** Missing from the prompt but given earlier in this chat (the live view only). */
  isRecalled?: boolean
  /** Scoring v5: the prompt's own bars for this point, 0 (not covered) to 5. */
  bars: number
  /** Bars memory or project info adds (0 to 5 minus `bars`): drawn lighter, and counted in the score. */
  knownBars: number
  /** A missing point only (not met, not recalled): one of the GOOD example sentences for it
   *  (rules.json "examples"), shown under the row in the opened views. Absent: nothing is shown. */
  good?: string
}

/** What the held-prompt panel shows. Built by components/view.ts. */
export type HeldView = {
  kind: 'task' | 'rejection'
  /** The prompt as typed, shortened. Session memory only; never stored or logged. */
  prompt: string
  /** "1.4"; empty for a rejection, which is not scored. */
  score: string
  rows: Row[]
  /** The line in the "what to add" box. */
  add: string
  question: string
  /** The whole prompt, shown when the panel is clicked open. */
  fullPrompt: string
  /** "1.4 from this prompt + 0.4 from this chat"; empty when nothing was recalled. */
  scoreNote: string
  /** What Headroom knows about you, this project, this chat and where you are. */
  known: Known[]
}

/** One thing the coach knows beyond the prompt: who, and what. */
export type Known = { label: string; text: string }

/** The live score above the prompt box while a complex task is typed. Built by
 *  components/view.ts; clicked open to show everything before sending. */
export type LiveView = {
  /** "1.4/10 · add: where, finished product": the one line shown folded. */
  line: string
  /** The score shown, "1.8": the prompt's own, plus a small weight for points given
   *  earlier in this chat. */
  score: string
  /** "1.4 from this prompt + 0.4 from this chat"; empty when nothing was recalled. */
  scoreNote: string
  rows: Row[]
  /** The line in the "what to add" box; empty when nothing is missing. */
  add: string
  question: string
  /** What Headroom knows about you, this project, this chat and where you are. */
  known: Known[]
}

declare module 'claude-code' {
  interface PluginState {
    headroom: {
      held: HeldView | null
      live: LiveView | null
      isOpen: boolean
      /** The first-run tour's step, from 0; null when no tour shows. */
      tour: number | null
    }
  }
}
