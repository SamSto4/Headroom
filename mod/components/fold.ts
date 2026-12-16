// What a folded panel says in place of the full "what to add" line. Pure: no drawing.

/** The "what to add" line without its hints: "where and finished product". */
export const shortAdd = (add: string): string => add.replace(/ \([^)]*\)/g, '')
