import { expect, test, vi } from 'vitest'
import cutFile from '../../../../tests/server/fixtures/api/cut.json'
import scenesFile from '../../../../tests/server/fixtures/api/scenes.json'
import colorFile from '../../../../tests/server/fixtures/api/color.json'
import { length, placeAt, Player, type Clip } from '../../preview/player'
import { cropAt } from '../../preview/zoom'
import { ApiError } from '../../api'
import type { Cut, PlannedShot, Scenes, SceneTake, Shots } from '../../types'
import {
  apply, auto, choices, chosen, clipsOf, editList, leave, nudge, saveChanged, snapshot, soundBody, speedOf, stillShown, unheard,
  type Edit, type Part
} from './edit'

const S = scenesFile as unknown as Scenes
const clean = cutFile as unknown as Cut

const none: Shots = {
  schema_version: '3.0',
  cuts: [],
  shots: [],
  edges: [],
  keeps: [],
  smoothness: { closeups: 1, zooms: 1, pauses: 0 },
  spelled: []
}

const edit = (more: Partial<Shots> = {}): Edit => ({
  ...auto(S.scenes),
  color: { ...colorFile },
  sound: { ...S.sound },
  shots: { ...none, ...more }
})

/** The saved cut with its first scene changed. */
const cutWith = (c: Partial<Cut['scenes'][0]>): Cut => ({
  ...clean,
  scenes: clean.scenes.map((s, i) => (i ? { ...s, by: 'auto', speed_by: 'auto' } : { ...s, ...c }))
})

const one = S.scenes[0]
const other = [...one.takes, ...one.excluded].find(t => t.take !== one.auto)!
const plays = chosen(one, edit())
const mine = { take: other.take, start: other.start, end: other.end, by: 'user', speed: other.speed, speed_by: 'auto' } as const

test('on opening: the saved choices that still fit, the others back to automatic', () => {
  expect(choices(S, null)).toEqual(auto(S.scenes))
  expect(choices(S, cutWith(mine))).toMatchObject({ picks: { [one.id]: other.take }, speeds: {} })
  expect(choices(S, cutWith({ ...mine, speed: 1.1, speed_by: 'user' }))).toMatchObject({ speeds: { [one.id]: 1.1 } })
  expect(choices(S, cutWith({ ...mine, start: other.start + 1 }))).toEqual(auto(S.scenes)) // its take changed
  expect(choices(S, cutWith({ ...mine, speed: S.max_speed + 0.1, speed_by: 'user' })))
    .toMatchObject({ picks: { [one.id]: other.take }, speeds: {} })
})

test('a scene starts and ends elsewhere: one edge for its take, and what it adds is no longer left out', () => {
  const first = plays.shots[0].start
  const last = plays.shots.at(-1)!.end
  const a = apply(edit({ cuts: [{ start: last + 0.1, end: last + 2, note: '' }] }), S, { do: 'trim', scene: one.id, end: last + 0.5 })
  expect(a.shots.edges).toEqual([{ start: first, end: last + 0.5, words: [] }])
  expect(a.shots.cuts).toEqual([{ start: last + 0.5, end: last + 2, note: '' }])
  const b = apply(a, S, { do: 'trim', scene: one.id, start: first + 0.3 })
  expect(b.shots.edges).toEqual([{ start: first + 0.3, end: last + 0.5, words: [] }])
  expect(apply(b, S, { do: 'trim', scene: one.id, end: first })).toBe(b) // nothing would be left
  const next = apply(b, S, { do: 'trim', scene: S.scenes[1].id, start: S.scenes[1].takes[0].start - 0.2 })
  expect(next.shots.edges.length).toBe(2)
})

