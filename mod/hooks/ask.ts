// The "??" that asks for a score. Like the "!!" that skips a hold, it is a mark the person
// types for the mod, not a scoring rule: the rules stay in rules.json, and this file has none.

/** A trailing "??" after a space asks for a score (the keyboard's way to the strip's Score
 *  button). The space keeps an ordinary "what??" as it was typed: unscored and sent whole. */
const ASKED = /(^|\s)\?\?\s*$/

/** True when the prompt ends with the "??" that asks for a score, and has something to score. */
export const asksScore = (text: string): boolean => ASKED.test(text) && text.replace(ASKED, '').trim() !== ''

/** The prompt without the "??" that asks for a score; unchanged when it does not ask. */
export const withoutAsk = (text: string): string => (asksScore(text) ? text.replace(ASKED, '').trimEnd() : text)
