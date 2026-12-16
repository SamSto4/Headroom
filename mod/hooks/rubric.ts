// The 7-point rubric (docs/rubric.md). Fixed rules only: words and patterns, no AI
// model and no weights, so the same prompt always gets the same score.
// The rules themselves live in src/headroom/rubric/rules.json, shared with the Python
// engine; this file only applies them.
// A point counts when it is fully or partly met.

import type { Level } from './profile'
import { RULES } from './rules.generated'
import type { LevelRule } from './rules.generated'

export const POINTS = ['goal', 'where', 'context', 'done', 'example', 'constraints', 'plan'] as const

export type Point = (typeof POINTS)[number]

// POINTS is written out so TypeScript knows the point names; it must match the shared file.
if (POINTS.join() !== RULES.points.join()) {
  throw new Error('mod/hooks/rubric.ts POINTS differs from rules.json: regenerate the rules')
}

/** The most matches a point keeps as evidence. */
export const MAX_MATCHES = 5

/** `evidence` is `matches[0]` (or ''): the words that made the point count. `matches`: every
 *  distinct match, trimmed, in text order, at most MAX_MATCHES. `bars` (scoring v5): 0 (not
 *  covered) to MAX_BARS, from this prompt alone. */
export type PointResult = { met: boolean; evidence: string; matches: string[]; bars: number }

export type Score = {
  points: Record<Point, PointResult>
  /** Points met: decides hold, tip and quiet. */
  met: number
  /** Scoring v5: 10 x (0.8 x covered/7 + 0.2 x bars/35), one decimal (score10Of). */
  score10: number
  missing: Point[]
  /** Points with at least one bar. */
  covered: number
  /** Bars over all points, 0 to 35. */
  bars: number
  /** The thing the prompt asks to work on ("the dashboard"), or '' (subjectOf). Optional so a
   *  hand-made Score in a test still type-checks; missing means none. */
  subject?: string
}

/** The shared rule file's pattern, as a RegExp (rules.json is the one place rules are written). */
export const rule = (name: string): RegExp => {
  const found = RULES.patterns[name]

  if (found === undefined) {
    throw new Error(`rules.json has no pattern named ${name}`)
  }

  return new RegExp(found.source, found.flags)
}

export const LABELS = RULES.labels as Record<Point, string>

/** What to say on a missing point's row. */
export const HINTS = RULES.hints as Record<Point, string>

/** Which missing points to name first when a prompt is held. */
export const PRIORITY = RULES.priority as Point[]

export const BUILD_VERBS = rule('build_verbs')

// "make sure" and "make certain" ask for a check, not for something to be built.
export const NOT_BUILD = rule('not_build')

// Requests with no clear object: "improve how things look", "work on the project".
export const VAGUE_VERBS = rule('vague_verbs')

const OTHER_VERBS = rule('other_verbs')

// A file, folder or path: "src/app.ts", "README.md", "site/". Not slash phrases such as
// "and/or" or "client/server", and not "e.g" or "U.S" (rules version 2, docs/rubric.md).
export const PATH = rule('path')

const NAMED_PLACE = rule('named_place')

const VAGUE_GOAL = RULES.vague_goal.map(p => new RegExp(p.source, p.flags))

const SYMPTOM = rule('symptom')

// A sentence: a vague phrase cancels Goal only in its own sentence.
const SENTENCE = rule('sentence')

const CONTEXT = rule('context')

const DONE = rule('done')

const EXAMPLE = rule('example')

const CONSTRAINTS = rule('constraints')

const PLAN = rule('plan')

// One text form for both engines (Python's `normalize`). Curly quotes become straight ones,
// every line break becomes \n, and every other space becomes a plain space. After it,
// JavaScript's \s, `.`, trim and split agree with Python's re.ASCII \s, `.`, strip and split.
// A fixed character map, not a rule (rules live in rules.json).
const NORMAL: Record<string, string> = {
  '\u2018': "'",
  '\u2019': "'",
  '\u201c': '"',
  '\u201d': '"',
  '\u2028': '\n',
  '\u2029': '\n',
}

for (const ch of '\u00a0\u1680\u202f\u205f\u3000\ufeff\x1c\x1d\x1e\x1f\x85') {
  NORMAL[ch] = ' '
}

