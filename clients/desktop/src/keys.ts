/**
 * Keys for the shortcuts: a key press turned into Electron's accelerator (`Command+Alt+P`), and
 * an accelerator shown as the system shows keys (⌘⌥P on a Mac, Ctrl+Alt+P elsewhere).
 */

/** A key press, as Electron's `before-input-event` gives it. */
export type KeyPress = { code: string; key: string; meta: boolean; control: boolean; alt: boolean; shift: boolean }

export type Recorded = { accelerator: string } | { problem: string } | { waiting: true } | { cancel: true }

const NAMED: Record<string, string> = {
  ArrowUp: 'Up',
  ArrowDown: 'Down',
  ArrowLeft: 'Left',
  ArrowRight: 'Right',
  Space: 'Space',
  Enter: 'Enter',
  NumpadEnter: 'Enter',
  Tab: 'Tab',
  Backspace: 'Backspace',
  Delete: 'Delete',
  Insert: 'Insert',
  Home: 'Home',
  End: 'End',
  PageUp: 'PageUp',
  PageDown: 'PageDown',
  Escape: 'Escape',
  Minus: '-',
  Equal: '=',
  BracketLeft: '[',
  BracketRight: ']',
  Backslash: '\\',
  Semicolon: ';',
  Quote: "'",
  Comma: ',',
  Period: '.',
  Slash: '/',
  Backquote: '`',
  NumpadAdd: 'numadd',
  NumpadSubtract: 'numsub',
  NumpadMultiply: 'nummult',
  NumpadDivide: 'numdiv',
  NumpadDecimal: 'numdec',
}

const MODIFIER_KEYS = new Set(['Meta', 'Control', 'Alt', 'Shift', 'AltGraph', 'CapsLock', 'Fn', 'OS'])

/** The key's own part of an accelerator (null: not one a shortcut can use). By where the key
 * is (its code), so a layout's letters don't move it. */
function keyPart(code: string): string | null {
  let m: RegExpExecArray | null
  if ((m = /^Key([A-Z])$/.exec(code))) return m[1]
  if ((m = /^Digit(\d)$/.exec(code))) return m[1]
  if ((m = /^Numpad(\d)$/.exec(code))) return `num${m[1]}`
  if ((m = /^F(\d{1,2})$/.exec(code)) && Number(m[1]) >= 1 && Number(m[1]) <= 24) return `F${m[1]}`
  return NAMED[code] ?? null
}

/** What a key press makes: a shortcut, a problem with it, nothing yet (only modifiers held),
 * or a cancel (Escape on its own). */
export function recordKey(press: KeyPress, mac: boolean): Recorded {
  if (MODIFIER_KEYS.has(press.key)) return { waiting: true }
  const key = keyPart(press.code)
  const strong = press.meta || press.control || press.alt
  if (press.code === 'Escape' && !strong && !press.shift) return { cancel: true }
  if (!key) return { problem: 'That key can’t be a shortcut. Try a letter, a number, an arrow, or F1–F24.' }
  // (A key on its own, or with only Shift, would be taken from every app: typing it anywhere
  // would play or pause. The function keys are the exception.)
  if (!strong && !/^F\d+$/.test(key)) return { problem: mac ? 'Hold ⌘, ⌥ or ⌃ with the key.' : 'Hold Ctrl or Alt with the key.' }
  const parts = [
    press.control && 'Control',
    press.alt && 'Alt',
    press.shift && 'Shift',
    press.meta && (mac ? 'Command' : 'Super'),
    key,
  ].filter((p): p is string => Boolean(p))
  return { accelerator: parts.join('+') }
}

const ALIASES: Record<string, string> = {
  cmd: 'command',
  ctrl: 'control',
  option: 'alt',
  meta: 'super',
  return: 'enter',
  plus: '+',
}

/** An accelerator's modifiers (sorted, by their full names) and key, so two ways of writing the
 * same keys compare equal: `CommandOrControl+Alt+P` is `Command+Alt+P` on a Mac. */
function parts(accelerator: string, mac: boolean): { modifiers: string[]; key: string } {
  const raw = accelerator.trim().split(/\+(?!$)/)
  const key = (raw.pop() ?? '').toLowerCase()
  const modifiers = raw.map((p) => {
    const lower = p.toLowerCase()
    if (lower === 'commandorcontrol' || lower === 'cmdorctrl') return mac ? 'command' : 'control'
    const named = ALIASES[lower] ?? lower
    return !mac && named === 'command' ? 'super' : named
  })
  return { modifiers: [...new Set(modifiers)].sort(), key: ALIASES[key] ?? key }
}

/** The same keys, however they're written. */
export function sameKeys(a: string, b: string, mac: boolean): boolean {
  const [x, y] = [parts(a, mac), parts(b, mac)]
  return x.key === y.key && x.modifiers.join('+') === y.modifiers.join('+')
}

const MAC_SYMBOLS: Record<string, string> = { control: '⌃', alt: '⌥', shift: '⇧', command: '⌘', super: '⌘' }
const WORDS: Record<string, string> = { control: 'Ctrl', alt: 'Alt', shift: 'Shift', command: 'Super', super: 'Super' }
const KEY_LABELS: Record<string, string> = {
  up: '↑',
  down: '↓',
  left: '←',
  right: '→',
  space: 'Space',
  enter: '↩',
  tab: 'Tab',
  backspace: '⌫',
  delete: 'Delete',
  escape: 'Esc',
  pageup: 'Page Up',
  pagedown: 'Page Down',
  home: 'Home',
  end: 'End',
  insert: 'Insert',
  numadd: 'Num +',
  numsub: 'Num −',
  nummult: 'Num ×',
  numdiv: 'Num ÷',
  numdec: 'Num .',
}

/** An accelerator as the system shows keys: ⌃⌥⇧⌘P on a Mac (in its order), Ctrl+Alt+P elsewhere. */
export function keyLabel(accelerator: string, mac: boolean): string {
  const { modifiers, key } = parts(accelerator, mac)
  const order = ['control', 'alt', 'shift', 'command', 'super']
  const sorted = order.filter((m) => modifiers.includes(m))
  const num = /^num(\d)$/.exec(key)
  const shown = KEY_LABELS[key] ?? (num ? `Num ${num[1]}` : key.length === 1 ? key.toUpperCase() : key.replace(/^f(\d+)$/, 'F$1'))
  if (mac) return sorted.map((m) => MAC_SYMBOLS[m]).join('') + shown
  return [...sorted.map((m) => WORDS[m]), shown].join('+')
}
