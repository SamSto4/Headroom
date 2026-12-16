// The live score above the prompt box in the desktop app and VS Code:
// one line while a complex task is typed, with the score, up to 2 missing points and
// More. Folded it is one line of cut text and cannot grow or scroll. Clicked
// it opens to show every point, what to add and what Headroom knows about you, this chat
// and this project, so the whole message can be read before sending. Clicked again it folds.

import { AddIde, KnownIde, RowsIde } from './rows'
import type { LiveView, Ui } from './view'

type Props = {
  view: LiveView
  isOpen: boolean
  onToggle: () => Promise<unknown>
  /** The Headroom title's own click: opens the platform (`headroom`); the strip stays as it is. */
  onOpen?: () => Promise<unknown>
}

export const LiveStripIde = (ui: Ui, { view, isOpen, onToggle, onOpen }: Props) => {
  const { Box, Text, Button } = ui
  const title = <Text weight="bold">Headroom</Text>
  const titled =
    onOpen === undefined ? (
      <Text weight="bold" wrap="truncate-end">
        Headroom
      </Text>
    ) : (
      <Button key="open-headroom" plain onPress={onOpen}>
        {title}
      </Button>
    )
  const heading = (
    <Text weight="bold" size="heading">
      Headroom
    </Text>
  )
  const headed =
    onOpen === undefined ? heading : (
      <Button key="open-headroom" plain onPress={onOpen}>
        {heading}
      </Button>
    )

  return !isOpen ? (
    <Box gap="sm" alignItems="center" justifyContent="space-between" overflow="hidden">
      <Box gap="sm" alignItems="center" flexShrink={1}>
        {titled}
        <Text wrap="truncate-end">{view.line}</Text>
      </Box>
      <Button key="live-toggle" label="More" variant="secondary" onPress={onToggle} />
    </Box>
  ) : (
    <Box flexDirection="column" borderStyle="round" borderColor="promptBorder" padding="md" gap="sm">
      <Box justifyContent="space-between" alignItems="flex-start">
        <Box flexDirection="column">
          {headed}
          {view.scoreNote === '' ? null : <Text color="subtle">{view.scoreNote}</Text>}
        </Box>
        <Box gap="sm" alignItems="center">
          <Text>
            <Text weight="bold" size="title" color="warning">
              {view.score}
            </Text>
            <Text color="subtle">/10</Text>
          </Text>
          <Button key="live-toggle" label="Less" variant="secondary" onPress={onToggle} />
        </Box>
      </Box>
      {RowsIde(ui, view.rows)}
      {view.add === '' ? null : AddIde(ui, view.add, view.question)}
      {KnownIde(ui, view.known)}
    </Box>
  )
}