for (let code = 0x2000; code <= 0x200a; code++) {
  NORMAL[String.fromCharCode(code)] = ' '
}

/** The text both engines score: straight quotes, \n line breaks, plain spaces. */
export const normalize = (text: string): string => {
  let out = ''

  for (let i = 0; i < text.length; i++) {
    const ch = text.charAt(i)

    if (ch === '\r') {
      out += '\n'
      i += text[i + 1] === '\n' ? 1 : 0
    } else {
      out += NORMAL[ch] ?? ch
    }
  }

  return out
}

/** Items without empties or repeats, at most MAX_MATCHES. */
const distinct = (found: Iterable<string>): string[] => {
  const out: string[] = []

  for (const item of found) {
    if (item !== '' && !out.includes(item)) {
      out.push(item)

      if (out.length === MAX_MATCHES) {
        break
      }
    }
  }

  return out
}

function* trimmed(re: RegExp, text: string): Generator<string> {
  for (const m of text.matchAll(new RegExp(re.source, re.flags.replace('g', '') + 'g'))) {
    yield m[0].trim()
  }
}

/** Every non-overlapping match, trimmed, without empties or repeats, at most MAX_MATCHES. */
export const all = (re: RegExp, text: string): string[] => distinct(trimmed(re, text))

/** `all`, leaving out a match that touches one of the `vague` spans (merged, in text order;
 *  Python's `_all_clear`). */
const allClear = (re: RegExp, text: string, vague: [number, number][]): string[] =>
  vague.length === 0
    ? all(re, text)
    : distinct(
        Array.from(text.matchAll(new RegExp(re.source, re.flags.replace('g', '') + 'g')), m => ({
          text: m[0].trim(),
          span: [m.index, m.index + m[0].length] as [number, number],
        }))
          .filter(f => hits(vague, f.span) < 0)
          .map(f => f.text),
      )

const yes = (matches: string[]): PointResult => ({ met: matches.length > 0, evidence: matches[0] ?? '', matches, bars: 0 })

// A named tool the result lives in: "in Google Slides", "in Mailchimp".
const NAMED_TOOL = rule('named_tool')

export const paths = (text: string): string[] => text.match(PATH) ?? []

export const words = (text: string): number => text.trim().split(/\s+/).filter(Boolean).length

/** Every match's start and end. */
export const spans = (re: RegExp, text: string): [number, number][] =>
  Array.from(text.matchAll(new RegExp(re.source, re.flags.replace('g', '') + 'g')), m => [m.index, m.index + m[0].length])

const overlaps = (a: [number, number], b: [number, number]): boolean => a[0] < b[1] && b[0] < a[1]

/** How many spans (non-overlapping, in text order) start before `pos`: a binary search, so
 *  long text stays fast. */
const startingBefore = (spans: [number, number][], pos: number): number => {
  let lo = 0
  let hi = spans.length

  while (lo < hi) {
    const mid = (lo + hi) >> 1

    if (spans[mid]![0] < pos) {
      lo = mid + 1
    } else {
      hi = mid
    }
  }

  return lo
}

/** The index of the span in `spans` (non-overlapping, in text order) that overlaps `span`
 *  and starts last before its end, or -1. */
const hits = (spans: [number, number][], span: [number, number]): number => {
  const i = startingBefore(spans, span[1]) - 1

  return i >= 0 && overlaps(spans[i]!, span) ? i : -1
}

type Found = { text: string; span: [number, number] }

/** Request-verb matches, pattern by pattern, in text order. "make sure" and "make certain"
 *  ask for a check, not for something to be built, so a verb inside them is dropped. */
export const requests = (text: string, patterns: RegExp[]): Found[] => {
  const checks = spans(NOT_BUILD, text)

  return patterns.flatMap(re =>
    Array.from(text.matchAll(new RegExp(re.source, re.flags.replace('g', '') + 'g')), m => ({
      text: m[0],
      span: [m.index, m.index + m[0].length] as [number, number],
    })).filter(f => hits(checks, f.span) < 0),
  )
}

