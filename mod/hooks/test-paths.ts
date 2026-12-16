// Tests keep a fake disk keyed by POSIX paths such as /home/sam/x. The engine resolves every
// path it hands to a hook, so on Windows that arrives as C:, then backslashes, and the fake disk
// misses. Hooks in tests call this first, so the same tests mean the same thing on every OS.
export const posix = (path: string): string => path.replace(/^[A-Za-z]:/, '').split(String.fromCharCode(92)).join('/')
