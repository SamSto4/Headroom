// The held-prompt panel in the desktop app and VS Code. Design: design/held-panel-ide.webp.
//
// Folded (no scrolling until More) it is two lines of cut text that cannot
// grow or scroll: the name, "Prompt held", the score, up to 2 missing points and the
// end-goal question (cut where the line ends); then the
// buttons (Edit, Send anyway, More). More opens the mockup's card: the whole prompt, one
// row per rubric point, the dashed WHAT TO ADD box and what Headroom knows.

import { shortAdd } from './fold'
import { AddIde, KnownIde, RowsIde } from './rows'
import type { HeldView, Ui } from './view'

type Props = {
  view: HeldView
  onEdit: () => Promise<unknown>
  onSend: () => Promise<unknown>
  /** Clicked open: the whole prompt, every row, and what Headroom knows. */
  isOpen?: boolean
  onToggle?: () => Promise<unknown>
  /** The Headroom title's own click: opens the platform (`headroom`); the panel stays as it is. */
  onOpen?: () => Promise<unknown>
}

export const HeldPanelIde = (ui: Ui, { view, onEdit, onSend, isOpen = false, onToggle, onOpen }: Props) => {
  const { Box, Text, Button } = ui
  const titleText = (size: 'heading' | undefined) => (
    <Text weight="bold" size={size} wrap="truncate-end">
      Headroom
    </Text>
  )
  const titled = (size: 'heading' | undefined) =>
    onOpen === undefined ? titleText(size) : (
      <Button key="open-headroom" plain onPress={onOpen}>
        {titleText(size)}
      </Button>
    )
  const pill = (
    <Text inverse size="footnote" wrap="truncate-end">
      {view.kind === 'task' ? ' Prompt held ' : ' Reply held '}
    </Text>
  )
  const buttons = (
    <Box gap="sm" alignItems="center">
      <Button key="edit" label="Edit" variant="primary" role="dismiss" onPress={onEdit} />
      <Button key="send" label="Send anyway" variant="secondary" onPress={onSend} />
      {onToggle === undefined ? null : (
        <Button key="held-toggle" label={isOpen ? 'Less' : 'More'} variant="secondary" onPress={onToggle} />
      )}
      <Text color="inactive" wrap="truncate-end">
        or press Enter again
      </Text>
    </Box>
  )

  if (!isOpen) {
    return (
      <Box flexDirection="column" gap="xs" overflow="hidden">
        <Box gap="sm" alignItems="center">
          {titled(undefined)}
          {pill}
          {view.score === '' ? null : (
            <Text wrap="truncate-end">
              <Text weight="bold" color="warning">
                {view.score}
              </Text>
              <Text color="subtle">/10</Text>
            </Text>
          )}
          <Text color="subtle" wrap="truncate-end">
            Add: {shortAdd(view.add)}. {view.question}
          </Text>
        </Box>
        {buttons}
      </Box>
    )
  }

  return (
    <Box flexDirection="column" borderStyle="round" borderColor="promptBorder" padding="md" gap="sm">
      <Box justifyContent="space-between" alignItems="flex-start">
        <Box flexDirection="column">
          <Box gap="sm" alignItems="center">
            {titled('heading')}
            {pill}
          </Box>
          <Text color="subtle">
            {view.kind === 'task' ? 'Your prompt could be sharper before it’s sent.' : 'Say what should change before it’s sent.'}
          </Text>
        </Box>
        {view.score === '' ? null : (
          <Box flexDirection="column" alignItems="flex-end">
            <Text>
              <Text weight="bold" size="title" color="warning">
                {view.score}
              </Text>
              <Text color="subtle">/10</Text>
            </Text>
            <Text size="caption" color="inactive">
              PROMPT SCORE
            </Text>
          </Box>
        )}
      </Box>
      {view.scoreNote === '' ? null : <Text color="subtle">{view.scoreNote}</Text>}
      <Box borderStyle="round" borderColor="inactive" paddingX="md" paddingY="sm">
        <Text mono wrap="wrap">
          “{view.fullPrompt}”
        </Text>
      </Box>
      {view.rows.length === 0 ? null : RowsIde(ui, view.rows)}
      {AddIde(ui, view.add, view.question)}
      {view.known.length === 0 ? null : KnownIde(ui, view.known)}
      {buttons}
    </Box>
  )
}
