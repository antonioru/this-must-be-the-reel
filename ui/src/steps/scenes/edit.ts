// The edit as the Scenes step changes it, without React: what plays, and what a change does to it. The page's own buttons and Claude's
// answers make the same changes.
import { api, type ApiError } from '../../api.ts' // with their endings: a check runs this file in node as it is
import { onFrames, windowOf, type Clip } from '../../preview/player.ts'
import { tokens } from '../creative/doc.ts'
import type { Color, Crop, Cut, CutSave, PlannedShot, Scene, SceneChange, Scenes, SceneTake, Shots, Sound } from '../../types'

export type Edit = {
  picks: Record<string, string> // scene id -> take id
  speeds: Record<string, number> // scene id -> speed the user set (absent: automatic)
  color: Color
  sound: Sound
  shots: Shots // the server works out what plays by it: Scenes has the takes as they then are
}

export const takesOf = (s: Scene) => s.takes.concat(s.excluded)
export const chosen = (s: Scene, e: Pick<Edit, 'picks'>): SceneTake => takesOf(s).find(t => t.take === e.picks[s.id])!

export const speedOf = (s: Scene, e: Pick<Edit, 'picks' | 'speeds'>, t = chosen(s, e)) =>
  (t.take === e.picks[s.id] ? e.speeds[s.id] : undefined) ?? t.speed

/** A take plays as its clips (the recording with long pauses cut out), on the export's frames; each clip carries the shots framed in it. */
export const clipsOf = (S: Scenes, s: Scene, e: Pick<Edit, 'picks' | 'speeds'>, t = chosen(s, e)): Clip[] => {
  const speed = speedOf(s, e, t)
  return t.clips.map(([a, b]) => {
    const [start, end] = onFrames(a, b, speed, S.source.fps)
    return {
      scene: s.id,
      take: t.take,
      start,
      end,
      speed,
      words: t.words,
      shots: t.shots.filter(p => p.end > a + 1e-3 && p.start < b - 1e-3)
    }
  })
}

export const editList = (S: Scenes, e: Pick<Edit, 'picks' | 'speeds'>) => S.scenes.flatMap(s => clipsOf(S, s, e))

export const auto = (scenes: Scene[]): Pick<Edit, 'picks' | 'speeds'> => ({
  picks: Object.fromEntries(scenes.map(s => [s.id, s.auto])),
  speeds: {}
})

/** Those of these sentences that are in no scene: not in its automatic take, whether the user has cut them out since or not, and
 *  not in the take in use, with what the user has added to it. */
export const unheard = <T extends { text: string }>(all: T[], S: Scenes, e: Pick<Edit, 'picks'>): T[] => {
  const takes = [auto(S.scenes), e].flatMap(by => S.scenes.map(s => chosen(s, by))) // their words are the script's, their text is as heard
  const plain = (said: { text: string }[]) => ` ${tokens(said.map(x => x.text).join(' ')).join(' ')} `
  const has = plain([...takes, ...takes.flatMap(t => t.words)])
  return all.filter(x => !has.includes(plain([x])))
}

/** The saved choices that still fit scenes.json; the others go back to automatic. */
export const choices = (S: Scenes, cut: Cut | null): Pick<Edit, 'picks' | 'speeds'> => {
  const { picks, speeds } = auto(S.scenes)
  for (const s of S.scenes) {
    const c = cut?.scenes.find(c => c.scene === s.id)
    const t = c && takesOf(s).find(t => t.take === c.take)
    const same = !!t && Math.abs(t.start - c.start) < 0.01 && Math.abs(t.end - c.end) < 0.01
    if (c?.by === 'user' && same) picks[s.id] = c.take
    if (c?.speed_by === 'user' && same && picks[s.id] === c.take && c.speed >= 1 && c.speed <= S.max_speed) speeds[s.id] = c.speed
  }
  return { picks, speeds }
}

export type Film = { S: Scenes, edit: Edit }

export const load = async (slug: string): Promise<Film> => {
  const [S, cut, color, sound, shots] = await Promise.all([
    api.scenes(slug),
    api.cut(slug),
    api.color(slug),
    api.sound(slug),
    api.shots(slug)
  ])
  return { S, edit: { ...choices(S, cut), color, sound, shots } }
}