/** The sentences, and which of them hold a vague phrase ("make it better"). */
const vagueSentences = (text: string): { sentences: [number, number][]; vague: Set<number> } => {
  const sentences = spans(SENTENCE, text)
  const vague = new Set<number>()

  for (const span of [...VAGUE_GOAL, VAGUE_VERBS].flatMap(re => spans(re, text))) {
    // From the last sentence starting at or before the vague phrase, every one it reaches.
    for (let i = Math.max(startingBefore(sentences, span[0] + 1) - 1, 0); i < sentences.length && sentences[i]![0] < span[1]; i++) {
      if (overlaps(sentences[i]!, span)) {
        vague.add(i)
      }
    }
  }

  return { sentences, vague }
}

/** Every request verb counts, unless it sits inside one of Goal's vague asks ("Don't make
 *  mistakes"), or its sentence also holds a vague phrase ("make it better") and nothing
 *  anchors the prompt (a symptom or a path). */
const goal = (text: string): PointResult => {
  const vagueAsks = vagueSpans('goal', text)
  // A verb inside a vague ask ("Don't make mistakes", "Make it like Apple.") is no request.
  let candidates = requests(text, [BUILD_VERBS, OTHER_VERBS]).filter(f => hits(vagueAsks, f.span) < 0)
  const isAnchored = SYMPTOM.test(text) || paths(text).length > 0

  if (candidates.length > 0 && !isAnchored) {
    const { sentences, vague } = vagueSentences(text)

    if (vague.size > 0) {
      // A request verb never holds . ! ? or a line break, so it lies in one sentence.
      candidates = candidates.filter(f => !vague.has(hits(sentences, f.span)))
    }
  }

  return yes(distinct(candidates.map(f => f.text.trim())))
}

/** All paths, then named places, then named tools. */
const where = (text: string): PointResult =>
  yes(distinct([...paths(text).map(p => p.trim()), ...all(NAMED_PLACE, text), ...all(NAMED_TOOL, text)]))

// Scoring v5 (rules.json "bars"): 0 to MAX_BARS bars per point.
const BARS = RULES.bars

/** The most bars a point can have. */
export const MAX_BARS = BARS.max

const asRule = (p: { source: string; flags: string }): RegExp => new RegExp(p.source, p.flags)

const TRIGGERS: Partial<Record<Point, RegExp>> = Object.fromEntries(Object.entries(BARS.triggers).map(([k, p]) => [k, asRule(p)]))

const MET_BY: Partial<Record<Point, RegExp>> = Object.fromEntries(Object.entries(BARS.met_by).map(([k, p]) => [k, asRule(p)]))

const DETAILS: Partial<Record<Point, RegExp[]>> = Object.fromEntries(
  Object.entries(BARS.details).map(([k, list]) => [k, list.map(asRule)]),
)

// What makes a met point specific ("exclusively", "existing", which part of a reference to follow).
const SPECIFICS: Partial<Record<Point, RegExp[]>> = Object.fromEntries(
  Object.entries(BARS.specifics).map(([k, list]) => [k, list.map(asRule)]),
)

// The vague forms of the other points ("Keep it simple", "like Apple."); Goal's are VAGUE_GOAL.
const VAGUE: Partial<Record<Point, RegExp[]>> = Object.fromEntries(
  Object.entries(RULES.vague).map(([k, list]) => [k, list.map(asRule)]),
)

/** Where the point's vague forms are ("Keep it simple", "like Apple."): merged, in text order,
 *  so `hits` can search them (Python's `_vague_spans`). */
const vagueSpans = (p: Point, text: string): [number, number][] => {
  const merged: [number, number][] = []
  const found = (VAGUE[p] ?? []).flatMap(re => spans(re, text)).sort((a, b) => a[0] - b[0] || a[1] - b[1])

  for (const [start, end] of found) {
    const last = merged[merged.length - 1]

    if (last !== undefined && start < last[1]) {
      last[1] = Math.max(last[1], end)
    } else {
      merged.push([start, end])
    }
  }

  return merged
}

// The whole prompt is a request with only a generic object ("I want to build a website").
const BARE_GOAL = asRule(BARS.bare_goal)

/** One of the trigger words with a real object meets the point too ("deploy it to Vercel",
 *  "I have 3 projects"). Its matches come after the rule's own, so the evidence of a point
 *  v4 already met does not change. */
