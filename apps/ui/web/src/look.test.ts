import { expect, test } from "vitest";
import sky from "./art/sky.svg?raw";
import css from "./styles.css?raw";

// The look can be read: the colours of styles.css, measured as WCAG 2.2 measures them, against everything they stand on.
type RGB = number[];
const rgb = (hex: string): RGB => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const token = (name: string) => rgb(new RegExp(`--${name}: (#[0-9a-f]{6})`).exec(css)![1]);
const over = (top: RGB, alpha: number, under: RGB): RGB => top.map((c, i) => c * alpha + under[i] * (1 - alpha));
const light = (c: RGB) => { const [r, g, b] = c.map(v => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a: RGB, b: RGB) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05);

const white = [255, 255, 255], ground = token("ground");
// the sky behind the page: every colour of its drawing at full strength, which it never reaches, and the glow of each step
const waves = [...sky.matchAll(/stop-color="(#[0-9a-f]{6})"/g)].map(m => rgb(m[1]));
const glows = [...css.matchAll(/--glow: rgb\((\d+) (\d+) (\d+) \/ ([\d.]+)\)/g)].map(m => over([+m[1], +m[2], +m[3]], +m[4], ground));
const open = [ground, ...waves, ...glows]; // where words lie on the sky itself
const glass = +/--glass: rgb\(255 255 255 \/ ([\d.]+)\)/.exec(css)![1];
const sheets = [white, token("sky"), ...open.map(c => over(white, glass, c))]; // where they lie on a sheet or a card

const least = (colour: string, on: RGB[]) => Math.min(...on.map(c => contrast(token(colour), c)));

test("the sky and the glow of each step were found", () => expect([waves.length > 0, glows.length]).toEqual([true, 4]));

test.each(["ink", "soft", "wrong"])("%s can be read on the sky and on every sheet", colour => expect(least(colour, [...open, ...sheets])).toBeGreaterThanOrEqual(4.5));

test("what is good is only said on a sheet, and can be read there", () => expect(least("sage", sheets)).toBeGreaterThanOrEqual(4.5));

test("large titles, rings and edges stand out by 3 to 1", () => {
  expect(least("blue", [...open, ...sheets])).toBeGreaterThanOrEqual(3); // a title's second line, and the focus ring
  expect(least("coral", [white, ground])).toBeGreaterThanOrEqual(3); // the ring around what is chosen
  expect(least("field", [white, ground])).toBeGreaterThanOrEqual(3); // the edge of a field to write in
});

test("white words stand on both ends of the main button, and so on all between", () => {
  for (const end of ["crimson", "coral", "ink"]) expect(contrast(white, token(end))).toBeGreaterThanOrEqual(4.5);
});

test("what lies on a tinted ground can be read", () => {
  for (const ground of ["sky", "blush"]) expect(contrast(token("ink"), token(ground))).toBeGreaterThanOrEqual(4.5);
});

// The page is a phone's first: what stands outside a width rule is the phone, and a wider window only adds to it.
const px = (name: string) => +new RegExp(`--${name}: (\\d+)px`).exec(css)![1]; // the first one written is the finger's; a mouse's follows it
test("it is written for a phone first, a finger can press it, and typing does not zoom", () => {
  expect(css).not.toMatch(/\(max-width/); // no rule says "narrower than"
  expect(css.replace(/@media \(hover: hover\) \{(.*\}\n|\n[^]*?\n\})/g, "")).not.toMatch(/:hover/); // a finger leaves no hover behind
  expect(Math.min(px("hit"), px("pill"), px("big"))).toBeGreaterThanOrEqual(44); // WCAG 2.5.5 and Apple's 44 points
  expect(px("typed")).toBeGreaterThanOrEqual(16); // under 16 px an iPhone zooms in on the field
});
