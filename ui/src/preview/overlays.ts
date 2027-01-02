// What lies on the picture, in the live preview, as the export draws it: the engine's overlays.Drawer, ported (its _motion, pose, _make_room and drift).
import type { Overlay, ShownEntry, SoundEffect } from '../types'
import { CAPTION } from './captions.ts' // with its ending: a check runs this file in node as it is

const FPS = 25
const LANDED = 0.8
const SEAM = CAPTION.baseline - CAPTION.cap / 2 - 0.5 // from a caption's place up to the top half's edge
const DRIFT = [0.04, 0.04] // how far a meme's pattern goes in a second, to the right and down: shares of its width
export type Shown = { entry: Overlay, at: ShownEntry }
/** Its centre and size in shares of the frame; `down`: how far the picture goes down under it, `up`: the caption up. */
export type Pose = { x: number, y: number, w: number, h: number, opacity: number, down: number, up: number }

/** A news article: the engine names its file so (news_article.py). */
export const isArticle = (e: Overlay | SoundEffect): boolean =>
  'type' in e && e.type === 'meme' && /\/article-/.test(e.asset)

const topHalf = (s: Shown) => s.entry.type === 'meme' && s.entry.layout === 'top-half'

/** Where it is at second `t` of the reel; null: not on screen. `all`: what else is, as a top-half meme can take over from another. */
export const poseAt = (s: Shown, all: Shown[], t: number): Pose | null => {
  const { start, end, track } = s.at
  const o = s.entry
  const i = track.findLastIndex(p => p[0] <= t + 1e-3)
  if (t < start - 1e-6 || t >= end - 1e-6 || !track.length) return null
  const [t0, x0, y0, w0, h0, down] = track[Math.max(0, i)]
  let [x, y, w, h] = [x0, y0, w0, h0]
  const next = track[i + 1]
  if (i >= 0 && next && next[0] - t0 < 0.15) { // it moves with something: a place every 0.1 s
    const k = (t - t0) / (next[0] - t0)
    x += k * (next[1] - x)
    y += k * (next[2] - y)
    w += k * (next[3] - w)
    h += k * (next[4] - h)
  }
  const relay = topHalf(s) && all.some(q => q !== s && topHalf(q) && !q.entry.exit_dur && Math.abs(q.at.end - start) < 1e-3)
  const u = relay ? 1 : Math.min(1, (t - start + 1 / FPS) / o.enter_dur)
  const a = o.exit_dur ? Math.min(1, (end - t) / o.exit_dur) : 1
  const far = (1 - u) ** 3 // from just outside the frame, slowing down into place
  const moved = topHalf(s) ? (1 - far) * a : 0
  if (o.enter === 'slide-in') {
    x += far * ({ left: -w / 2, right: 1 + w / 2, top: x, bottom: x }[o.side] - x)
    y += far * ({ top: -h / 2, bottom: 1 + h / 2, left: y, right: y }[o.side] - y)
  }
  return { x, y, w, h, opacity: o.enter === 'fade-in' ? Math.min(a, u) : a, down: moved * down, up: moved * SEAM }
}

/** How far the pattern behind a meme has gone at second `t` of the reel, to the right and down, as shares of its width. */
export const driftAt = (s: Shown, t: number): [number, number] => [DRIFT[0] * (t - s.at.start), DRIFT[1] * (t - s.at.start)]

// ---------- confetti ----------

const COLOURS = ['#26ccff', '#a25afd', '#ff5e7e', '#88ff5a', '#fcff42', '#ffa62d', '#ff36ff']

/** The burst behind an icon that has some, at second `t`: canvas-confetti's motion and colours, as the export's _confetti has them
 *  (https://github.com/catdad/canvas-confetti, ISC licence, (c) 2020 Kiril Vatev). The pieces are other ones, each frame the same. */
export const confetti = (c: CanvasRenderingContext2D, s: Shown, all: Shown[], t: number): void => {
  const land = s.at.start + LANDED * s.entry.enter_dur
  const age = t - land
  const life = s.at.end - land
  const at = poseAt(s, all, land)
  const [W, H] = [c.canvas.width, c.canvas.height]
  if (s.entry.type !== 'icon' || !s.entry.confetti || age < 0 || age >= life || !at) return
  let seed = 1 + Math.round(land * 1000)

  const r = () => {
    seed = (seed * 48271) % 2147483647
    return seed / 2147483647
  }

  const n = 60 * age
  const k = W / 720
  c.globalAlpha = 1 - age / life
  for (let i = 0; i < 100; i++) {
    const angle = 2 * Math.PI * r()
    const far = 34 * (0.5 + r()) * (1 - 0.9 ** n) / 0.1
    const wobble = 10 * r() + Math.min(0.11, 0.05 + 0.1 * r()) * n
    const tilt = Math.PI * (0.25 + 0.5 * r()) + 0.1 * n
    const long = 2 + r()
    const [px, py] = [at.x * W + k * Math.cos(angle) * far, at.y * H + k * (Math.sin(angle) * far + 3 * n)]
    const [ax, ay, bx, by] = [
      20 * Math.cos(wobble),
      20 * Math.sin(wobble),
      2 * long * Math.cos(tilt),
      2 * long * Math.sin(tilt)
    ].map(v => v * k)
    c.fillStyle = COLOURS[i % COLOURS.length]
    c.beginPath()
    c.moveTo(px, py)
    c.lineTo(px + ax, py + by)
    c.lineTo(px + ax + bx, py + ay + by)
    c.lineTo(px + bx, py + ay)
    c.fill()
  }
  c.globalAlpha = 1
}
