// For tests: a drawn tree (what `ui.drawn()` returns) as lines of text, close to what the
// terminal shows, so a test can count a panel's height and print it. Not a surface's paint:
// widths are not laid out, a row's children are set side by side, and a floating box
// (position "absolute") is listed after its parent's lines with where it is placed.

export type Drawn = string | number | boolean | null | undefined | { type: string; props?: Record<string, unknown>; children?: unknown[] }

const isNode = (n: unknown): n is { type: string; props?: Record<string, unknown>; children?: unknown[] } =>
  typeof n === 'object' && n !== null && typeof (n as { type?: unknown }).type === 'string'

/** Every string shown under a node, in order. */
export const textOf = (n: unknown): string => {
  if (typeof n === 'string' || typeof n === 'number') {
    return String(n)
  }

  if (!isNode(n)) {
    return ''
  }

  const own = (n.children ?? []).map(textOf).join('')

  return n.type === 'Button' ? `[${typeof n.props?.label === 'string' ? n.props.label : own}]` : own
}

const isFloating = (n: unknown): boolean => isNode(n) && n.props?.position === 'absolute'

/** Every node under (and including) this one, outermost first. */
export const walk = (n: unknown): { type: string; props?: Record<string, unknown>; children?: unknown[] }[] =>
  isNode(n) ? [n, ...(n.children ?? []).flatMap(walk)] : []

const place = (props: Record<string, unknown> | undefined): string =>
  (['top', 'bottom', 'left', 'right'] as const)
    .filter(side => typeof props?.[side] === 'number')
    .map(side => `${side} ${String(props?.[side])}`)
    .join(', ')

/** The node as lines. A Box with a border gets a frame; a floating Box is listed last. */
export const lines = (n: unknown): string[] => {
  if (!isNode(n)) {
    const text = textOf(n)

    return text === '' ? [] : [text]
  }

  if (n.type !== 'Box') {
    return [textOf(n)]
  }

  const children = n.children ?? []
  const flow = children.filter(c => !isFloating(c)).map(lines)
  const isColumn = typeof n.props?.flexDirection === 'string' && n.props.flexDirection.startsWith('column')
  const width = typeof n.props?.width === 'number' && n.props.width <= 40 ? n.props.width : 0
  let body: string[]

  if (isColumn) {
    body = flow.flat()
  } else {
    const height = Math.max(0, ...flow.map(l => l.length))
    body = Array.from({ length: height }, (_, i) =>
      flow
        .map(l => l[i] ?? '')
        .filter(s => s !== '')
        .join(n.props?.justifyContent === 'space-between' ? '   ·   ' : ' '),
    )
  }

  body = body.map(l => l.padEnd(width))

  if (typeof n.props?.borderStyle === 'string') {
    const side = n.props.borderStyle === 'dashed' ? '┆' : '│'
    body = ['╭──', ...body.map(l => `${side} ${l}`), '╰──']
  }

  const floats = children.filter(isFloating).flatMap(c => {
    const node = c as { props?: Record<string, unknown> }

    return [`  ⤷ floating (${place(node.props)}):`, ...lines({ ...node, props: { ...node.props, position: undefined } }).map(l => `    ${l}`)]
  })

  return [...body, ...floats]
}
