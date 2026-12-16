// The held-prompt panel in the terminal. Design: design/held-panel-terminal.webp.
//
// Folded (no scrolling until More) it is exactly two rows that cannot grow
// or scroll: the name, "prompt held", the score and "more"; then up to 2 missing points.
// "more" opens the mockup's bordered box: the whole prompt, one row per rubric point (bar
// + the words found or what to add; under a missing point, a good example when the row has
// one), WHAT TO ADD, what Headroom knows, then the key hints.

import { shortAdd } from './fold'
import { AddTerminal, KnownTerminal, RowsTerminal } from './rows'
import type { HeldView, Ui } from './view'

/** Rows the folded panel takes, whatever the prompt. */
export const FOLDED_ROWS = 2

// Rows the full panel needs. With less room the separator line is left out.
const FULL_ROWS = 15

type Props = {
  view: HeldView
  columns: number
  maxRows: number
  /** Clicked open: the whole prompt, every row, and what Headroom knows. */
  isOpen?: boolean
  onToggle?: () => Promise<unknown>
  /** The Headroom title's own click: opens the platform (`headroom`); the panel stays as it is. */
  onOpen?: () => Promise<unknown>
}

export const HeldPanelTerminal = (ui: Ui, { view, columns, maxRows, isOpen = false, onToggle, onOpen }: Props) => {
  const { Box, Text, Button } = ui
  const title = <Text bold color="warning">Headroom</Text>
  const titled =
    onOpen === undefined ? title : (
      <Button key="open-headroom" plain onPress={onOpen}>
        {title}
      </Button>
    )
  const held = view.kind === 'task' ? 'prompt held' : 'reply held'
  const score =
    view.score === '' ? null : (
      <Text>
        <Text bold color="warning">
          {view.score}
        </Text>
        /10
      </Text>
    )

  if (!isOpen) {
    return (
      <Box flexDirection="column" width={columns} height={FOLDED_ROWS} overflow="hidden">
        <Box justifyContent="space-between">
          <Box flexShrink={1}>
            {titled}
            <Text wrap="truncate-end">
              {' '}
              {held}
              {score === null ? null : ' · '}
              {score}
            </Text>
          </Box>
          {onToggle === undefined ? null : <Button key="held-toggle" plain label="more ▸" onPress={onToggle} />}
        </Box>
        <Text wrap="truncate-end">
          <Text bold color="warning">
            Add:
          </Text>{' '}
          {shortAdd(view.add)}. <Text dimColor>{view.question}</Text>
        </Text>
      </Box>
    )
  }

  return (
    <Box flexDirection="column" borderStyle="round" borderColor="warning" paddingX={1} width={columns}>
      <Box justifyContent="space-between">
        <Box>
          {titled}
          <Text> {held}</Text>
        </Box>
        <Box>
          {score}
          {score === null ? null : <Text> </Text>}
          {onToggle === undefined ? null : <Button key="held-toggle" plain label="less ▾" onPress={onToggle} />}
        </Box>
      </Box>
      {view.scoreNote === '' ? null : <Text dimColor>{view.scoreNote}</Text>}
      <Text dimColor wrap="wrap">
        “{view.fullPrompt}”
      </Text>
      {view.rows.length === 0 ? null : RowsTerminal(ui, view.rows, columns)}
      {AddTerminal(ui, view.add, view.question)}
      {view.known.length === 0 ? null : KnownTerminal(ui, view.known)}
      {maxRows < FULL_ROWS ? null : (
        <Text dimColor wrap="truncate-end">
          {'─'.repeat(Math.max(columns - 4, 8))}
        </Text>
      )}
      <Text>
        <Text dimColor>Enter</Text> send anyway{'    '}
        <Text dimColor>or</Text> edit the prompt and the score updates
      </Text>
    </Box>
  )
}
