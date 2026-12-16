// The words the user typed, from the text Claude Code hands the mod at Enter.
//
// The app can add text the user never typed to a prompt: in the desktop app a side chat
// puts a <system-reminder> block in front of every prompt (once, "merge pr 22"
// was scored with that block, counted as a long task and held). Python's log reader drops
// the same blocks before it scores a prompt (src/headroom/ingest/parse.py, `_clean_text`),
// so the mod does too: the hold, the score and the log go by the user's words only.
// tests/test_mod_clean_sync.py keeps this list equal to Python's INJECTED_TAGS.

/** Blocks Claude Code injects into a prompt that the user didn't write. */
export const INJECTED_TAGS = [
  'system-reminder',
  'ide_opened_file',
  'ide_selection',
  'local-command-caveat',
  'local-command-stdout',
  'local-command-stderr',
  'bash-stdout',
  'bash-stderr',
  'task-notification',
  'wake',
  'relay',
  'create-pr-command',
  'project_claude_message',
  'browser_instruction',
] as const

const INJECTED = new RegExp(`<(${INJECTED_TAGS.join('|')})\\b[^>]*>[\\s\\S]*?</\\1>`, 'gi')

// "[Image #1]": an attached picture's marker, not words.
const IMAGE_MARKER = new RegExp('\\[Image[: #][^\\]]*\\]', 'g')

// A pasted block keeps its text (Python scores it too); only the wrapper tags go.
const PASTE_TAG = new RegExp('</?pasted_content\\b[^>]*>', 'gi')

/** The prompt without injected blocks, picture markers or paste wrappers, trimmed. */
export const userText = (text: string): string =>
  text.replace(INJECTED, '').replace(IMAGE_MARKER, '').replace(PASTE_TAG, '').trim()