const metBy = (p: Point, result: PointResult, text: string): PointResult => {
  const pattern = MET_BY[p]
  const extra = pattern === undefined ? [] : all(pattern, text)

  if (extra.length === 0) {
    return result
  }

  const matches = distinct([...result.matches, ...extra])

  return { ...result, met: true, evidence: matches[0] ?? '', matches }
}

/** The point's bars: 0 when not met, or for Goal when the whole prompt is a bare request;
 *  else 1 for the first detail and 1 for each further one, at most MAX_BARS. The details: the
 *  point's matches, then the trigger words for it, then its detail patterns, in that order;
 *  one inside an earlier one (either way, ignoring case) is the same detail. Then a bar for each
 *  of its specifics (from the labelled examples): counted even inside a detail, but not when
 *  it holds one, and once each. */
const graded = (p: Point, result: PointResult, text: string, isBare: boolean): PointResult => {
  if (!result.met || (p === 'goal' && isBare)) {
    return result
  }

  const trigger = TRIGGERS[p]
  const found = [
    ...result.matches,
    ...(trigger === undefined ? [] : all(trigger, text)),
    ...(DETAILS[p] ?? []).flatMap(re => all(re, text)),
  ]
  const kept: string[] = []

  for (const item of found) {
    const low = item.toLowerCase()

    if (low !== '' && !kept.some(k => k.includes(low) || low.includes(k))) {
      kept.push(low)

      if (kept.length === MAX_BARS) {
        break
      }
    }
  }

  const specific: string[] = []

  for (const re of SPECIFICS[p] ?? []) {
    for (const item of all(re, text)) {
      const low = item.toLowerCase()

      if (low !== '' && !kept.some(k => low.includes(k)) && !specific.some(s => s.includes(low) || low.includes(s))) {
        specific.push(low)
      }
    }
  }

  return { ...result, bars: Math.min(kept.length + specific.length, MAX_BARS) }
}

/** One of the GOOD examples for the point (Python's `example_for`): the n-th, wrapping
 *  around (a negative n counts from the end), so a caller can vary it by a hash and stay the
 *  same for the same prompt. */
export const exampleFor = (p: Point, n = 0): string => {
  const good = RULES.examples[p]?.good ?? []

  if (good.length === 0) {
    throw new Error(`rules.json has no GOOD example for ${p}`)
  }

  return good[((Math.trunc(n) % good.length) + good.length) % good.length]!
}

/** The score out of 10 for bars per point: 10 x (0.8 x covered/7 + 0.2 x bars/35) with
 *  rules.json's shares, to one decimal, rounding half up. Whole numbers only, so Python and
 *  JavaScript round alike. Bars past MAX_BARS (or below 0) count as MAX_BARS (0); names that
 *  are not points are ignored. */
export const score10Of = (bars: Partial<Record<string, number>>): number => {
  const each = POINTS.map(p => Math.min(Math.max(Math.trunc(bars[p] ?? 0), 0), MAX_BARS))
  const covered = each.filter(b => b > 0).length
  const num = BARS.covered_percent * MAX_BARS * covered + BARS.bars_percent * each.reduce((a, b) => a + b, 0)
  const den = POINTS.length * MAX_BARS

  return Math.floor((2 * num + den) / (2 * den)) / 10
}

// The person's level (rules.json "levels"): 1 just starting to 4 expert, or null
// when not answered, which is exactly as before levels.
const NO_LEVEL: LevelRule = { score_factor: 1, hold_below: RULES.limits.hold_below, examples: true, short_tip: false }

/** What the person's level changes (Python's `level_rule`): the weight on the number shown, how
 *  few points are held, whether a missing point shows a GOOD example, and whether the tip is short.
 *  null (or anything else that is not a level): as before levels. */
export const levelRule = (level: Level | null | undefined): LevelRule =>
  level === 1 || level === 2 || level === 3 || level === 4 ? RULES.levels[`${level}`] : NO_LEVEL

/** The weight on the number shown for the level (Python's `level_factor`): 1 for null. */
export const levelFactor = (level: Level | null | undefined): number => levelRule(level).score_factor

/** The number shown for a score at the person's level (Python's `level_score`): min(10, value x
 *  factor), one decimal, rounding half up. In whole numbers (tenths x hundredths), so Python and
 *  JavaScript round alike; 0 stays 0, and null changes nothing. */
