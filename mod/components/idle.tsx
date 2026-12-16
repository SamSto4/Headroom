// The idle line: one line above the prompt box from the start of every chat,
// so the mod is visibly there before anything is typed. It gives way to the first-run tour,
// a draft's live score and a held prompt's panel. One row, no border, no scrolling; its
// "Headroom" title opens the platform, like the strip's.
// It says only "Headroom" on every surface. The cost, accepted: it no longer
// points to /headroom-tour, or says that the desktop app and VS Code score a task at Enter
// (they share no drafts with mods). The tour still runs once on first use.
// On its right is Score: it scores what is in the prompt box now, whatever it is, for a
// prompt the coach would not score by itself (a question, a reply, a small task).

import type { Ui } from './view'

type Props = {
  /** The Headroom title's own click: opens the platform (`headroom`). */
  onOpen?: () => Promise<unknown>
  /** Score's click: scores the prompt box as it stands. */
  onScore?: () => Promise<unknown>
}

export const IdleTerminal = (ui: Ui, { columns, onOpen, onScore }: Props & { columns: number }) => {
  const { Box, Text, Button } = ui
  const title = <Text bold color="warning">Headroom</Text>

  return (
    <Box width={columns} height={1} overflow="hidden" justifyContent="space-between">
      {onOpen === undefined ? title : (
        <Button key="open-headroom" plain onPress={onOpen}>
          {title}
        </Button>
      )}
      {onScore === undefined ? null : <Button key="score-prompt" plain label="score ▸" onPress={onScore} />}
    </Box>
  )
}

export const IdleIde = (ui: Ui, { onOpen, onScore }: Props) => {
  const { Box, Text, Button } = ui
  const title = <Text weight="bold">Headroom</Text>

  return (
    <Box gap="sm" alignItems="center" justifyContent="space-between" overflow="hidden">
      {onOpen === undefined ? title : (
        <Button key="open-headroom" plain onPress={onOpen}>
          {title}
        </Button>
      )}
      {onScore === undefined ? null : <Button key="score-prompt" label="Score" variant="secondary" onPress={onScore} />}
    </Box>
  )
}
