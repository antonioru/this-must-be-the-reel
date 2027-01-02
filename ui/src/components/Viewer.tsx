import { IconPlayerPlayFilled } from '@tabler/icons-react'
import { useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type Ref } from 'react'
import { api, at } from '../api'
import { captionPages, CAPTION, drawCaption, type Page } from '../preview/captions'
import { setBlur, setGrade } from '../preview/grade'
import { confetti, driftAt, isArticle, poseAt, type Shown } from '../preview/overlays'
import { length, out, placeAt, Player, windowOf, type Clip } from '../preview/player'
import { SoundPreview } from '../preview/sound'
import { useReel } from '../reel'
import type { Color, Scenes, Sound } from '../types'
import { minutes } from './format'
import { Under } from './Frame'
import { Grade } from './Grade'

/** What lies on the picture: its picture's address, too, and that of the pattern behind a meme. */
export type Laid = Shown & { src: string, ground?: string }
export type Heard = { url: string, start: number, end: number } // seconds of the video
export type Now = { scene: string, take: string, playing: boolean }

export type Handle = {
  play: (from?: number, until?: number) => void // seconds of the video; nothing: on from where it is
  show: (at: number) => void
  take: (clips: Clip[]) => void // one that is not in the video
  toggle: () => void
  now: () => { at: number, source: number, scene: string } | null
}

type Props = {
  S: Scenes
  list: Clip[]
  color: Color
  sound: Sound
  graded?: boolean
  laid?: Laid[]
  heard?: Heard[]
  onNow?: (now: Now) => void
  onFail: (text: string) => void
  children?: ReactNode
  ref: Ref<Handle>
}

const NONE: never[] = []

/** The video as it will be, on a phone: the takes with their cuts, framing, colour, sound and captions, and what lies on it. Nothing is
 *  rendered for it: what plays is the recording. Drawn on every frame straight into the page, no React in there. */