export const levelScore = (value: number, level: Level | null | undefined): number => {
  const tenths = Math.floor(value * 10 + 0.5)
  const percent = Math.floor(levelFactor(level) * 100 + 0.5)

  return Math.min(100, Math.floor((tenths * percent + 50) / 100)) / 10
}

/** Scores a prompt on the 7 points. Pure: no files, no clock. */
export const score = (raw: string): Score => {
  const text = normalize(raw)
  const found: Record<Point, PointResult> = {
    goal: goal(text),
    where: where(text),
    context: yes(allClear(CONTEXT, text, vagueSpans('context', text))),
    done: yes(allClear(DONE, text, vagueSpans('done', text))),
    example: yes(allClear(EXAMPLE, text, vagueSpans('example', text))),
    constraints: yes(allClear(CONSTRAINTS, text, vagueSpans('constraints', text))),
    plan: yes(allClear(PLAN, text, vagueSpans('plan', text))),
  }
  const isBare = BARE_GOAL.test(text.trim())
  const points = Object.fromEntries(POINTS.map(p => [p, graded(p, metBy(p, found[p], text), text, isBare)])) as Record<
    Point,
    PointResult
  >
  const met = POINTS.filter(p => points[p].met).length
  const bars = Object.fromEntries(POINTS.map(p => [p, points[p].bars]))

  return {
    points,
    met,
    score10: score10Of(bars),
    // What the user is asked for: every point with no bar, so a bare request ("build a website",
    // Goal met for the verdict but no bar) asks for its goal too.
    missing: PRIORITY.filter(p => points[p].bars === 0),
    covered: POINTS.filter(p => points[p].bars > 0).length,
    bars: POINTS.reduce((sum, p) => sum + points[p].bars, 0),
    subject: subjectOf(text),
  }
}

const SUBJECT = RULES.subject
const EVERY_REQUEST = new RegExp(BUILD_VERBS.source, BUILD_VERBS.flags.includes('g') ? BUILD_VERBS.flags : `${BUILD_VERBS.flags}g`)
const CLAUSE_END = new RegExp(SUBJECT.clause_end.source, SUBJECT.clause_end.flags)
const SPACES = new RegExp(SUBJECT.spaces.source, SUBJECT.spaces.flags)

/** The thing the prompt asks to work on (Python's `subject_of`): the words after
 *  the first request verb that gives one, to the end of its clause or a stop word, with a leading
 *  determiner swapped ('build a dashboard that ...' -> 'the dashboard'). '' when none: the hints
 *  stay plain. `text` is normalized. Display only. */
export const subjectOf = (text: string): string => {
  for (const m of text.matchAll(EVERY_REQUEST)) {
    const rest = text.slice(m.index + m[0].length)
    const end = CLAUSE_END.exec(rest)
    let words = (end === null ? rest : rest.slice(0, end.index))
      .split(SPACES)
      .map(w => w.replace(/^[`"']+|[`"']+$/g, ''))
      .filter(w => w !== '')
    const det = words.length > 0 ? SUBJECT.determiners[words[0]!.toLowerCase()] : undefined

    if (det !== undefined) {
      words = words.slice(1)
    }

    const found: string[] = []

    for (const w of words) {
      if (SUBJECT.stop.includes(w.toLowerCase())) {
        break
      }

      found.push(w)
    }

    if (found.length > 0 && found.length <= SUBJECT.max_words && !SUBJECT.vague.includes(found[0]!.toLowerCase())) {
      return (det === undefined ? found : [det, ...found]).join(' ')
    }
  }

  return ''
}

/** The points' hints for the add line (Python's `named_hints`): the first hint
 *  that can name the prompt's subject names it, later ones say "it"; with no subject, the plain
 *  hints. */
export const namedHints = (points: readonly Point[], result: Score): string[] => {
  let thing = result.subject ?? ''

  return points.map(p => {
    const about = (RULES.hints_about as Partial<Record<string, string>>)[p]

    if (about === undefined || thing === '') {
      return HINTS[p]
    }

    const hint = about.replace('{thing}', thing)
    thing = 'it'

    return hint
  })
}