test('what is left out comes back, all of it or a part', () => {
  const e = apply(edit(), S, { do: 'cut', start: 10, end: 20 })
  expect(apply(e, S, { do: 'back', start: 12, end: 13 }).shots.cuts)
    .toEqual([{ start: 10, end: 12, note: '' }, { start: 13, end: 20, note: '' }])
  expect(apply(e, S, { do: 'back', start: 0, end: 30 }).shots.cuts).toEqual([])
  expect(apply(e, S, { do: 'pause', start: 19, end: 21 }).shots)
    .toMatchObject({ cuts: [{ start: 10, end: 19 }], keeps: [{ start: 19, end: 21 }] })
  const out = leave(one, edit())
  const gone = apply(edit(), S, out as never)
  const empty = { ...one, takes: one.takes.map(t => (t === plays ? { ...t, clips: [], shots: [] } : t)) }
  expect(out).toMatchObject({ do: 'cut' })
  expect(gone.shots.cuts[0].start <= plays.start && gone.shots.cuts[0].end >= plays.end).toBe(true)
  expect(apply(gone, S, leave(empty, gone) as never).shots.cuts).toEqual([])
})

test('what the analysis left out is in no scene: what the user cut out since, chose or added is not among it', () => {
  const scene = S.scenes[2]
  const [once, mine] = scene.takes // alike: "without a single clock", "without any clock"
  const saying = (words: (t: SceneTake) => SceneTake['words']) => ({
    ...S,
    scenes: S.scenes.map(s => ({ ...s, takes: s.takes.map(t => ({ ...t, words: words(t) })) }))
  })
  const cut = saying(() => [])
  const longer = saying(t => (t === mine ? [...t.words, ...once.words] : t.words))
  const left = (of: Scenes, take = scene.auto) =>
    unheard([once, mine], of, { picks: { ...edit().picks, [scene.id]: take } }).map(t => t.take)
  expect([scene.auto, left(S), left(cut)]).toEqual([mine.take, [once.take], [once.take]])
  expect([left(S, once.take), left(cut, once.take), left(longer)]).toEqual([[], [], []])
})

test('a caption word: the script\'s is none of the edit, one that was only heard is a spelling of the user\'s own', () => {
  expect(apply(edit(), S, { do: 'word', wrong: 'Asmulia', right: 'Asmallia' })).toEqual(edit())
  const e = apply(edit(), S, { do: 'word', wrong: 'eyes lop', right: 'AI slop', own: true })
  expect(e.shots.spelled).toEqual([{ wrong: 'eyes lop', right: 'AI slop' }])
  expect(snapshot(e).shots).not.toBe(snapshot(edit()).shots) // so it is saved with the shots, and taken back with them
  expect(apply(e, S, { do: 'word', wrong: 'eyes lop', right: 'A.I. slop', own: true }).shots.spelled)
    .toEqual([{ wrong: 'eyes lop', right: 'A.I. slop' }]) // said again: the last one
  const { spelled: _, ...old } = none // a server from before it knows no such thing
  expect(apply({ ...edit(), shots: old as Shots }, S, { do: 'word', wrong: 'a', right: 'b', own: true }).shots.spelled)
    .toEqual([{ wrong: 'a', right: 'b' }])
})

test('a speed is the chosen take\'s, and another take has its own; one step sooner or later stays within reach', () => {
  const e = apply(edit(), S, { do: 'speed', scene: one.id, speed: 1.1 })
  expect(speedOf(one, e)).toBe(1.1)
  expect(apply(e, S, { do: 'take', scene: one.id, take: other.take })).toMatchObject({ picks: { [one.id]: other.take }, speeds: {} })
  expect(apply(e, S, { do: 'speed', scene: one.id, speed: 1.128 }).speeds).toEqual({ [one.id]: 1.13 }) // as the export has it
  const last = plays.shots.at(-1)!.end
  expect(nudge(one, e, 'end', 0.25, 1e4)).toEqual({ do: 'trim', scene: one.id, end: Math.round((last + 0.25) * 100) / 100 })
  expect(nudge(one, e, 'end', 0.25, last)).toBe(null) // the recording ends there
  expect(nudge(one, e, 'start', 1e3, 1e4)).toBe(null)
})

