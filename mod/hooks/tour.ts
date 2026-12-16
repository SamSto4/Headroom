// The first-run tour's wiring: when it shows, what moves it on, and the file
// that says it was seen. The words and the drawing are in ../components/tour*.
//
// It shows once. The first time a surface that can draw it is there after the mod is
// installed (the terminal at the start of a chat, or the desktop app or VS Code when it
// attaches, which may be later), a "seen" file is written in Headroom's data folder (the
// folder the mod's log is in) and the tour shows; with the file there it never shows by
// itself again. With no surface to draw on (a script) nothing is written, so the tour is
// still to come. If the file cannot be checked or written there is no tour, rather than one
// that would show every time. /headroom-tour shows it again and leaves the file alone.
//
// Moving on: the "⏎ Next" button works everywhere. In the terminal a plain Enter at an empty
// prompt box is taken too (a `ui.key` hook; the terminal alone raises it) and Escape ends the
// tour (and still reaches the prompt, so it can always stop Claude).
// A prompt always wins: Enter on a draft sends it and ends the tour, and a held prompt's
// panel or a draft's live score is drawn instead of the tour.
//
// The first step is a question: how long the person has used A.I. and how good
// they are at it. A level's button, or in the terminal a digit 1 to 4 at an empty prompt
// box, saves the level (./profile.ts: one local file) and moves on. Next, Enter or Skip
// there moves on and saves nothing. /headroom-tour asks again, and a new pick replaces the old.

import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, RenderElement, RenderInput } from 'claude-code'

import { afterKey, isQuestion, isStep, levelOfKey, nextStep, TOUR_NOTE } from '../components/tour'
import { TourIde } from '../components/tour-ide'
import { TourTerminal } from '../components/tour-terminal'
import { dataFolder } from './datadir'
import { writeLevel } from './profile'
import type { Level } from './profile'

export const TOUR_COMMAND = 'headroom-tour'

/** What /headroom-tour answers when the tour could not be shown. */
export const TOUR_FAILED_NOTE = 'The Headroom tour could not be shown. Try /headroom-tour again.'

/** The file that says the tour was shown, in Headroom's data folder. */
export const seenPath = (data: string): string => `${data.replace(/[\\/]+$/, '')}/tour-seen`

// The step shown, from 0; null when no tour shows.
const tourStep = atom({ plugin: 'headroom', key: 'tour' } as const, null)

// The step the band is drawing now, kept here too so a key at the prompt is answered at
// once, with no read; null whenever the band is not drawing the tour (no tour, or a held
// panel, a live score or a survey is there instead), so no key is taken for a tour that
// cannot be seen.
let shown: number | null = null
// The tour's step whether or not the band is drawing it just now: a prompt that is sent ends
// the tour even while its draft's live score is drawn in the tour's place.
let kept: number | null = null
// Writes of the step still on their way: while one is, a drawing may have read the step
// before it, and must not put that older step back in `shown`.
let writing = 0

async function show($: EngineInterface, step: number | null) {
  shown = step
  kept = step
  writing++

  try {
    await update($, tourStep, () => step)
  } catch (error) {
    // Nothing was drawn: no tour shows, so no key is the tour's.
    shown = null
    kept = null
    throw error
  } finally {
    writing--
  }
}

/** The band is drawing something else (a held panel, a live score, a survey): until the
 *  tour is drawn again, no key at the prompt is the tour's. */
export function tourHidden() {
  shown = null
}

/** Whether a surface is there to draw the tour: one named by the caller, or any attached. */
async function canDraw($: EngineInterface, isSurfaceKnown: boolean): Promise<boolean> {
  if (isSurfaceKnown) {
    return true
  }

  return (await $.session.surfaces().catch(() => [])).length > 0
}

/** The tour, if a surface can draw it and it was never shown. */
async function begin($: EngineInterface, isSurfaceKnown: boolean) {
  // Nothing to draw on (a script, or an app that has not attached yet): nothing is claimed,
  // so the tour is still to come when a surface attaches.
  if (!(await canDraw($, isSurfaceKnown))) {
    return
  }

  const data = await dataFolder($)

  if (data === undefined) {
    return
  }

  const path = seenPath(data)

  // Only a plain "no such file" starts it: an answer that is not `false`, or none, does not.
  if ((await $.fs.exists(path)) !== false) {
    return
  }

  // Written first, and only while the file is still absent (`ifVersion: 0`: of two chats
  // starting at once, one alone creates it; its folder is made if need be). The tour shows
  // only for the chat whose write landed, so it can never show twice.
  const made = await $.fs.write(path, 'seen\n', { ifVersion: 0 })

  if (made?.isSet !== true) {
    return
  }

  await show($, 0)
}

/** A chat starts (called from the mod's one session.start hook), drawing on `surface` if it
 *  has one yet. In the background: a chat never waits for the tour, and nothing it does can
 *  fail the hook. */
export function tourOnStart($: EngineInterface, hasSurface: boolean) {
  try {
    // Registered each time a chat starts: a reload drops it.
    void $.command
      .register({ name: TOUR_COMMAND, description: 'Show the short Headroom tour again: how the score works.' })
      .catch(() => undefined)
    void begin($, hasSurface).catch(() => undefined)
  } catch {
    // Fail open: no tour.
  }
}

/**
 * A prompt is submitted (called from the mod's one prompt.submit hook). A prompt always wins:
 * sending one ends the tour; Enter with nothing typed, where a surface raises that as a
 * submit, moves it on. Either way the prompt goes on as it came: nothing is waited for.
 */
