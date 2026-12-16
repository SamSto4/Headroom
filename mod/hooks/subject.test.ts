import { expect, test } from 'claude-code/testing'

import { addLine, decide, endGoalQuestion } from './gate'
import { SUBJECTS } from './golden-cases'
import { HINTS, namedHints, normalize, score, subjectOf } from './rubric'

// The thing a prompt asks to work on: the mod finds the same words as Python
// (tests/fixtures/prompt_subjects.jsonl) and names them in the same add line.
test('pure: the mod finds the same subject as Python and names it in the same add line', () => {
  expect(SUBJECTS.length).toBeGreaterThan(10)

  for (const c of SUBJECTS) {
    expect(subjectOf(normalize(c.prompt))).toBe(c.subject)
    expect(score(c.prompt).subject).toBe(c.subject)
    expect(addLine(score(c.prompt))).toBe(c.add)
  }
})

test('pure: the first hint names the subject, the next says "it", the question stays plain', () => {
  const result = score('build a dashboard that tracks monthly expenses for my small team')
  expect(addLine(result)).toBe('where (which file or page holds the dashboard) and finished product (what does done look like for it)')
  expect(endGoalQuestion(result)).toBe('How will you check it worked?')
  // Goal has no named hint, so the subject waits for the next point that has one.
  expect(namedHints(['goal', 'where', 'done'], result)).toEqual([
    HINTS.goal,
    'which file or page holds the dashboard?',
    'what does done look like for it?',
  ])
})

test('pure: with no subject the hints are the plain ones, and the score never changes', () => {
  const vague = score('build something cool for the site and make it nice to use')
  expect(vague.subject).toBe('')
  expect(namedHints(['where', 'done'], vague)).toEqual([HINTS.where, HINTS.done])

  // The subject is display only: same points, number and verdict with it or without it.
  const named = score('build a dashboard that tracks monthly expenses for my small team')
  const unnamed = { ...named, subject: '' }
  expect(decide('build a dashboard that tracks monthly expenses for my small team').verdict).toBe(
    decide('build the dashboard that tracks monthly expenses for my small team').verdict,
  )
  expect(addLine(unnamed)).toBe(`where (${HINTS.where.replace(/\?$/, '')}) and finished product (${HINTS.done.replace(/\?$/, '')})`)
})
