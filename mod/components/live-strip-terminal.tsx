// The live score above the prompt box in the terminal: one line while a
// complex task is typed, with the score, up to 2 missing points and "more". Folded it is
// exactly one row and cannot grow or scroll. Clicked (or ctrl+x tab, then
// Enter) it opens to show every point, what to add and what Headroom knows about you,
// this chat and this project, so the whole message can be read before sending. Clicked
// again it folds.

import { AddTerminal, KnownTerminal, RowsTerminal } from './rows'
import type { LiveView, Ui } from './view'

/** Rows the folded strip takes, whatever the draft. */
export const FOLDED_ROWS = 1

type Props = {
  view: LiveView
  isOpen: boolean
  columns: number
  onToggle: () => Promise<unknown>
  /** The Headroom title's own click: opens the platform (`headroom`); the strip stays as it is. */
  onOpen?: () => Promise<unknown>
}

export const LiveStripTerminal = (ui: Ui, { view, isOpen, columns, onToggle, onOpen }: Props) => {
  const { Box, Text, Button } = ui
  const title = <Text bold color="warning">Headroom</Text>
  const titled =
    onOpen === undefined ? title : (
      <Button key="open-headroom" plain onPress={onOpen}>
        {title}
      </Button>
    )

  return !isOpen ? (
    <Box width={columns} height={FOLDED_ROWS} overflow="hidden" justifyContent="space-between">
      <Box flexShrink={1}>
        {titled}
        <Text wrap="truncate-end"> {view.line}</Text>
      </Box>
      <Button key="live-toggle" plain label="more ▸" onPress={onToggle} />
    </Box>
  ) : (
    <Box flexDirection="column" borderStyle="round" borderColor="warning" paddingX={1} width={columns}>
      <Box justifyContent="space-between">
        <Box>
          {titled}
          <Text>
            {' '}
            <Text bold color="warning">
              {view.score}
            </Text>
            /10{view.scoreNote === '' ? null : <Text dimColor> ({view.scoreNote})</Text>}
          </Text>
        </Box>
        <Button key="live-toggle" plain label="less ▾" onPress={onToggle} />
      </Box>
      {RowsTerminal(ui, view.rows, columns)}
      {view.add === '' ? null : AddTerminal(ui, view.add, view.question)}
      {KnownTerminal(ui, view.known)}
    </Box>
  )
}
