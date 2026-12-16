// The bar beside each rubric point, for every panel (terminal and desktop). Pure: no drawing.
//
// A row that carries `bars` shows how detailed the point is, out of 5 cells: `bars` filled,
// then `knownBars` (what Headroom already knows, from earlier in the chat) in a lighter shade,
// then empty. A row without `bars` is drawn as before: met is full, recalled is half, else empty.

/** What a bar is drawn from. Structural, so any row type with these fields fits. */
export type BarRow = { isMet: boolean; isRecalled?: boolean; bars?: number; knownBars?: number }

/** The three runs of one bar, left to right; a panel colours each. Any may be ''. */
export type Bar = { filled: string; known: string; empty: string }

type Cells = { filled: number; known: number; empty: number }

export const BAR_CELLS = 5

// The terminal draws blocks: solid, medium shade, light shade.
const TERMINAL: Bar = { filled: '█', known: '▒', empty: '░' }
// The desktop app and VS Code draw strokes; there the lighter shade is a colour, not a glyph.
const IDE: Bar = { filled: '▬', known: '▬', empty: '▭' }

const whole = (n: number | undefined): number => (n === undefined || !Number.isFinite(n) ? 0 : Math.max(0, Math.floor(n)))

/** How many cells are filled, known and empty: always 5 in all, `bars` first. Undefined without `bars`. */
export const barCells = (row: BarRow): Cells | undefined => {
  if (row.bars === undefined) {
    return undefined
  }

  const filled = Math.min(whole(row.bars), BAR_CELLS)
  const known = Math.min(whole(row.knownBars), BAR_CELLS - filled)

  return { filled, known, empty: BAR_CELLS - filled - known }
}

const draw = (glyphs: Bar, cells: Cells): Bar => ({
  filled: glyphs.filled.repeat(cells.filled),
  known: glyphs.known.repeat(cells.known),
  empty: glyphs.empty.repeat(cells.empty),
})

const FULL: Cells = { filled: BAR_CELLS, known: 0, empty: 0 }
const EMPTY: Cells = { filled: 0, known: 0, empty: BAR_CELLS }

/** The terminal's bar: █ filled, ▒ known, ░ empty. Without `bars`: █████, ▒▒▒▒▒ or ░░░░░. */
export const terminalBar = (row: BarRow): Bar =>
  draw(TERMINAL, barCells(row) ?? (row.isMet ? FULL : row.isRecalled === true ? { filled: 0, known: BAR_CELLS, empty: 0 } : EMPTY))

/** The desktop bar: ▬ filled, ▬ known (drawn lighter), ▭ empty. Without `bars`: ▬▬▬▬▬, ▬▬▭▭▭ or ▭▭▭▭▭. */
export const ideBar = (row: BarRow): Bar =>
  draw(IDE, barCells(row) ?? (row.isMet ? FULL : row.isRecalled === true ? { filled: 2, known: 0, empty: 3 } : EMPTY))

/** A bar as one string, for a test or a plain line. */
export const barText = (bar: Bar): string => bar.filled + bar.known + bar.empty
