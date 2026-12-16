// The first-run tour in the terminal: a made-up opened panel above the prompt
// box, and one small callout floating over it that points at a part: the score, the bars,
// the words found, WHAT TO ADD, More/Less, then when a prompt is held.
//
// The callout is a `position: "absolute"` box drawn last, so it paints over the panel and
// takes no room in it: moving from step to step never moves the panel. In the terminal every
// row of the demo is one cell high, so each callout is placed by rows and columns. They are
// counted from inside the panel's border, as CSS and Ink's layout count an absolute box's
// insets (the types say "the parent's edge", no more): row 0 is the title line.
//
// With too few rows for the whole panel (a short terminal) the tour is compact: one line of
// the demo, folded, and the step's words under it, nothing floating.
//
// The first step is the question, and it has no demo panel: a box of its own
// with the question, one button per level and the usual buttons. Its words are broken into
// lines here, never by the terminal, so its height is known: with too few rows for it, it is
// compact too (the question cut to two lines, the levels as four small buttons on one row).

import type { Level } from '../hooks/profile'
import { AddTerminal, LABEL_WIDTH, RowsTerminal } from './rows'
import { LEVELS, stepLabel, TOUR_DEMO, TOUR_STEPS, wrapWords } from './tour'
import type { TourTarget } from './tour'
import type { Ui } from './view'

type Props = {
  step: number
  columns: number
  /** Rows the band may take. */
  maxRows: number
  onNext: () => Promise<unknown>
  /** Ends the tour; on the question it moves on, like Next. */
  onSkip: () => Promise<unknown>
  /** A level's button on the question: saves it and moves on. */
  onPick: (level: Level) => Promise<unknown>
}

/** Rows the whole demo panel needs: border, title, 7 points, WHAT TO ADD (up to 3), buttons. */
export const FULL_ROWS = 14
/** Rows the compact tour takes at most: the demo line, two lines of words, the buttons. */
export const COMPACT_ROWS = 4

/** The question's lines in a box `columns` wide: broken between words to fit inside it. */
export const questionLines = (lines: readonly string[], columns: number): string[] =>
  lines.flatMap(line => wrapWords(line, Math.max(columns - FRAME, CALLOUT_MIN)))

/** Rows the question's box takes at this width: border, title, the question, 4 levels, buttons. */
export const questionRows = (lines: readonly string[], columns: number): number => 2 + 1 + questionLines(lines, columns).length + LEVELS.length + 1

// The widest a callout gets: its longest line, the pointer, the padding and the border.
const CALLOUT_WIDTH = 62
const CALLOUT_MIN = 16
// The panel's border and padding, left and right: what the callout cannot use.
const FRAME = 4

// Where the panel's parts are, in cells from inside its border: row 0 is the title line,
// rows 1 to 7 the seven points, row 8 "WHAT TO ADD"; column 0 is the padding.
const FIRST_ROW = 1
const MET_ROWS = 3
const BAR_LEFT = 1 + LABEL_WIDTH
const TEXT_LEFT = BAR_LEFT + 5 + 3
// A callout's own border and padding: its words start this far in.
const INSET = 2

type Place = { top: number; left?: number; right?: number; pointer: '▲' | '▼' | ''; isAtEnd?: true }

// Below the part it points up at, or above the part it points down at.
const PLACES: Record<TourTarget, Place> = {
  score: { top: FIRST_ROW, right: 7, pointer: '▲', isAtEnd: true },
  bars: { top: FIRST_ROW + MET_ROWS, left: BAR_LEFT - INSET, pointer: '▲' },
  evidence: { top: FIRST_ROW + MET_ROWS, left: TEXT_LEFT - INSET, pointer: '▲' },
  add: { top: FIRST_ROW + MET_ROWS, left: 0, pointer: '▼' },
  toggle: { top: FIRST_ROW, right: 0, pointer: '▲', isAtEnd: true },
  rules: { top: FIRST_ROW + 2, left: 7, pointer: '' },
}

/** Where a step's callout goes in a panel `columns` wide: never past the panel's edges. */
export const calloutBox = (target: TourTarget, columns: number): { top: number; left?: number; right?: number; width: number } => {
  const place = PLACES[target]
  const width = Math.max(Math.min(CALLOUT_WIDTH, columns - FRAME - (place.right ?? 0)), CALLOUT_MIN)
  // On a narrow terminal a callout placed from the left moves left to stay inside.
  const left = place.left === undefined ? undefined : Math.max(Math.min(place.left, columns - 2 - width), 0)

  return { top: place.top, ...(left === undefined ? {} : { left }), ...(place.right === undefined ? {} : { right: place.right }), width }
}

