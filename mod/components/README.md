# Headroom mod components

The held-prompt panel: what you see above the prompt box when Headroom holds a prompt.

| File | What it is |
| --- | --- |
| `held-panel-terminal.tsx` | The panel in the terminal. Folded: two rows (name, "prompt held", score, "more"; then what to add). Opened: bordered box, score top right, the whole prompt, one row per point, WHAT TO ADD, what Headroom knows, key hints. |
| `held-panel-ide.tsx` | The panel in the desktop app and VS Code. Folded: two lines (name, "Prompt held" pill, score, what to add; then **Edit** / **Send anyway** / **More**). Opened: the card with the big score, the whole prompt, rows, the dashed "WHAT TO ADD" box and what Headroom knows. |
| `live-strip-terminal.tsx`, `live-strip-ide.tsx` | The live score while a complex task is typed: one line folded, the same full view opened. |
| `bars.ts` | The bar beside each point: 5 cells from a row's `bars` and `knownBars` when it has them, else full / half / empty. Terminal █▒░, desktop ▬▭. |
| `rows.tsx` | The parts every opened view shares: the rows, WHAT TO ADD, what Headroom knows. Under a missing point's row, its good example when the row has one (`good`): one dim line, `e.g. "…"`, cut to the panel's width. |
| `fold.ts` | The short "what to add" a folded panel shows (point names, no hints). |
| `idle.tsx` | The idle line: one line above the prompt box from the start of every chat, so Headroom is visibly there before anything is typed. It says only "Headroom" on every surface, and that title opens the platform. |
| `tour.ts`, `tour-terminal.tsx`, `tour-ide.tsx` | The first-run tour: its 7 steps (one question, then 6 about a made-up demo panel), and the drawing: the question's own box with a button per level, then the demo panel with one floating callout per step. Wired in `../hooks/tour.ts`; the answer is saved by `../hooks/profile.ts`. |
| `view.ts` | Turns a decision from `../hooks/gate.ts` into what both panels show, so they always agree. No drawing. |
| `panel.test.tsx`, `closed.test.tsx`, `bars.test.ts`, `tour.test.tsx`, `idle.test.tsx` | Draw the panels, the strip and the tour in the test runner and press the buttons. `test-draw.ts` turns a drawn tree into lines of text for them. |
| `design/` | The two design mockups. They are the design reference. They say "Pompy"; the name in the product is Headroom. |

Rules these follow:

- The panel shows the 7 rubric points and a score out of 10, in the mockups' layout.
- The box under the rows is "what to add": the 1 or 2 most important missing points and one end-goal question. The mod never rewrites the prompt and never calls an AI.
- No scrolling until More: folded, the strip is one line and the panel two, at a fixed small height; every line is cut, never wrapped. More opens the full view, Less folds it.
- The tour shows once, the first time a surface can draw it after installing (the terminal when a chat starts, the desktop app or VS Code when it attaches): `tour-seen` in Headroom's data folder says it was shown. `/headroom-tour` shows it again. A plain Enter (terminal, empty prompt box) or the **⏎ Next** button moves on; Escape (terminal) or **Skip** ends it, and Escape always still reaches the prompt. A prompt always wins: a held panel or a draft's live score is drawn instead of the tour, and sending a prompt ends it. In a terminal with too few rows for the demo panel the tour is compact (one demo line and the step's words).
- The tour's first step is one question: "Really quickly, how long have you used A.I. and at what level is your proficiency?", with one pick from 4 levels (1 just starting, 2 getting there, 3 comfortable, 4 expert). A level's button picks it on every surface; in the terminal the digits 1 to 4 do too, only while the question shows and the prompt box is empty (any other key, and a digit on a draft, goes to the prompt). A pick is saved as `{"level": n, "set": "YYYY-MM-DD"}` in `profile.json` in Headroom's data folder (`../hooks/profile.ts`; it stays on this computer) and moves on. **⏎ Next**, Enter or **Skip** on the question moves on and saves nothing (Skip ends the tour on every later step); Escape ends the tour. `/headroom-tour` asks again, and a new pick replaces the saved one. The question's box is 10 rows in the terminal; with fewer rows it is 4 (the question on two cut lines, the levels as four small buttons).
- The idle line: with no tour, draft score or held panel to draw, the band shows one line: the word "Headroom", nothing else (it no longer points to `/headroom-tour` or says the desktop app and VS Code score at Enter). It shows before anything is typed and for drafts that are not scored (a slash command, a `!` line, a draft over the length limit). Anything else takes its place; with no row free above the prompt box nothing is drawn.
- Score, on the idle line's right (`score ▸` in the terminal, a Score button in the desktop app and VS Code): scores the prompt box as it stands, for a prompt the coach would not score by itself. It never holds, logs or remembers anything (`scoreBox` in `hooks/register.tsx`, `scoreAnyway` in `hooks/gate.ts`).
- No hold where the band can't be seen: a chat that starts with no surface to draw on (a side chat; the desktop app before it attaches) holds nothing until Headroom's band is drawn there. A weak prompt goes through with its tip as a toast, so it never vanishes with no panel to say why. The idle line draws the band at once wherever the band exists.
- A good example: a row may carry `good`, one of the GOOD example sentences for its point. The opened live strip and held panel show it under a missing point's row; folded, and for a met point or a row without one, nothing is shown.
- Colours are Claude Code theme names (`warning`, `subtle`, `inactive`), so the panel follows the person's theme. Exact colours and spacing wait for the design system.

The dashboard's analytics components are a different thing and live in `src/headroom/web/components/`.
