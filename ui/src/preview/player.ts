import type { CaptionWord, PlannedShot } from '../types'
import { cropAt } from './zoom.ts' // with its ending: a check runs this file in node as it is

/** A stretch of the recording that plays, with the shots framed in it and the words of its take. */
export type Clip = {
  scene: string
  take: string
  start: number
  end: number
  speed: number
  words: CaptionWord[]
  shots: PlannedShot[]
}

export const span = (c: Clip) => c.end - c.start // seconds of the recording
export const out = (c: Clip) => (c.end - c.start) / c.speed // seconds of the edit
export const length = (clips: Clip[]) => clips.reduce((a, c) => a + out(c), 0)
/** A number as Python rounds it: a half goes to the even one. */
const round = (x: number) => (x % 1 === 0.5 ? 2 * Math.round(x / 2) : Math.round(x))

/** A stretch of the recording as the export plays it (timeline.timeline): from the nearest frame on, for whole frames of the video, which has 25 a second. */
export const onFrames = (a: number, b: number, speed: number, fps: number): [number, number] => {
  const start = round(a * fps) / fps
  const frames = Math.max(1, round(((b - start) * 25) / speed))
  return [start, start + (frames * speed) / 25]
}

/** How much of the recording's width and height a reel of `output` shows at zoom 1: all of a 9:16 one, the middle of a wide one. */
export const windowOf = ({ width, height }: { width: number, height: number }, [w, h]: [number, number]): [number, number] => {
  const wide = Math.min(1, (height * w) / h / width)
  return [wide, (wide * width * h) / w / height]
}

/** When the reel shows a second of the recording, in seconds of the reel: the nearest that plays, of `scene` if that plays. */
export const reelAt = (list: Clip[], at: number, scene?: string): number => {
  const mine = list.some(c => c.scene === scene)
  let t = 0
  let best = { off: Infinity, t: 0 }
  for (const c of list) {
    const off = Math.max(c.start - at, at - c.end, 0)
    if ((!mine || c.scene === scene) && off < best.off) best = { off, t: t + Math.min(Math.max(at - c.start, 0), span(c)) / c.speed }
    t += out(c)
  }
  return best.t
}

/** Where `t` seconds of the reel are: the clip, and how many seconds of the recording into it. */
export const placeAt = (list: Clip[], t: number): [number, number] => {
  let i = 0
  while (i + 1 < list.length && t >= out(list[i]) - 1e-6) t -= out(list[i++]) // at a cut, what comes after it, however the sums round
  return [i, list[i] ? Math.max(0, Math.min(t * list[i].speed, span(list[i]) - 0.05)) : 0]
}

export const firstClip = (list: Clip[], scene: string) => Math.max(0, list.findIndex(c => c.scene === scene)) // none: your own cuts take it all out

const seekTo = (v: HTMLVideoElement, t: number) => new Promise<unknown>((done) => {
  const go = () => {
    if (Math.abs(v.currentTime - t) < 0.01 && !v.seeking) return done(0)
    v.addEventListener('seeked', done, { once: true })
    v.currentTime = t
  }
  if (v.readyState >= 1) go()
  else v.addEventListener('loadedmetadata', go, { once: true })
})

/** Where the player is: the clip on screen, how far into all that plays, in seconds of the edit, and the recording's second. */
export type Moment = { clip: Clip, at: number, source: number }

/** Plays clips back to back on two stacked videos, so the next clip is already cued when the current one ends. The one that is
 *  not in front has the class `back`. `paint` is called on every frame that plays, and whenever something else changed. */
export class Player {
  queue: Clip[] = []
  qi = 0
  mode: 'edit' | 'take' = 'edit'
  playing = false
  private vids: [HTMLVideoElement, HTMLVideoElement]
  private on: { paint: () => void, prime: () => Promise<unknown>, fail: (text: string) => void }
  private front = 0
  private raf = 0
  private gen = 0
  private primed: Promise<unknown> | null = null
  private window: [number, number]

  /** `window`: how much of the recording's width and height the picture shows at zoom 1 (see windowOf). */
  constructor(vids: Player['vids'], window: [number, number], on: Player['on']) {
    this.vids = vids
    this.window = window
    this.on = on
    vids.forEach((v) => {
      v.preservesPitch = true
      v.style.width = `${100 / window[0]}%`
      v.style.height = `${100 / window[1]}%`
    })
  }

  // ponytail: Safari only lets a video start with sound once a click has started it; prime both players on the first click
  // (and make the sound preview's audio graph then: browsers start audio only after a click)
  private prime(): Promise<unknown> {
    return this.primed ??= Promise.all([this.on.prime(), ...this.vids.map((v) => {
      v.muted = true
      return v.play().catch(() => {}).then(() => {
        v.pause()
        v.muted = false
      })
    })])
  }

  private frameVideo(v: HTMLVideoElement, clip: Clip | undefined): void { // the crop of the shot on screen at this moment
    if (!clip) return
    const t = v.currentTime
    const c = cropAt(shotAt(clip, t), t)
    const [w, h] = this.window
    v.style.transform = `translate(${(100 * (w / 2 - c.x * c.zoom)).toFixed(3)}%, ${(100 * (h / 2 - c.y * c.zoom)).toFixed(3)}%) `
      + `scale(${c.zoom.toFixed(4)})`
  }

  private stuck(e: unknown): void { // what the browser says is for the console
    console.error(e)
    this.on.fail('The video did not start. Press play again.')
  }