export function tourOnSubmit($: EngineInterface, e: { text: string; command?: unknown; origin: { kind: string } }) {
  try {
    const isTyped = e.origin.kind === 'composer' || e.origin.kind === 'bridge'

    if (!isTyped || e.command !== undefined) {
      return
    }

    if (e.text.trim() !== '') {
      if (kept !== null) {
        void show($, null).catch(() => undefined)
      }
    } else if (shown !== null) {
      void show($, nextStep(shown)).catch(() => undefined)
    }
  } catch {
    // Fail open: the tour stays as it is.
  }
}

/** A key at the prompt, as `ui.key` hands it: the key, its modifiers, and what it is bound to. */
export type PromptKey = { key: string; ctrl?: true; shift?: true; meta?: true; action?: string }

/**
 * A key at the terminal's prompt while the band draws the tour on `step` (null: it does not).
 * Answers whether the tour takes the key; a key it does not take goes on to the prompt.
 *
 * Only a plain key is the tour's: one with ctrl, shift or meta is the prompt's. Enter moves
 * the tour on, and is taken, only when it is the key that sends (`chat:submit`; someone who
 * bound Enter to a new line keeps that) and the box is empty. Escape ends the tour whatever
 * is in the box and is never taken, so it still stops Claude mid-turn. A digit 1 to 4 is
 * the tour's only on the question and with an empty box: it picks that level. The step is
 * shown (and a level saved) in the background, so the key is answered without waiting.
 */
export async function tourKey(
  e: PromptKey,
  step: number | null,
  /** The prompt box as it stands; a read that fails counts as a draft, so Enter stays the prompt's. */
  readBox: () => Promise<string>,
  /** Shows a step, or ends the tour (null); with a level, saves it first. */
  go: (step: number | null, level?: Level) => void,
): Promise<boolean> {
  if (step === null || e.ctrl === true || e.shift === true || e.meta === true) {
    return false
  }

  // A digit anywhere but on the question is the prompt's, with no look at the box.
  if (levelOfKey(e.key) !== undefined && !isQuestion(step)) {
    return false
  }

  if (e.key === 'return' && e.action !== 'chat:submit') {
    return false
  }

  const isBoxEmpty =
    e.key === 'escape' ||
    (await readBox().then(
      text => text.trim() === '',
      () => false,
    ))
  const after = afterKey(step, e.key, isBoxEmpty)

  if (after.step !== step) {
    go(after.step, after.level)
  }

  return after.isTaken
}

/** The tour's own hooks: its slash command, a surface attaching and, in the terminal, its
 *  keys. Each passes on whatever it does not take, and fails open. */
export const registerTour = (on: Parameters<Register>[0]) => {
  on('command.run', { command: TOUR_COMMAND }, async $ => {
    await show($, 0)

    return { text: TOUR_NOTE }
  }).catch(() => ({ text: TOUR_FAILED_NOTE }))

  // The desktop app or VS Code joins the chat, perhaps well after it started: a surface that
  // can draw the tour is there now. After the engine has taken it in, and never waited for.
  on('session.attach', async ($, e, next) => {
    const joined = await next(e)
    void begin($, true).catch(() => undefined)

    return joined
  }).catch(($, e, next) => next(e))

  // The terminal: Enter, Escape and the digits 1 to 4 at the prompt while the tour shows
  // (each key is named: a `ui.key` hook takes no pattern). The engine waits 50 ms at most for
  // the answer, so with no tour, and for a digit off the question, the key is passed on at once.
  for (const key of ['return', 'escape', '1', '2', '3', '4'] as const) {
    on('ui.key', { component: 'Prompt', key }, async ($, e, next) => {
      const isTaken = await tourKey(
        e,
        shown,
        async () => (await $.prompt.read()).text,
        (step, level) => {
          if (level !== undefined) {
            void writeLevel($, level).catch(() => undefined)
          }

          void show($, step).catch(() => undefined)
        },
      )

      return isTaken ? {} : next(e)
    }).catch(($, e, next) => next(e))
  }
}

/** The tour's drawing for the band above the prompt, or undefined when no tour shows. */
export async function drawTour($: EngineInterface, e: RenderInput<'AbovePrompt'>): Promise<RenderElement | undefined> {
  const value = await read($, tourStep)
  const step = isStep(value) ? value : null

  // In step with what is drawn (after a reload the step is still kept but `shown` has
  // started over), unless a newer step is on its way: then this reading is the older one.
  if (writing === 0) {
    shown = step
    kept = step
  }

  if (step === null) {
    return undefined
  }

  const ui = $.ui.resolve(e)
  const onNext = async () => {
    await show($, nextStep(step))
  }
  // Skip ends the tour; on the question it passes the question only, so the tour still shows.
  const onSkip = async () => {
    await show($, isQuestion(step) ? nextStep(step) : null)
  }
  // A level that cannot be saved is not saved, and the tour moves on all the same.
  const onPick = async (level: Level) => {
    await writeLevel($, level).catch(() => undefined)
    await show($, nextStep(step))
  }

  return e.surface === 'terminal'
    ? TourTerminal(ui, { step, columns: e.props.bodyColumns, maxRows: e.props.maxRows, onNext, onSkip, onPick })
    : TourIde(ui, { step, onNext, onSkip, onPick })
}