export const TourTerminal = (ui: Ui, { step, columns, maxRows, onNext, onSkip, onPick }: Props) => {
  const { Box, Text, Button } = ui
  const current = TOUR_STEPS[step] ?? TOUR_STEPS[0]

  if (current === undefined) {
    return <Box />
  }

  const isLast = step >= TOUR_STEPS.length - 1
  const buttons = [
    <Button key="tour-next" autoFocus label={isLast ? '⏎ Done' : '⏎ Next'} onPress={onNext} />,
    <Button key="tour-skip" label="Skip" onPress={onSkip} />,
  ]

  if (current.target === 'question') {
    const name = (
      <Text bold color="warning">
        Headroom
      </Text>
    )

    if (maxRows < questionRows(current.lines, columns)) {
      return (
        <Box flexDirection="column" width={columns} height={COMPACT_ROWS} overflow="hidden">
          <Box>
            {name}
            <Text wrap="truncate-end">
              <Text dimColor> · </Text>
              {current.lines[0]}
            </Text>
          </Box>
          <Text wrap="truncate-end">{current.lines[1] ?? ''}</Text>
          <Box gap={1}>
            {LEVELS.map(l => (
              <Button key={`tour-level-${l.level}`} label={String(l.level)} onPress={() => onPick(l.level)} />
            ))}
            <Text dimColor wrap="truncate-end">
              {LEVELS.map(l => `${l.level} ${l.name.toLowerCase()}`).join(' · ')}
            </Text>
          </Box>
          <Box gap={2}>
            {buttons}
            <Text dimColor wrap="truncate-end">
              {stepLabel(step)} · 1-4 pick · Esc ends the tour
            </Text>
          </Box>
        </Box>
      )
    }

    return (
      <Box flexDirection="column" borderStyle="round" borderColor="warning" paddingX={1} width={columns}>
        <Box justifyContent="space-between">
          <Box flexShrink={1}>
            {name}
            <Text dimColor wrap="truncate-end">
              {' '}
              tour · one quick question
            </Text>
          </Box>
          <Text dimColor>{stepLabel(step)}</Text>
        </Box>
        {questionLines(current.lines, columns).map(line => (
          <Text wrap="truncate-end">{line}</Text>
        ))}
        {LEVELS.map(l => (
          <Box>
            <Button key={`tour-level-${l.level}`} plain onPress={() => onPick(l.level)}>
              <Text wrap="truncate-end">
                <Text bold color="warning">
                  {l.level}
                </Text>
                {'  '}
                {l.name}
                <Text dimColor>: {l.detail}</Text>
              </Text>
            </Button>
          </Box>
        ))}
        <Box gap={2}>
          {buttons}
          <Text dimColor wrap="truncate-end">
            1-4 pick · Enter next · Esc ends the tour
          </Text>
        </Box>
      </Box>
    )
  }

  if (maxRows < FULL_ROWS) {
    return (
      <Box flexDirection="column" width={columns} height={COMPACT_ROWS - (current.lines.length === 1 ? 1 : 0)} overflow="hidden">
        <Box>
          <Text bold color="warning">
            Headroom
          </Text>
          <Text wrap="truncate-end">
            <Text dimColor> tour · a made-up prompt: </Text>
            <Text bold color="warning">
              {TOUR_DEMO.score}
            </Text>
            /10 · add: finished product, example
          </Text>
        </Box>
        {current.lines.map(line => (
          <Text wrap="truncate-end">{line}</Text>
        ))}
        <Box gap={2}>
          {buttons}
          <Text dimColor wrap="truncate-end">
            {stepLabel(step)} · Esc skip · /headroom-tour shows this again
          </Text>
        </Box>
      </Box>
    )
  }

  const place = PLACES[current.target]
  const box = calloutBox(current.target, columns)
  const lead = (glyph: string, isShown: boolean) =>
    place.pointer === '' || place.isAtEnd === true ? null : <Text color="warning">{isShown ? `${glyph} ` : '  '}</Text>

  return (
    <Box flexDirection="column" borderStyle="round" borderColor="warning" paddingX={1} width={columns}>
      <Box justifyContent="space-between">
        <Box>
          <Text bold color="warning">
            Headroom
          </Text>
          <Text dimColor> tour · a made-up prompt</Text>
        </Box>
        <Box>
          <Text>
            <Text bold color="warning">
              {TOUR_DEMO.score}
            </Text>
            /10{' '}
          </Text>
          <Button key="tour-less" plain label="less ▾" onPress={async () => undefined} />
        </Box>
      </Box>
      {RowsTerminal(ui, TOUR_DEMO.rows)}
      {AddTerminal(ui, TOUR_DEMO.add, TOUR_DEMO.question)}
      <Box gap={2}>
        {buttons}
        <Text dimColor wrap="truncate-end">
          Enter next · Esc skip · /headroom-tour shows this again
        </Text>
      </Box>
      <Box
        position="absolute"
        top={box.top}
        left={box.left}
        right={box.right}
        width={box.width}
        flexDirection="column"
        borderStyle="round"
        borderColor="warning"
        backgroundColor="inverseText"
        paddingX={1}
      >
        {place.isAtEnd === true ? (
          <Box justifyContent="flex-end">
            <Text color="warning">{place.pointer}</Text>
          </Box>
        ) : null}
        {current.lines.map((line, i) => (
          <Text wrap="wrap">
            {lead('▲', place.pointer === '▲' && i === 0)}
            {line}
          </Text>
        ))}
        <Text dimColor>
          {lead('▼', place.pointer === '▼')}
          {stepLabel(step)}
        </Text>
      </Box>
    </Box>
  )
}
