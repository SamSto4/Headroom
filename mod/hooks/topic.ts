// Did the chat move to a different subject? Two uses: what the chat gave
// earlier (Where, Context, Constraints) stops applying, and the handoff nudge can fire.
// Pure and cheap: the words and file names of one prompt against those of the chat so far.

const STOP = new Set(
  ('about above after again also because before being build change create could does done each file files from have here ' +
    'into just like make more most need only other over please should some such than that their them then there these ' +
    'they this those through want what when where which while will with would your add use using work make sure update ' +
    'fix new now get let run set code project').split(' '),
)

// No backslashes in these patterns: inside a string they would be swallowed. A Windows path simply
// splits at its backslashes, which still leaves each file name whole.
const NOT_WORD = new RegExp('[^a-z0-9_./-]+')
const EDGES = new RegExp('^[._/-]+|[._/-]+$', 'g')
const EXTENSION = new RegExp('[.][a-z0-9]{1,5}$')
const WORD = new RegExp('^[a-z][a-z0-9_-]{3,}$')
const BACKSLASH = String.fromCharCode(92)

/** A path or a file name: it names a place, so sharing one is the same subject. */
const isFileLike = (token: string): boolean => token.includes('/') || token.includes(BACKSLASH) || EXTENSION.test(token)

/** A prompt's content words (4+ letters, no filler) and its file names. */
export const topicWords = (text: string): Set<string> => {
  const out = new Set<string>()

  // Anything that is not a letter, digit, dot, dash, underscore or slash ends a word.
  for (const raw of text.toLowerCase().split(NOT_WORD)) {
    const token = raw.replace(EDGES, '')

    if (token === '') {
      continue
    }

    // A file name or path: keep it whole, and its last part (login.ts from src/auth/login.ts).
    if (isFileLike(token)) {
      out.add(token)
      out.add(token.split(BACKSLASH).join('/').split('/').pop() as string)
      continue
    }

    if (WORD.test(token) && !STOP.has(token)) {
      out.add(token)
    }
  }

  return out
}

/**
 * True when the new prompt shares nothing worth naming with what the chat was about: no common
 * file and fewer than two common words. A chat with no topic yet has nothing to leave. When in
 * doubt this says "new topic": the cost is asking for Where again, not a wrong score.
 */
export const isNewTopic = (known: ReadonlySet<string>, text: string): boolean => {
  if (known.size === 0) {
    return false
  }

  let common = 0

  for (const w of topicWords(text)) {
    if (known.has(w)) {
      if (isFileLike(w)) {
        return false
      }

      common += 1
    }
  }

  return common < 2
}

/** The chat's topic after another prompt: kept and widened when it is the same subject, replaced when not. */
export const nextTopic = (known: ReadonlySet<string>, text: string): Set<string> =>
  isNewTopic(known, text) ? topicWords(text) : new Set([...known, ...topicWords(text)])