// ---------- changes ----------

type Stretch = { start: number, end: number }
const EPS = 1e-3
const touch = (a: Stretch, b: Stretch) => a.start < b.end - EPS && b.start < a.end - EPS

/** The stretches without the time from a to b. */
const without = <T extends Stretch>(list: T[], a: number, b: number): T[] => {
  if (b <= a) return list
  return list
    .flatMap(c => [{ ...c, end: Math.min(c.end, a) }, { ...c, start: Math.max(c.start, b) }])
    .filter(c => c.end - c.start > EPS)
}

/** The edge that says from where to where a take plays, or -1 (take_of in shared/user_changes.py: it shares half of the shorter of the two, or more). */
const edgeOf = (e: Edit, t: SceneTake) =>
  e.shots.edges.findIndex(x => Math.min(t.end, x.end) - Math.max(t.start, x.start) >= Math.min(x.end - x.start, t.end - t.start) / 2)

const levelOf = (zoom: number): PlannedShot['level'] => {
  if (zoom < 1.15) return 'medium'
  if (zoom < 1.45) return 'close'
  return zoom < 1.8 ? 'tight' : 'ecu'
}

/** The edit with a change made. "undo" is the page's: it keeps the edits before. So is a "word" of the script's, which is none of the edit. */
export const apply = (e: Edit, S: Scenes, c: Exclude<SceneChange, { do: 'undo' }>): Edit => {
  const { shots } = e
  const own = (to: Partial<Shots>): Edit => ({ ...e, shots: { ...shots, ...to } })
  switch (c.do) {
    case 'take': {
      const { [c.scene]: _, ...speeds } = e.speeds
      return { ...e, picks: { ...e.picks, [c.scene]: c.take }, speeds }
    }
    case 'speed': return { ...e, speeds: { ...e.speeds, [c.scene]: Math.round(100 * c.speed) / 100 } } // as the server saves it
    case 'trim': {
      const t = chosen(S.scenes.find(s => s.id === c.scene)!, e)
      const i = edgeOf(e, t)
      const was = shots.edges[i] ?? { start: t.shots[0]?.start ?? t.start, end: t.shots.at(-1)?.end ?? t.end }
      const now = { start: c.start ?? was.start, end: c.end ?? was.end, words: [] }
      if (now.end - now.start < 0.5) return e // nothing to see of it: leaving it out is another change
      // time that it adds plays, whatever was left out there before
      const cuts = without(without(shots.cuts, now.start, was.start), was.end, now.end)
      return own({ edges: [...shots.edges.filter((_, k) => k !== i), now], cuts })
    }
    case 'pause': return own({
      keeps: [...shots.keeps, { start: c.start, end: c.end, words: [] }],
      cuts: without(shots.cuts, c.start, c.end)
    })
    case 'cut': return own({ cuts: [...shots.cuts, { start: c.start, end: c.end, note: '' }] })
    case 'back': return own({ cuts: without(shots.cuts, c.start, c.end) })
    case 'frame': {
      const [bw, bh] = windowOf(S.source, S.output)
      const kx = (S.eye_target[0] - 0.5) * bw
      const ky = (S.eye_target[1] - 0.5) * bh
      const at = (from: Crop, zoom: number): Crop => { // the eyes stay where they are (_calm in shared/user_changes.py)
        const d = 1 / from.zoom - 1 / zoom
        return { zoom, x: from.x + kx * d, y: from.y + ky * d }
      }
      const plays = S.scenes.flatMap(s => chosen(s, e).shots).filter(p => touch(p, c))
      const far = c.zoom_end
      const mine = (far ? plays.slice(0, 1) : plays).map((p): PlannedShot => ({
        start: far ? c.start : Math.max(p.start, c.start),
        end: far ? c.end : Math.min(p.end, c.end),
        cut: p.cut,
        level: levelOf(far ?? c.zoom),
        crop: at(p.crop, c.zoom),
        crop_end: far ? at(p.crop, far) : null,
        zoom_from: null,
        note: ''
      }))
      return own({ shots: [...shots.shots.filter(p => p.start < c.start - EPS || p.end > c.end + EPS), ...mine] })
    }
    case 'smoothness': return own({ smoothness: { ...shots.smoothness, ...c.values } })
    case 'color': return { ...e, color: { ...e.color, ...c.values } }
    case 'sound': return { ...e, sound: { ...e.sound, ...c.values } }
    case 'word': {
      if (!c.own) return e
      const others = (shots.spelled ?? []).filter(s => s.wrong !== c.wrong) // ??: a server from before it
      return own({ spelled: [...others, { wrong: c.wrong, right: c.right }] })
    }
  }
}

