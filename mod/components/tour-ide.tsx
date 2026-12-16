// The first-run tour in the desktop app and VS Code: a made-up opened card above
// the prompt box, and one small callout floating over it that points at a part: the score,
// the bars, the words found, WHAT TO ADD, More/Less, then when a prompt is held.
//
// The callout is a `position: "absolute"` box, so it takes no room and moving from step to
// step never moves the card. A desktop's rows are not one cell high, so nothing is counted
// in rows here. A callout about the rows or the WHAT TO ADD box hangs on an anchor: an empty
// box as wide as the card and no rows high, set just above the part. The callout sits on the
// anchor's top edge and points down, over parts drawn before it (which it paints over), and
// has the card's whole width to lay its words out in. The ones about the top line and the
// last step are drawn last, under the card's top line.
//
// The first step is the question, and it has no demo card: a smaller card of
// its own with the question, one button per level and the usual buttons.

import type { Level } from '../hooks/profile'
import { AddIde, LABEL_WIDTH, RowsIde } from './rows'
import { LEVELS, stepLabel, TOUR_DEMO, TOUR_STEPS } from './tour'
import type { TourTarget } from './tour'
import type { Ui } from './view'

type Props = {
  step: number
  onNext: () => Promise<unknown>
  /** Ends the tour; on the question it moves on, like Next. */
  onSkip: () => Promise<unknown>
  /** A level's button on the question: saves it and moves on. */
  onPick: (level: Level) => Promise<unknown>
}

// The bars and words callouts sit above the last point that is met in the demo (Context),
// over the two met points before it.
const ROWS_ABOVE_ANCHOR = 2
// Where a row's bar and its words start, in cells from the card's inner edge: after the
// label and the gap, then after the bar and the gap.
const BAR_LEFT = LABEL_WIDTH + 2
const TEXT_LEFT = BAR_LEFT + 7

type Place = { top?: number; bottom?: number; left?: number; right?: number; pointer: '▲' | '▼' | ''; isAtEnd?: true }

const PLACES: Record<TourTarget, Place> = {
  score: { top: 4, right: 9, pointer: '▲', isAtEnd: true },
  bars: { bottom: 0, left: BAR_LEFT, pointer: '▼' },
  evidence: { bottom: 0, left: TEXT_LEFT, pointer: '▼' },
  add: { bottom: 0, left: 1, pointer: '▼' },
  toggle: { top: 4, right: 1, pointer: '▲', isAtEnd: true },
  rules: { top: 6, left: 4, pointer: '' },
}

export const TourIde = (ui: Ui, { step, onNext, onSkip, onPick }: Props) => {
  const { Box, Text, Button } = ui
  const current = TOUR_STEPS[step] ?? TOUR_STEPS[0]

  if (current === undefined) {
    return <Box />
  }

  const isLast = step >= TOUR_STEPS.length - 1

  if (current.target === 'question') {
    return (
      <Box flexDirection="column" borderStyle="round" borderColor="promptBorder" padding="md" gap="sm">
        <Box flexDirection="column">
          <Box gap="sm" alignItems="center">
            <Text weight="bold" size="heading">
              Headroom
            </Text>
            <Text inverse size="footnote">
              {' Tour '}
            </Text>
          </Box>
          <Text color="subtle">One quick question first. It stays on this computer.</Text>
        </Box>
        <Text weight="semibold" wrap="wrap">
          {current.lines.join(' ')}
        </Text>
        <Box flexDirection="column" gap="xs" alignItems="flex-start">
          {LEVELS.map(l => (
            <Button key={`tour-level-${l.level}`} label={`${l.name}: ${l.detail}`} variant="secondary" onPress={() => onPick(l.level)} />
          ))}
        </Box>
        <Box gap="sm" alignItems="center">
          <Button key="tour-next" autoFocus label="⏎ Next" variant="primary" onPress={onNext} />
          <Button key="tour-skip" label="Skip" variant="secondary" onPress={onSkip} />
          <Text color="inactive" wrap="truncate-end">
            {stepLabel(step)} · /headroom-tour shows this again
          </Text>
        </Box>
      </Box>
    )
  }

  const place = PLACES[current.target]
  const pointer = place.pointer === '' ? null : <Text color="warning">{place.pointer} </Text>
  const callout = (
    <Box
      position="absolute"
      top={place.top}
      bottom={place.bottom}
      left={place.left}
      right={place.right}
      flexDirection="column"
      borderStyle="round"
      borderColor="warning"
      backgroundColor="inverseText"
      paddingX="md"
      paddingY="sm"
    >
      {place.isAtEnd === true ? (
        <Box justifyContent="flex-end">
          <Text color="warning">{place.pointer}</Text>
        </Box>
      ) : null}
      {current.lines.map(line => (
        <Text>{line}</Text>
      ))}
      <Text size="caption" color="subtle">
        {place.pointer === '▼' ? pointer : null}
        {stepLabel(step)}
      </Text>
    </Box>
  )
  const on = (...targets: TourTarget[]) => (targets.includes(current.target) ? callout : null)
  // As wide as the card's inside and no rows high.
  const anchor = (...targets: TourTarget[]) => (
    <Box height={0} width="100%">
      {on(...targets)}
    </Box>
  )

  return (
    <Box flexDirection="column" borderStyle="round" borderColor="promptBorder" padding="md" gap="sm">
      <Box justifyContent="space-between" alignItems="flex-start">
        <Box flexDirection="column">
          <Box gap="sm" alignItems="center">
            <Text weight="bold" size="heading">
              Headroom
            </Text>
            <Text inverse size="footnote">
              {' Tour '}
            </Text>
          </Box>
          <Text color="subtle">How the score works, on a made-up prompt.</Text>
        </Box>
        <Box gap="sm" alignItems="center">
          <Text>
            <Text weight="bold" size="title" color="warning">
              {TOUR_DEMO.score}
            </Text>
            <Text color="subtle">/10</Text>
          </Text>
          <Button key="tour-less" label="Less" variant="secondary" onPress={async () => undefined} />
        </Box>
      </Box>
      <Box flexDirection="column">
        {RowsIde(ui, TOUR_DEMO.rows.slice(0, ROWS_ABOVE_ANCHOR))}
        {anchor('bars', 'evidence')}
        {RowsIde(ui, TOUR_DEMO.rows.slice(ROWS_ABOVE_ANCHOR))}
      </Box>
      <Box flexDirection="column">
        {anchor('add')}
        {AddIde(ui, TOUR_DEMO.add, TOUR_DEMO.question)}
      </Box>
      <Box gap="sm" alignItems="center">
        <Button key="tour-next" autoFocus label={isLast ? '⏎ Done' : '⏎ Next'} variant="primary" onPress={onNext} />
        <Button key="tour-skip" label="Skip" variant="secondary" onPress={onSkip} />
        <Text color="inactive">/headroom-tour shows this again</Text>
      </Box>
      {on('score', 'toggle', 'rules')}
    </Box>
  )
}