test('how close the picture is: a shot of the user\'s for each that plays there, the eyes where they were', () => {
  const [p, q] = S.scenes.flatMap(s => chosen(s, edit()).shots)
  const eyes = (c: PlannedShot['crop'], i: 0 | 1) => (i ? c.y : c.x) + (S.eye_target[i] - 0.5) / c.zoom
  const e = apply(edit(), S, { do: 'frame', start: p.start, end: q.end, zoom: 1.5 })
  expect(e.shots.shots.map(x => [x.start, x.end, x.crop.zoom, x.level]))
    .toEqual([[p.start, p.end, 1.5, 'tight'], [q.start, q.end, 1.5, 'tight']])
  for (const i of [0, 1] as const) expect(eyes(e.shots.shots[0].crop, i)).toBeCloseTo(eyes(p.crop, i), 6) // a 9:16 recording shows whole at zoom 1
  const slow = apply(e, S, { do: 'frame', start: p.start, end: q.end, zoom: 1, zoom_end: 1.3 })
  expect(slow.shots.shots).toMatchObject([{ start: p.start, end: q.end, crop: { zoom: 1 }, crop_end: { zoom: 1.3 } }]) // in place of the two before
})

test('what is sent', () => {
  const e = edit()
  const was = snapshot(e)
  expect(snapshot({ ...e, sound: { ...e.sound, by: 'user' } })).toEqual(was) // whose it is, is worked out when it is saved
  expect(snapshot(apply(e, S, { do: 'smoothness', values: { zooms: 0 } })).shots).not.toBe(was.shots)
  expect(soundBody({ ...e, sound: { ...e.sound, by: 'user' } }, S.sound).by).toBe('auto') // the proposal as it is
  expect(soundBody(apply(e, S, { do: 'sound', values: { ratio: 9 } }), S.sound)).toEqual({ ...S.sound, ratio: 9, by: 'user' })
})

test('only what changed is saved; shots that cannot be made go back, and the rest is still saved', async () => {
  const sent: Part[] = []
  const back: [string, Shots][] = []
  let says: Partial<Record<Part, number>> = {} // what the server answers, where it does not save
  const sends = (part: Part) => async () => {
    sent.push(part)
    if (says[part]) throw new ApiError(says[part], { code: '', error: `No ${part}.` })
  }
  const send = { shots: sends('shots'), cut: sends('cut'), color: sends('color'), sound: sends('sound') }
  const saved = snapshot(edit())
  /** The parts that were sent. */
  const save = async (e: Edit) => {
    sent.length = 0
    await saveChanged(e, saved, send, (why, shots) => back.push([why, shots]))
    return sent
  }
  /** An edit that has other values in each part. */
  const made = (n: number): Edit => ({
    ...edit({ cuts: [{ start: n, end: n + 1, note: '' }] }),
    speeds: { [one.id]: 1 + n / 10 },
    color: { ...colorFile, contrast: n },
    sound: { ...S.sound, ratio: n }
  })

  expect(await save(edit())).toEqual([])
  expect(await save(made(1))).toEqual(['shots', 'cut', 'color', 'sound'])
  expect(await save({ ...made(1), color: made(2).color })).toEqual(['color'])
  says = { shots: 400 }
  expect(await save(made(3))).toEqual(['shots', 'cut', 'color', 'sound'])
  expect(back).toEqual([['No shots.', made(1).shots]])
  expect(saved).toEqual({ ...snapshot(made(3)), shots: snapshot(made(1)).shots })
  says = { shots: 507 } // no room: they can be made, so they stay, and go with the next change
  await expect(save(made(4))).rejects.toThrow('No shots.')
  expect([sent, back.length]).toEqual([['shots'], 1])
  says = { cut: 400 }
  await expect(save(made(4))).rejects.toThrow('No cut.')
  expect([sent, back.length]).toEqual([['shots', 'cut'], 1])
  says = {}
  expect(await save(made(4))).toEqual(['cut', 'color', 'sound']) // the shots are saved already
})