export const Viewer = ({ S, list, color, sound, graded = true, laid = NONE, heard = NONE, onNow, onFail, children, ref }: Props) => {
  const { slug, reload } = useReel()
  const [W, H] = S.output
  const va = useRef<HTMLVideoElement>(null)
  const vb = useRef<HTMLVideoElement>(null)
  const phone = useRef<HTMLDivElement>(null)
  const footage = useRef<HTMLDivElement>(null)
  const layer = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const caption = useRef<SVGTextElement>(null)
  const lift = useRef<SVGGElement>(null)
  const seek = useRef<HTMLInputElement>(null)
  const time = useRef<HTMLSpanElement>(null)
  const grade = useRef<SVGSVGElement>(null)
  const blur = useRef(0)
  const player = useRef<Player>(null!)
  const hear = useRef<SoundPreview>(null!)
  const until = useRef<number | null>(null)
  const redraw = useRef(() => {})
  const [now, setNow] = useState<Now | null>(null)
  const wide = useMemo(() => windowOf(S.source, S.output), [S.source, S.output])
  const latest = useRef({ list, laid, heard, onNow, onFail })

  useLayoutEffect(() => {
    latest.current = { list, laid, heard, onNow, onFail }
  })

  useEffect(() => {
    const vids: [HTMLVideoElement, HTMLVideoElement] = [va.current!, vb.current!]
    const text = caption.current!
    const preview = hear.current = new SoundPreview(sound)
    let queue: Clip[] | null = null
    let pages: Page[] = []
    let total = 0
    let was: Now | null = null
    let bars: [string, number, number][] = []
    const visible = new Map<Element, string>() // the moving pictures on screen: each starts anew when it comes
    const paint = () => {
      const p = player.current
      const m = p.now()
      if (!m) return
      const { laid, heard } = latest.current
      const reel = p.mode === 'edit'
      if (queue !== p.queue) {
        queue = p.queue
        pages = captionPages(queue)
        total = length(queue)
        bars = []
        let t = 0
        for (const c of queue) {
          const b = bars.at(-1)
          if (b?.[0] === c.scene) b[2] += out(c)
          else bars.push([c.scene, t, t + out(c)])
          t += out(c)
        }
      }
      if (until.current !== null && p.playing && m.at >= until.current) {
        until.current = null
        p.halt()
      }
      let down = 0
      let up = 0
      const pictures = [...layer.current!.children]
      pictures.forEach((el, k) => {
        const s = laid[k]
        const pose = s && reel ? poseAt(s, laid, m.at) : null
        const img = el as HTMLImageElement
        img.style.visibility = pose ? 'visible' : 'hidden'
        if (!pose) return void visible.delete(img)
        if (visible.get(img) !== s.src) {
          visible.set(img, s.src)
          if (isArticle(s.entry) || /\.gif/.test(s.src)) restart(img, s.src)
        }
        // its pattern, behind the picture where that is clear: as wide as it, side by side, and as far along as the export has it now
        const [right, below] = driftAt(s, m.at).map(far => `${100 * far * pose.w}cqw`)
        const ground = s.ground ? `; background: url("${s.ground}") ${right} ${below} / 100% auto` : ''
        img.style.cssText = `visibility: visible; left: ${100 * pose.x}%; top: ${100 * pose.y}%; `
          + `width: ${100 * pose.w}%; height: ${100 * pose.h}%; opacity: ${pose.opacity}${ground}`
        down = Math.max(down, pose.down)
        up = Math.max(up, pose.up)
      })
      footage.current!.style.transform = down ? `translateY(${100 * down}%)` : ''
      lift.current!.setAttribute('transform', `translate(0 ${-up * H})`)
      drawCaption(text, pages, m.at, S.output)
      const c = canvas.current
      if (c) {
        const g = c.getContext('2d')!
        g.clearRect(0, 0, c.width, c.height)
        if (reel) laid.forEach(s => confetti(g, s, laid, m.at))
      }
      const on = p.playing && reel ? heard.filter(h => h.start <= m.at && m.at < h.end) : []
      on.forEach(h => preview.effect(h.url, m.at - h.start))
      preview.quiet(new Set(on.map(h => h.url)))
      const { scene, take } = m.clip
      const bar = seek.current!
      bar.max = String(total)
      bar.value = String(m.at)
      bar.setAttribute('aria-valuetext', `${minutes(m.at)} of ${minutes(total)}`)
      const drawn = bar.previousElementSibling!
      if (drawn.children.length !== bars.length) drawn.replaceChildren(...bars.map(() => document.createElement('i')))
      bars.forEach(([, a, b], k) => {
        const el = drawn.children[k] as HTMLElement
        el.style.flexGrow = String(b - a)
        el.style.setProperty('--done', String(Math.min(1, Math.max(0, (m.at - a) / (b - a)))))
      })
      time.current!.textContent = `${minutes(m.at)} / ${minutes(total)}`
      if (was?.scene !== scene || was.take !== take || was.playing !== p.playing) {
        was = { scene, take, playing: p.playing }
        setNow(was)
        latest.current.onNow?.(was)
      }
    }
    redraw.current = paint
    player.current = new Player(vids, wide, {
      paint,
      fail: text => latest.current.onFail(text),
      prime: () => preview.start(vids).catch((e) => {
        console.error(e)
        latest.current.onFail('This browser plays the sound without the voice settings. The exported video has them.')
      })
    })
    // a caption drawn before is sized for another font
    document.fonts.load('800 10px Geist').catch(() => {}).then(() => {
      text.textContent = ''
      paint()
    })
    const size = new ResizeObserver(() => { // it still tells of a step that is being left
      if (phone.current) setBlur(grade.current!, blur.current, phone.current.clientWidth / wide[0])
    })
    size.observe(phone.current!)
    return () => {
      player.current.halt()
      size.disconnect()
      preview.close()
      vids.forEach((v) => { // lets go of the recording
        v.removeAttribute('src')
        v.load()
      })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- made once: an effect below brings another sound, and the sizes stay
  }, [])

  useEffect(() => {
    player.current.update(list)
  }, [list])

  useEffect(() => {
    redraw.current()
  }, [laid, heard])

  useEffect(() => { // the SVG filter, set to what the server computes for these values
    let gone = false // a later change is on its way
    api.colorTables(color).then((t) => {
      if (gone) return
      setGrade(grade.current!, t)
      setBlur(grade.current!, blur.current = t.blur, phone.current!.clientWidth / wide[0])
    }).catch((e) => {
      if (!gone) latest.current.onFail(e.message)
    })
    return () => {
      gone = true
    }
  }, [color, wide])

  useEffect(() => { // the gains that bring the voice to the video's loudness, measured by the server
    let gone = false
    const { by: _, ...values } = sound
    hear.current.set({ sound })
    api.soundLevel(slug, values).then((gains) => {
      if (!gone) hear.current.set({ gains })
    }).catch((e) => {
      if (!gone) latest.current.onFail(e.message)
    })
    return () => {
      gone = true
    }
  }, [sound, slug])

  const from = (t: number, end: number | null = null) => {
    until.current = end
    const list = latest.current.list
    const [i, offset] = placeAt(list, t)
    player.current.start(list, i, 'edit', offset)
  }

  const show = (t: number) => {
    until.current = null
    const list = latest.current.list
    const [i, offset] = placeAt(list, t)
    player.current.cue(list, i, offset)
  }

  const toggle = () => {
    until.current = null
    player.current.toggle(latest.current.list)
  }

  useImperativeHandle(ref, () => ({
    show,
    toggle,
    play: (t, end) => {
      if (t !== undefined) from(t, end)
      else if (!player.current.playing) toggle()
    },
    take: (clips) => {
      until.current = null
      player.current.start(clips, 0, 'take')
    },
    now: () => {
      const m = player.current.now()
      return m && { at: m.at, source: m.source, scene: m.clip.scene }
    }
  }), [])

  const notPlaying = async (why: MediaError | null) => { // the server knows whether the recording is there; else it is the browser
    console.error(why)
    await reload() // which shows a recording that is gone
    onFail('This browser cannot play your video. Open the page in Chrome or Safari.')
  }

  return (
    <section className="viewer" aria-label="Preview">
      <div className="screen">
        <div ref={phone} className="phone" style={{ aspectRatio: `${W} / ${H}`, backgroundImage: `url(${at(slug, 'thumb.jpg')})` }}>
          <div ref={footage} className={graded ? 'footage graded' : 'footage'}>
            {[0, 1].map(i => ( // the class is the player's: React sets it once
              <video
                key={i}
                ref={i ? vb : va}
                className={i ? 'back' : ''}
                src={at(slug, 'video')}
                preload="auto"
                playsInline
                onError={(e) => { if (e.currentTarget.getAttribute('src')) notPlaying(e.currentTarget.error) }}
              />
            ))}
          </div>
          {laid.some(s => s.entry.type === 'icon' && s.entry.confetti) && <canvas ref={canvas} width={W} height={H} />}
          <div ref={layer} className="laid">{laid.map(s => <img key={s.at.key} src={s.src} alt="" />)}</div>
          <svg className="caption" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
            <g ref={lift}>
              <text ref={caption} x={W / 2} y={CAPTION.baseline * H} />
            </g>
          </svg>
          <button type="button" className="tap" aria-label={now?.playing ? 'Pause' : 'Play'} onClick={toggle}>
            {!now?.playing && <span><IconPlayerPlayFilled /></span>}
          </button>
          <div className="bars">
            <div aria-hidden="true" />
            <input
              ref={seek}
              type="range"
              min="0"
              step="0.05"
              defaultValue="0"
              aria-label="Where in the video"
              onInput={(e) => {
                const t = Number(e.currentTarget.value)
                if (player.current.playing) from(t)
                else show(t)
              }}
            />
          </div>
        </div>
        <Under><span ref={time}>0:00</span></Under>
      </div>
      {children && <div className="rail">{children}</div>}
      <Grade ref={grade} />
    </section>
  )
}

/** A GIF, or an article, from its first frame, as the export has it: another address for the same file starts it anew. */
const files = new Map<string, Promise<Blob>>()

const restart = (img: HTMLImageElement, src: string): void => {
  if (!files.has(src)) files.set(src, fetch(src).then(r => r.blob()))
  files.get(src)!.then((b) => {
    const old = img.src
    img.src = URL.createObjectURL(b)
    if (old.startsWith('blob:')) URL.revokeObjectURL(old)
  }).catch(e => console.error(src, e))
}
