import { expect, test } from 'claude-code/testing'

import { isNewTopic, nextTopic, topicWords } from './topic'

const MENU = 'Build a menu page in src/menu/page.tsx for the bakery, because customers keep phoning to ask'

test('topic words: content words and file names, no filler', () => {
  const words = topicWords(MENU)
  expect(words.has('bakery')).toBe(true)
  expect(words.has('src/menu/page.tsx')).toBe(true)
  expect(words.has('page.tsx')).toBe(true)
  expect(words.has('because')).toBe(false)
  expect(words.has('a')).toBe(false)
  expect(words.has('for')).toBe(false)
})

test('the same subject shares a file or two words; a different one shares neither', () => {
  const known = topicWords(MENU)
  expect(isNewTopic(known, "Let's make a web page for the bakery")).toBe(false)
  expect(isNewTopic(known, 'Fix the crash in page.tsx')).toBe(false)
  expect(isNewTopic(known, 'Build an invoice payment webhook for Stripe retries')).toBe(true)
  // One shared word is not enough.
  expect(isNewTopic(known, 'Build a bakery invoice report')).toBe(true)
})

test('a chat with no topic yet has nothing to leave', () => {
  expect(isNewTopic(new Set(), 'Build an invoice payment webhook')).toBe(false)
})

test('the topic is widened on the same subject and replaced on a new one', () => {
  const known = topicWords(MENU)
  const same = nextTopic(known, 'Add opening hours to the bakery page')
  expect(same.has('customers')).toBe(true)
  expect(same.has('hours')).toBe(true)
  const other = nextTopic(known, 'Build an invoice payment webhook for Stripe retries')
  expect(other.has('customers')).toBe(false)
  expect(other.has('invoice')).toBe(true)
})
