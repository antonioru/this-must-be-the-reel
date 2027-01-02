import { DEFAULT_THEME, mergeMantineTheme } from '@mantine/core'
import { expect, test } from 'vitest'
import css from './styles.css?raw'
import { theme, variables } from './theme'

// The look can be read: the colours of theme.ts, measured as WCAG 2.2 measures them, against everything they stand on.
const all = mergeMantineTheme(DEFAULT_THEME, theme)
const named = variables(all).light

/** "gray-7", or a name that theme.ts gives a shade: "dimmed" */
const shade = (name: string): string => {
  const [, colour, n] = /([a-z]+)-(\d)\)?$/.exec(named[`--mantine-color-${name}`] ?? name)!
  return all.colors[colour][+n]
}

const light = (hex: string) => {
  const [r, g, b] = [1, 3, 5]
    .map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))

  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

const contrast = (a: string, b: string) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05)
const white = '#ffffff'
const ground = shade('gray-1')

test('it is measured right: black on white is 21 to 1, and the text is the darkest grey', () => {
  expect(contrast('#000000', white)).toBeCloseTo(21)
  expect(all.black).toBe(shade('gray-9'))
})

test.each(['gray-9', 'dimmed', 'placeholder', 'anchor', 'error'])('%s can be read on the ground and on a card', (name) => {
  for (const under of [ground, white]) expect(contrast(shade(name), under)).toBeGreaterThanOrEqual(4.5)
})

test('what is good is only said on a card, and can be read there', () =>
  expect(contrast(shade('success'), white)).toBeGreaterThanOrEqual(4.5))

test.each([ // as the library draws them: full, or pale with dark words; the second ground is the one under the mouse
  ['the main button', white, ['blue-6', 'blue-7']],
  ['a pale blue one', shade('blue-9'), ['blue-1', 'blue-2']],
  ['a grey one', shade('gray-9'), ['gray-1', 'gray-2']],
  ['a note', all.black, ['blue-1']],
  ['what went wrong', all.black, ['red-1']],
  ['the sign of a step', shade('gray-7'), ['blue-0']],
  ['the tick of one that is done', shade('blue-7'), ['blue-1']]
])('the words on %s can be read', (_, words, grounds) => {
  for (const under of grounds) expect(contrast(words, shade(under))).toBeGreaterThanOrEqual(4.5)
})

test('rings and edges stand out by 3 to 1', () => {
  for (const under of [ground, white]) {
    expect(contrast(shade('blue-6'), under)).toBeGreaterThanOrEqual(3) // around what is chosen, and what has the focus
    expect(contrast(shade('gray-6'), under)).toBeGreaterThanOrEqual(3) // a field to write in, and the place to drop a video
  }
})

test.each(['Modal', 'Drawer'])('the cross of a %s has a name for a screen reader', dialog =>
  expect(all.components[dialog]!.defaultProps.closeButtonProps).toHaveProperty('aria-label'))

// The page is a phone's first: what stands outside a width rule is the phone, and a wider window only adds to it.
test('it is written for a phone first, a finger can press it, and typing does not zoom', () => {
  const finger = /@media \(pointer: coarse\) \{\n([^]*?)\n\}/.exec(css)![1]
  expect(css).not.toMatch(/\(max-width/) // no rule says "narrower than"
  expect(css.replace(/@media \(hover: hover\) \{.*\}\n/g, '')).not.toMatch(/:hover/) // a finger leaves no hover behind
  const tall = [...finger.matchAll(/(?:height(?:-[a-z-]+)?|ai-size-[a-z]+): (\d+)px/g)].map(m => +m[1])
  expect(tall.length).toBeGreaterThan(5)
  expect(Math.min(...tall)).toBeGreaterThanOrEqual(44) // WCAG 2.5.5 and Apple's 44 points
  expect(+/Input-input \{ font-size: (\d+)px/.exec(finger)![1]).toBeGreaterThanOrEqual(16) // under 16 px an iPhone zooms in on the field
})
