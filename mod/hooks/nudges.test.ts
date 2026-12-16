import { expect, test } from 'claude-code/testing'

import { decide, holdoutDraw, isAccepted, newState, parseCatalog } from './nudges'
import type { Catalog, Metrics, Nudge } from './nudges'

const nudge = (over: Partial<Nudge> = {}): Nudge => ({
  id: 'caveman-at-80',
  skill: 'caveman',
  when: { metric: 'window_use_ratio', op: '>=', value: 0.8 },
  cooldown_prompts: 10,
  max_per_session: 1,
  holdout: 0,
  message: 'near limit',
  ...over,
})
const catalog = (...nudges: Nudge[]): Catalog => ({ version: 1, nudges })
const ALL = new Set(['caveman', 'handoff', 'grill-me'])

test('a rule fires when its metric passes the threshold, and not below it', () => {
  const c = catalog(nudge())
  expect(decide(c, { window_use_ratio: 0.79 }, ALL, newState(), 'a')).toBeUndefined()
  expect(decide(c, { window_use_ratio: 0.8 }, ALL, newState(), 'a')?.nudge.id).toBe('caveman-at-80')
})

test('an unknown metric or a wrong type keeps the rule quiet', () => {
  const c = catalog(nudge())
  expect(decide(c, {}, ALL, newState(), 'a')).toBeUndefined()
  expect(decide(c, { window_use_ratio: true }, ALL, newState(), 'a')).toBeUndefined()
})

test('a rule stays silent when its skill is not installed or the list is unknown', () => {
  const c = catalog(nudge())
  expect(decide(c, { window_use_ratio: 0.9 }, new Set(['handoff']), newState(), 'a')).toBeUndefined()
  expect(decide(c, { window_use_ratio: 0.9 }, undefined, newState(), 'a')).toBeUndefined()
})

test('cooldown and the cap per session stop a nudge repeating', () => {
  const c = catalog(nudge({ cooldown_prompts: 3, max_per_session: 2 }))
  const state = newState()
  const m: Metrics = { window_use_ratio: 0.9 }
  const fired = Array.from({ length: 12 }, () => decide(c, m, ALL, state, 'a') !== undefined)
  // Fires on prompt 1, waits 3 prompts, fires on prompt 4, then the cap of 2 is reached.
  expect(fired.map((f, i) => (f ? i + 1 : 0)).filter(Boolean)).toEqual([1, 4])
})

test('at most one nudge per prompt: the first eligible rule wins, the next waits its turn', () => {
  const second = nudge({ id: 'handoff-on-topic-change', skill: 'handoff', when: { metric: 'topic_changed', op: '==', value: true } })
  const c = catalog(nudge(), second)
  const m: Metrics = { window_use_ratio: 0.9, topic_changed: true }
  const state = newState()
  expect(decide(c, m, ALL, state, 'a')?.nudge.id).toBe('caveman-at-80')
  expect(decide(c, m, ALL, state, 'a')?.nudge.id).toBe('handoff-on-topic-change')
})

test('the holdout is repeatable and holds back about its share, still counting the firing', () => {
  expect(holdoutDraw('c', 'n', 1)).toBe(holdoutDraw('c', 'n', 1))
  const all = catalog(nudge({ holdout: 1, max_per_session: 1 }))
  const state = newState()
  expect(decide(all, { window_use_ratio: 1 }, ALL, state, 'a')?.shown).toBe(false)
  expect(state.fired['caveman-at-80']?.count).toBe(1)
  expect(decide(catalog(nudge({ holdout: 0 })), { window_use_ratio: 1 }, ALL, newState(), 'a')?.shown).toBe(true)

  const draws = Array.from({ length: 2000 }, (_, i) => holdoutDraw(`chat-${i}`, 'caveman-at-80', 1))
  const share = draws.filter(d => d < 0.1).length / draws.length
  expect(share).toBeGreaterThan(0.07)
  expect(share).toBeLessThan(0.13)
})

test('a catalog that is not usable means no nudges; one bad rule drops only itself', () => {
  expect(parseCatalog('not json')).toBeUndefined()
  expect(parseCatalog('{"nudges": 3}')).toBeUndefined()
  const good = nudge()
  const parsed = parseCatalog(JSON.stringify({ version: 1, nudges: [good, { id: 'x' }, { ...good, id: 'y', when: { metric: 'evil', op: '>=', value: 1 } }] }))
  expect(parsed?.nudges.map(n => n.id)).toEqual(['caveman-at-80'])
})

test('accepted means the suggested command within the next two prompts; /clear counts for a handoff', () => {
  expect(isAccepted('caveman', ['/caveman', 'x'])).toBe(true)
  expect(isAccepted('caveman', ['do this', 'and that', '/caveman'])).toBe(false)
  expect(isAccepted('handoff', ['/clear'])).toBe(true)
  expect(isAccepted('caveman', ['/clear'])).toBe(false)
  expect(isAccepted('grill-me', ['/grill-me build a page'])).toBe(true)
})

test('the context-fill rule fires at 70% full and not below, and a new topic goes first', () => {
  const fill = nudge({
    id: 'handoff-on-context-fill',
    skill: 'handoff',
    when: { metric: 'context_fill', op: '>=', value: 0.7 },
    cooldown_prompts: 20,
  })
  const topic = nudge({ id: 'handoff-on-topic-change', skill: 'handoff', when: { metric: 'topic_changed', op: '==', value: true } })
  const c = catalog(topic, fill)
  expect(decide(c, { context_fill: 0.69 }, ALL, newState(), 'a')).toBeUndefined()
  expect(decide(c, { context_fill: 0.7 }, ALL, newState(), 'a')?.nudge.id).toBe('handoff-on-context-fill')
  expect(decide(c, { context_fill: 0.9, topic_changed: true }, ALL, newState(), 'a')?.nudge.id).toBe('handoff-on-topic-change')
})