test('scenes that were worked out again since: the page shows those, and says so', async () => {
  let opened = 0
  const mine = { ...S, scenes: [] }
  const others = { ...S, generated_at: '2030-01-01T00:00:00+00:00' }
  const open = async () => {
    opened += 1
  }
  expect(await stillShown(S, mine, open)).toBe(mine) // the same analysis, with what the user cut in it
  expect(opened).toBe(0)
  await expect(stillShown(S, others, open)).rejects.toThrow('worked out again')
  expect(opened).toBe(1)
  const silent = async () => {
    throw new Error('No answer.')
  }
  await expect(stillShown(S, others, silent)).rejects.toThrow('No answer.') // they do not show yet, so it says that
})

test('the clips that play', () => {
  const e = { ...edit(), speeds: { [one.id]: 1.1 } }
  expect(speedOf(one, e)).toBe(1.1)
  expect(speedOf(one, e, other)).toBe(other.speed) // the user's speed is the chosen take's
  expect(editList(S, e).filter(c => c.scene === one.id).every(c => c.speed === 1.1 && c.shots.length > 0)).toBe(true)
  const t = {
    ...other,
    clips: [[0, 2], [3, 5]] as [number, number][],
    shots: [{ ...other.shots[0], start: 0, end: 2 }, { ...other.shots[0], start: 3, end: 5 }]
  }
  expect(clipsOf(S, one, e, t).map(c => c.shots.map(p => p.start))).toEqual([[0], [3]])
})

test('another speed applies at once, and the video plays on', () => {
  vi.stubGlobal('cancelAnimationFrame', () => {})
  const videos = [0, 1].map(() => ({
    style: {},
    currentTime: 0,
    pause() {},
    addEventListener() {}
  })) as unknown as [HTMLVideoElement, HTMLVideoElement]
  const player = new Player(videos, [1, 1], { paint() {}, prime: async () => {}, fail() {} })
  const at = (speed: number) => editList(S, { ...edit(), speeds: { [one.id]: speed } })
  player.queue = at(1)
  player.playing = true
  player.update(at(1.13)) // whose clips end up to a frame sooner or later
  expect([player.playing, videos[0].playbackRate]).toEqual([true, 1.13])
})

test('the zoom, as shared.zoom_at has it', () => {
  const shot = { start: 10, end: 14, crop: { zoom: 1, x: 0.5, y: 0.46 }, crop_end: { zoom: 1.3, x: 0.52, y: 0.4 }, zoom_from: 11 }
  const said: [number, number, number, number][] = [ // from Python
    [10.5, 1.0, 0.5, 0.46],
    [12.5, 1.0612244897959184, 0.505, 0.445],
    [13.4, 1.173285198555957, 0.5128, 0.42160000000000003]
  ]
  for (const [t, zoom, x, y] of said) {
    const c = cropAt(shot, t)
    expect(c.zoom).toBeCloseTo(zoom, 9)
    expect(c.x).toBeCloseTo(x, 9)
    expect(c.y).toBeCloseTo(y, 9)
  }
  expect(cropAt({ ...shot, crop_end: null }, 12)).toBe(shot.crop)
})

test('a second of the video: at a cut it is the start of what comes after, however the sums round', () => {
  const list = Array.from({ length: 40 }, (_, i) => ({
    scene: '',
    take: '',
    start: i * 3.1,
    end: i * 3.1 + 0.7 + i / 30,
    speed: 1.13,
    words: [],
    shots: []
  }) as Clip)
  list.forEach((_, i) => expect(placeAt(list, length(list.slice(0, i)))).toEqual([i, expect.closeTo(0, 5)]))
})