  private cueNext(): void {
    const n = this.queue[this.qi + 1]
    const v = this.vids[1 - this.front]
    if (!n) return
    v.playbackRate = n.speed
    seekTo(v, n.start).then(() => this.frameVideo(v, n))
  }

  halt(): void {
    this.gen++
    cancelAnimationFrame(this.raf)
    this.vids.forEach(v => v.pause())
    this.playing = false
  }

  async start(list: Clip[], i: number, mode: Player['mode'], offset = 0): Promise<void> {
    this.halt()
    if (!list.length) return this.on.fail('There is nothing to play: every scene is left out.')
    const g = this.gen
    this.queue = list
    this.qi = i
    this.mode = mode
    await this.prime()
    const v = this.vids[this.front]
    await seekTo(v, list[i].start + offset)
    if (g !== this.gen) return // another click took over
    v.playbackRate = this.queue[i].speed // not list's: another speed or framing may have come meanwhile
    this.frameVideo(v, this.queue[i])
    this.cueNext()
    try {
      await v.play()
    }
    catch (e) {
      if (g === this.gen) this.stuck(e)
      return
    }
    if (g !== this.gen) return
    this.playing = true
    this.tick()
  }

  /** Shows clip `i`, `offset` seconds of the recording into it, without playing. */
  cue(list: Clip[], i: number, offset = 0): void {
    if (!list.length) return
    this.halt()
    const g = this.gen
    this.queue = list
    this.qi = i
    this.mode = 'edit'
    seekTo(this.vids[this.front], list[i].start + offset).then(() => {
      if (g === this.gen) this.on.paint()
    })
    this.cueNext()
  }

  private tick = (): void => {
    const v = this.vids[this.front]
    const c = this.queue[this.qi]
    if (v.currentTime >= c.end || v.ended) {
      v.pause()
      if (this.qi + 1 >= this.queue.length) {
        this.playing = false
        this.qi = this.queue.length
        return this.on.paint()
      }
      this.qi++
      this.front = 1 - this.front
      this.vids.forEach((v, i) => v.classList.toggle('back', i !== this.front))
      const nv = this.vids[this.front]
      const g = this.gen
      nv.playbackRate = this.queue[this.qi].speed
      this.frameVideo(nv, this.queue[this.qi])
      nv.play().catch((e) => {
        if (g === this.gen) this.stuck(e)
      })
      this.cueNext()
    }
    this.on.paint()
    if (this.playing) this.raf = requestAnimationFrame(this.tick) // paint may have stopped it
  }

  /** Pause, go on, or play `edit` from its start when there is nothing to go on with. */
  toggle(edit: Clip[]): void {
    if (this.playing) {
      this.halt()
      return this.on.paint()
    }
    if (this.qi < this.queue.length) { // resume
      const g = ++this.gen
      this.vids[this.front].playbackRate = this.queue[this.qi].speed
      this.prime()
        .then(() => {
          if (g === this.gen) return this.vids[this.front].play()
        })
        .then(() => {
          if (g === this.gen) {
            this.playing = true
            this.tick()
          }
        })
        .catch((e) => {
          if (g === this.gen) this.stuck(e)
        })
    }
    else {
      this.start(edit, 0, 'edit')
    }
  }

  /** The edit changed under the player. */
  update(list: Clip[]): void {
    if (!this.queue.length) return this.cue(list, 0) // the page has just opened
    if (this.mode === 'edit' && this.qi >= this.queue.length) { // it had ended
      this.queue = list
      this.qi = list.length
    }
    else if (this.mode === 'edit') {
      const same = list.length === this.queue.length && list.every((c, i) => {
        const q = this.queue[i]
        return c.take === q.take && c.start === q.start && Math.abs(c.end - q.end) < 0.05
      })
      if (same) { // the same time plays, to a frame: another speed or framing applies at once
        this.queue = list
        this.vids[this.front].playbackRate = list[this.qi].speed
        this.cueNext()
      }
      else {
        const [i, offset] = this.goesOn(list)
        if (this.playing) this.start(list, i, 'edit', offset)
        else this.cue(list, i, offset)
      }
    }
    this.on.paint()
  }

  /** Where another list goes on: at the same moment, or at the start of its scene when that is gone, or at what comes in its place. */
  private goesOn(list: Clip[]): [number, number] {
    const { scene } = this.queue[this.qi]
    const t = this.vids[this.front].currentTime
    const at = list.findIndex(c => c.scene === scene && c.start <= t && t < c.end)
    if (at >= 0) return [at, t - list[at].start]
    if (list.some(c => c.scene === scene)) return [firstClip(list, scene), 0]
    return placeAt(list, length(this.queue.slice(0, this.qi)))
  }

  /** Sets the crop of the frame on screen, and says where that is; null: nothing cued. */
  now(): Moment | null {
    const i = Math.min(this.qi, this.queue.length - 1)
    const clip = this.queue[i]
    if (!clip) return null
    const v = this.vids[this.front]
    this.frameVideo(v, clip)
    const into = Math.max(0, Math.min(v.currentTime, clip.end) - clip.start) / clip.speed
    return { clip, at: length(this.queue.slice(0, i)) + into, source: v.currentTime }
  }
}

const shotAt = (c: Clip, t: number): PlannedShot => c.shots.find(p => t < p.end) ?? c.shots[c.shots.length - 1]