/** Leaves a scene out of the video, or brings back all that was left out of it. */
export const leave = (s: Scene, e: Edit): SceneChange => {
  const t = chosen(s, e)
  const out = !t.clips.length
  const all: Stretch[] = [t, ...(out ? e.shots.cuts.filter(c => touch(c, t)) : t.shots)]
  return { do: out ? 'back' : 'cut', start: Math.min(...all.map(x => x.start)), end: Math.max(...all.map(x => x.end)) }
}

/** Starts or ends a scene `by` seconds later (below 0: sooner); null: it cannot. As far as the server lets Claude go, too. */
export const nudge = (s: Scene, e: Edit, side: 'start' | 'end', by: number, duration: number): SceneChange | null => {
  const t = chosen(s, e)
  const first = t.shots[0]?.start
  const last = t.shots.at(-1)?.end
  if (first === undefined || last === undefined) return null
  const at = Math.round(100 * ((side === 'start' ? first : last) + by)) / 100
  const ok = side === 'start'
    ? at >= Math.max(0, t.start - 10) && at <= last - 1
    : at <= Math.min(duration, t.end + 10) && at >= first + 1
  return ok ? { do: 'trim', scene: s.id, [side]: at } : null
}

// ---------- saving ----------

export type Part = 'shots' | 'cut' | 'color' | 'sound'

/** Each part of an edit as text: to compare, and to go back to. */
export const snapshot = (e: Edit): Record<Part, string> => ({
  shots: JSON.stringify({ // the words are the server's
    ...e.shots,
    edges: e.shots.edges.map(x => ({ ...x, words: [] })),
    keeps: e.shots.keeps.map(x => ({ ...x, words: [] }))
  }),
  cut: JSON.stringify([Object.entries(e.picks).sort(), Object.entries(e.speeds).sort()]),
  color: JSON.stringify(e.color),
  sound: JSON.stringify({ ...e.sound, by: null })
})

/** Saves each part that is not as it was `saved`, by its own way in `send`, in the order there, and notes in `saved`
 *  how it is now. Shots that cannot be made go back: `refused` hears why, and how they were saved. The rest is still
 *  saved. Whatever else goes wrong is thrown. */
export const saveChanged = async (
  e: Edit,
  saved: Record<Part, string>,
  send: Record<Part, (e: Edit) => Promise<unknown>>,
  refused: (why: string, shots: Shots) => void
): Promise<void> => {
  const now = snapshot(e)
  for (const part of Object.keys(send) as Part[]) {
    if (now[part] === saved[part]) continue
    try {
      await send[part](e)
      saved[part] = now[part]
    }
    catch (wrong) {
      const { status, message } = wrong as ApiError
      if (part !== 'shots' || status !== 400) throw wrong
      refused(message, JSON.parse(saved.shots))
    }
  }
}

/** The scenes as they are `now`, while they are the ones `shown`. Others were worked out again since, in another window
 *  or by a command, and can have their takes numbered anew. Nothing more is saved by the old numbers then: `reopen`
 *  shows the new ones, and what this throws says so. */
export const stillShown = async (shown: Scenes, now: Scenes, reopen: () => Promise<void>): Promise<Scenes> => {
  if (now.generated_at === shown.generated_at) return now
  await reopen()
  throw new Error('The scenes were worked out again since you opened them. '
    + 'These are the new ones: look whether your last change is still there.')
}

export const cutBody = ({ picks, speeds }: Edit): CutSave => ({ picks, speeds })

/** The sound is by auto when it is the proposal as it is, which a new analysis may replace. */
export const soundBody = ({ sound }: Edit, proposal: Sound): Sound => {
  const { by: _, ...values } = sound
  return { ...sound, by: Object.entries(values).every(([k, v]) => v === proposal[k as keyof typeof values]) ? 'auto' : 'user' }
}
