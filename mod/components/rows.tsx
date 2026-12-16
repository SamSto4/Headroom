// The parts every opened panel shares: one row per rubric point (label, bar, the words
// found or what to add) and the "what Headroom knows" lines. The terminal and the desktop
// each have their own drawing; the bar itself comes from bars.ts.
//
// A missing point's row may carry a good example sentence (`good`): it is drawn
// under the row as one dim line, `e.g. "…"`, cut to the panel's width and never wrapped.
// With no `good` nothing is drawn, and the rows are exactly as before.

import { ideBar, terminalBar } from './bars'
import type { BarRow } from './bars'
import type { Known, Ui } from './view'

export const LABEL_WIDTH = 18

/** A rubric row as a panel draws it. Structural: the held, live and tour rows all fit. */
export type ShownRow = BarRow & { label: string; text: string; good?: string }

// How far in the example line starts, and the panel's border and padding on both sides.
const GOOD_INDENT = 2
const FRAME = 4
const GOOD_MIN = 8

const flat = (text: string): string => text.trim().replace(/\s+/g, ' ')

/**
 * The example line under a row: `e.g. "…"` for a point that is missing (not met, and not
 * given earlier in the chat or known from memory: no lighter bars) and has a good example; undefined otherwise. With `width` (cells
 * for the whole line) the sentence is cut, with "…", so the line fits.
 */
export const exampleLine = (row: ShownRow, width?: number): string | undefined => {
  if (row.isMet || row.isRecalled === true || (row.knownBars ?? 0) > 0 || typeof row.good !== 'string' || flat(row.good) === '') {
    return undefined
  }

  const good = flat(row.good)
  const room = width === undefined ? good.length : Math.max(width - 'e.g. ""'.length, GOOD_MIN)

  return `e.g. "${good.length > room ? `${good.slice(0, room - 1).trimEnd()}…` : good}"`
}

/** `columns`: the panel's width, when the caller knows it: the example lines are cut to it. */
export const RowsTerminal = ({ Box, Text }: Ui, rows: readonly ShownRow[], columns?: number) => (
  <Box flexDirection="column">
    {rows.flatMap(row => {
      const bar = terminalBar(row)
      const example = exampleLine(row, columns === undefined ? undefined : columns - FRAME - GOOD_INDENT)
      const main = (
        <Box>
          <Box width={LABEL_WIDTH}>
            <Text dimColor={!row.isMet && row.isRecalled !== true}>{row.label}</Text>
          </Box>
          <Box>
            <Text>
              {bar.filled === '' ? null : <Text color="warning">{bar.filled}</Text>}
              {bar.known === '' ? null : (
                <Text color="warning" dimColor>
                  {bar.known}
                </Text>
              )}
              {bar.empty === '' ? null : <Text dimColor>{bar.empty}</Text>}
            </Text>
          </Box>
          <Box>
            <Text dimColor={row.isMet} wrap="wrap">
              {'   '}
              {row.text}
            </Text>
          </Box>
        </Box>
      )

      return example === undefined
        ? [main]
        : [
            main,
            <Text dimColor wrap="truncate-end">
              {' '.repeat(GOOD_INDENT)}
              {example}
            </Text>,
          ]
    })}
  </Box>
)

export const RowsIde = ({ Box, Text }: Ui, rows: readonly ShownRow[]) => (
  <Box flexDirection="column">
    {rows.flatMap(row => {
      const bar = ideBar(row)
      const example = exampleLine(row)
      const main = (
        <Box gap="md">
          <Box width={LABEL_WIDTH}>
            <Text weight={row.isMet ? 'regular' : 'semibold'}>{row.label}</Text>
          </Box>
          <Box>
            <Text mono>
              {bar.filled === '' ? null : <Text color="warning">{bar.filled}</Text>}
              {bar.known === '' ? null : <Text color="subtle">{bar.known}</Text>}
              {bar.empty === '' ? null : <Text color="inactive">{bar.empty}</Text>}
            </Text>
          </Box>
          <Box>
            <Text color={row.isMet ? 'inactive' : 'text'} wrap="wrap">
              {row.text}
            </Text>
          </Box>
        </Box>
      )

      // The desktop has no cell widths: the surface cuts the line where the card ends.
      return example === undefined
        ? [main]
        : [
            main,
            <Text size="caption" color="inactive" wrap="truncate-end">
              {example}
            </Text>,
          ]
    })}
  </Box>
)

export const KnownTerminal = ({ Box, Text }: Ui, known: readonly Known[]) => (
  <Box flexDirection="column">
    <Text dimColor>WHAT HEADROOM KNOWS</Text>
    {known.map(k => (
      <Box>
        <Box width={LABEL_WIDTH}>
          <Text dimColor>{k.label}</Text>
        </Box>
        <Text wrap="wrap">{k.text}</Text>
      </Box>
    ))}
  </Box>
)

export const KnownIde = ({ Box, Text }: Ui, known: readonly Known[]) => (
  <Box flexDirection="column">
    <Text size="caption" weight="semibold" color="subtle">
      WHAT HEADROOM KNOWS
    </Text>
    {known.map(k => (
      <Box gap="md">
        <Box width={LABEL_WIDTH}>
          <Text color="subtle">{k.label}</Text>
        </Box>
        <Text wrap="wrap">{k.text}</Text>
      </Box>
    ))}
  </Box>
)

/** The terminal's "what to add": a caption, the line, and the question dim. */
export const AddTerminal = ({ Box, Text }: Ui, add: string, question: string) => (
  <Box flexDirection="column">
    <Text bold color="warning">
      WHAT TO ADD
    </Text>
    <Text wrap="wrap">
      {add}. <Text dimColor>{question}</Text>
    </Text>
  </Box>
)

/** The desktop's dashed "what to add" box. */
export const AddIde = ({ Box, Text }: Ui, add: string, question: string) => (
  <Box flexDirection="column" borderStyle="dashed" borderColor="subtle" paddingX="md" paddingY="sm">
    <Text size="caption" weight="semibold" color="subtle">
      WHAT TO ADD
    </Text>
    <Text mono wrap="wrap">
      {add}.
    </Text>
    <Text color="subtle">{question}</Text>
  </Box>
)
