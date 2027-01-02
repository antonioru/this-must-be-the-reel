// The creative review without React: the edit's entries and what was removed, as cards, and what a decision does to them.
import { isArticle } from '../../preview/overlays.ts' // with its ending: a check runs this file in node as it is
import type {
  Ask, Check, Creative, CreativeChange, CreativeSave, Icon, Item, LibraryFile, Line, Meme, Overlay, Refused, SoundEffect, Text, Wanted
} from '../../types'

/** An entry with the server's key, which names its frame, and the page's own number, which stays the same whatever changes in it. */
export type Own<T> = Item<T> & { id: number }

export type Doc = {
  overlays: Own<Overlay>[]
  effects: Own<SoundEffect>[]
  removed: { overlays: Own<Overlay>[], effects: Own<SoundEffect>[] }
}

export type State = 'todo' | 'kept' | 'removed'

/** A thing on screen with the sounds that go with it, or a sound of its own. */
export type Card = {
  id: number // its overlay's, or its only sound's
  overlay: Own<Overlay> | null
  sounds: Own<SoundEffect>[] // `gone`: those of them that were removed by themselves
  gone: Set<number>
  start: number | null // seconds of the reel; null: not in it, or not known
  end: number | null
  state: State // todo: something of it is not decided
  leftOut: string | null
  refused: string | null // by the check: the export would stop on it
  note: string
}

export const nameOf = (e: Overlay | SoundEffect): string => ('text' in e ? e.text : e.asset)
/** What is in the edit: without what was removed. */
export const inEdit = (d: Doc) => [...d.overlays, ...d.effects]
const both = (d: Doc) => [...d.overlays, ...d.removed.overlays]
const all = (d: Doc) => [...both(d), ...d.effects, ...d.removed.effects]

// ---------- from the server and back ----------

let ids = 0
const own = <T>(items: Item<T>[], was: Own<T>[] = []): Own<T>[] => items.map((x, i) => ({ ...x, id: was[i]?.id ?? ++ids }))

/** The server's answer. `sent`: what it answers to, whose numbers its entries keep: they come back in the same order. */
export const open = (c: Creative, sent?: Doc): Doc => ({
  overlays: own(c.overlays, sent?.overlays),
  effects: own(c.effects, sent?.effects),
  removed: { overlays: own(c.removed.overlays, sent?.removed.overlays), effects: own(c.removed.effects, sent?.removed.effects) }
})

const entries = <T>(l: Own<T>[]) => l.map(x => x.entry)

export const body = (d: Doc, rev: string): CreativeSave => ({
  rev,
  overlays: entries(d.overlays),
  effects: entries(d.effects),
  removed: { overlays: entries(d.removed.overlays), effects: entries(d.removed.effects) }
})

export const same = (a: Doc, b: Doc) => a === b || JSON.stringify(body(a, '')) === JSON.stringify(body(b, ''))

const mapped = (d: Doc, f: <T extends Overlay | SoundEffect>(x: Own<T>) => Own<T>): Doc => ({
  overlays: d.overlays.map(f),
  effects: d.effects.map(f),
  removed: { overlays: d.removed.overlays.map(f), effects: d.removed.effects.map(f) }
})

/** What was decided while a save was on its way, with the keys that its answer gave to the entries that are as they were sent. */
export const rekeyed = (now: Doc, sent: Doc, answer: Doc): Doc => {
  const was = new Map(all(sent).map(x => [x.id, x.entry]))
  const is = new Map(all(answer).map(x => [x.id, x.key]))
  return mapped(now, x => (was.get(x.id) === x.entry && is.get(x.id) !== x.key ? { ...x, key: is.get(x.id)! } : x))
}

// ---------- which overlay a sound goes with ----------

/** By the sound's number. A sound counts the overlays of its name, those of the edit first, then the removed ones: so that a sound
 *  that was removed with its picture is still found with it the next time the page opens. */
const goesWith = (d: Doc): Map<number, number> => {
  const out = new Map<number, number>()
  for (const s of [...d.effects, ...d.removed.effects]) {
    const o = s.entry.overlay === null ? undefined : both(d).filter(o => nameOf(o.entry) === s.entry.overlay)[s.entry.nth - 1]
    if (o) out.set(s.id, o.id)
  }
  return out
}

/** Moves the count of every sound so that it still means the overlay in `on`, whatever has come or gone before that. */
const pointed = (d: Doc, on: Map<number, number>): Doc => {
  const list = both(d)

  const move = (s: Own<SoundEffect>): Own<SoundEffect> => {
    const o = list.find(o => o.id === on.get(s.id))
    if (!o) return s
    const nth = 1 + list.filter(x => nameOf(x.entry) === nameOf(o.entry)).indexOf(o)
    return nth === s.entry.nth ? s : { ...s, entry: { ...s.entry, nth } }
  }

  return { ...d, effects: d.effects.map(move), removed: { ...d.removed, effects: d.removed.effects.map(move) } }
}

// ---------- the moments ----------

export const tokens = (s: string) => s
  .toLowerCase()
  .replace(/[’‘`]/g, '\'')
  .split(/[\s\-–—/]+/)
  .map(w => w.replace(/[^\p{L}\p{N}]/gu, ''))
  .filter(Boolean)

/** Every time the reel says these words one after the other: the line, and about when. The count is the render's. */
export const said = (lines: Line[], words: string): { line: number, at: number }[] => {
  const want = tokens(words)

  const has = lines.flatMap((l, line) => {
    const t = tokens(l.text)
    return t.map((w, i) => ({ w, line, at: l.start + ((l.end - l.start) * i) / t.length })) // ponytail: as if every word took as long
  })

  return want.length ? has.filter((_, i) => want.every((w, k) => has[i + k]?.w === w)).map(({ line, at }) => ({ line, at })) : []
}

/** The cards, in the reel's order; those without a time last. `d`: as decided, also since the last `check`. */
export const cards = (d: Doc, check: Check | null): Card[] => {
  const on = goesWith(d)
  const live = new Set(inEdit(d).map(x => x.id))
  const shown = new Map([...(check?.overlays ?? []), ...(check?.sounds ?? [])].map(x => [x.key, x]))

  const card = (overlay: Own<Overlay> | null, sounds: Own<SoundEffect>[]): Card => {
    const main = overlay ?? sounds[0]
    const parts = [main, ...(overlay ? sounds : [])]
    const here = live.has(main.id)
    const keys = new Set(parts.map(x => x.key))
    const time = shown.get(main.key)
    const words = main.entry.words
    const stands = parts.some(x => live.has(x.id) && x.entry.by === 'auto') ? 'todo' : 'kept'
    // the check says nothing of what was removed
    const about = !time && !here && words ? said(check?.lines ?? [], words)[main.entry.nth - 1]?.at ?? null : null
    return {
      id: main.id,
      overlay,
      sounds,
      gone: new Set(here ? sounds.filter(s => !live.has(s.id)).map(s => s.id) : []),
      start: time?.start ?? about,
      end: time?.end ?? about,
      state: here ? stands : 'removed',
      leftOut: here ? check?.left_out.find(x => x.key === main.key)?.why ?? null : null,
      refused: here ? check?.refused.find(x => keys.has(x.key))?.error ?? null : null,
      note: main.entry.note
    }
  }

  const sounds = [...d.effects, ...d.removed.effects]
  const withOne = both(d).map(o => card(o, sounds.filter(s => on.get(s.id) === o.id && (live.has(o.id) || !live.has(s.id)))))
  const placed = new Set(withOne.flatMap(c => c.sounds.map(s => s.id)))
  return [...withOne, ...sounds.filter(s => !placed.has(s.id)).map(s => card(null, [s]))]
    .sort((a, b) => (a.start ?? Infinity) - (b.start ?? Infinity) || 0) // Infinity − Infinity is no number
}

// ---------- what the user does; each gives a new Doc ----------

const mine = <T extends Overlay | SoundEffect>(x: Own<T>): Own<T> =>
  (x.entry.by === 'user' ? x : { ...x, entry: { ...x.entry, by: 'user' } })

const partsOf = (c: Card) =>
  new Set([c.overlay?.id, ...c.sounds.filter(s => !c.gone.has(s.id)).map(s => s.id)].filter(x => x !== undefined))

/** The card, or only that sound of it. */
export const keep = (d: Doc, card: Card, sound?: number): Doc => {
  const which = sound === undefined ? partsOf(card) : new Set([sound])
  return mapped(d, x => (which.has(x.id) ? mine(x) : x))
}

export const remove = (d: Doc, card: Card, sound?: number): Doc => { // its sounds go too
  const which = sound === undefined ? partsOf(card) : new Set([sound])
  const goes = (x: { id: number }) => which.has(x.id)
  const stays = (x: { id: number }) => !which.has(x.id)
  return pointed({
    overlays: d.overlays.filter(stays),
    effects: d.effects.filter(stays),
    removed: {
      overlays: [...d.removed.overlays, ...d.overlays.filter(goes)],
      effects: [...d.removed.effects, ...d.effects.filter(goes)]
    }
  }, goesWith(d))
}

/** Comes back as kept, with its sounds. They are drawn in the order of the list, so it goes before the first one that starts later. */
export const putBack = (d: Doc, card: Card, deck: Card[], sound?: number): Doc => {
  const which = sound === undefined ? partsOf(card) : new Set([sound])
  const back = (x: { id: number }) => which.has(x.id)
  const out = (x: { id: number }) => !which.has(x.id)
  return pointed({
    overlays: placed(d.overlays, d.removed.overlays.filter(back).map(mine), card.start, deck),
    effects: [...d.effects, ...d.removed.effects.filter(back).map(mine)],
    removed: { overlays: d.removed.overlays.filter(out), effects: d.removed.effects.filter(out) }
  }, goesWith(d))
}

const placed = (list: Own<Overlay>[], more: Own<Overlay>[], start: number | null, deck: Card[]): Own<Overlay>[] => {
  const later = new Set(start === null ? [] : deck.filter(c => c.start !== null && c.start > start).map(c => c.id))
  const i = list.findIndex(o => later.has(o.id))
  return i < 0 ? [...list, ...more] : [...list.slice(0, i), ...more, ...list.slice(i)]
}

/** Changing something keeps it. Its key stays the old one until the server gives it another. */
export const change = (d: Doc, id: number, patch: Partial<Icon> | Partial<Text> | Partial<Meme> | Partial<SoundEffect>): Doc =>
  mapped(d, x => (x.id === id ? { ...x, entry: { ...x.entry, ...patch, by: 'user' } } : x))

export const add = (d: Doc, entry: Overlay | SoundEffect, start: number | null, deck: Card[]): { doc: Doc, id: number } => {
  const id = ++ids
  if (!('type' in entry)) return { id, doc: { ...d, effects: [...d.effects, { key: '', entry, id }] } }
  return { id, doc: pointed({ ...d, overlays: placed(d.overlays, [{ key: '', entry, id }], start, deck) }, goesWith(d)) }
}

/** Back to `before`; but what was added since goes to the removed ones, as nothing that was saved may vanish. */
export const undone = (now: Doc, before: Doc): Doc => {
  const had = new Set(all(before).map(x => x.id))
  const since = <T>(l: Own<T>[]) => l.filter(x => !had.has(x.id))
  const overlays = [...since(now.overlays), ...since(now.removed.overlays)]
  const effects = [...since(now.effects), ...since(now.removed.effects)]
  return pointed({
    ...before,
    removed: {
      overlays: [...before.removed.overlays, ...overlays],
      effects: [...before.removed.effects, ...effects]
    }
  }, new Map([...goesWith(now), ...goesWith(before)]))
}

// ---------- a save that was refused ----------

const plain = (e: object) => JSON.stringify({ ...e, by: '', note: '' })

/** What the check looks at: the entries in the edit that are not in it as saved. */
export const fresh = (d: Doc, saved: Doc): Set<number> => {
  const was = new Map(inEdit(saved).map(x => [x.id, plain(x.entry)]))
  return new Set(inEdit(d).filter(x => was.get(x.id) !== plain(x.entry)).map(x => x.id))
}

/** The entries that the server refused, by number. One of a wrong format has no key, and a changed one has a key that the page does not
 *  know: those are found by their names among the changed ones. `old`: one that was there before, which stops every change until it is removed. */
export const blamed = (sent: Doc, saved: Doc, refused: Refused[]): { id: number, error: string, old: boolean }[] => {
  const now = fresh(sent, saved)
  const here = inEdit(sent)
  return refused.flatMap((r) => {
    const old = here.filter(x => r.key && x.key === r.key && !now.has(x.id))
    return (old.length ? old : here.filter(x => now.has(x.id) && nameOf(x.entry) === r.name))
      .map(x => ({ id: x.id, error: r.error, old: old.length > 0 }))
  })
}

/** Those entries as they were when last saved, where they were; what was never saved goes. */
export const takeBack = (d: Doc, saved: Doc, which: Set<number>): Doc => {
  const back = <T>(now: Own<T>[], was: Own<T>[]) => now.flatMap(x => (which.has(x.id) ? was.filter(w => w.id === x.id) : [x]))

  const more = <T>(live: Own<T>[], now: Own<T>[], was: Own<T>[]) =>
    [...now, ...was.filter(w => which.has(w.id) && live.some(x => x.id === w.id))]

  const on = goesWith(d)
  const before = goesWith(saved)
  for (const id of which) {
    if (before.has(id)) on.set(id, before.get(id)!)
    else on.delete(id)
  }
  return pointed({
    overlays: back(d.overlays, saved.overlays),
    effects: back(d.effects, saved.effects),
    removed: {
      overlays: more(d.overlays, d.removed.overlays, saved.removed.overlays),
      effects: more(d.effects, d.removed.effects, saved.removed.effects)
    }
  }, on)
}

/** What a refusal leaves of `now`: what it names goes back to what is saved (`which`), and the rest stays. When it
 *  names one that was there before, or none, all that was sent goes back. `why`: what the user reads. */
export const refusal = (
  now: Doc,
  sent: Doc,
  saved: Doc,
  entries: Refused[],
  message: string
): { doc: Doc, which: Set<number>, why: string } => {
  const changed = fresh(sent, saved)
  const found = blamed(sent, saved, entries)
  const old = found.find(f => f.old)
  const which = old || !found.length ? changed : new Set(found.map(f => f.id))
  const doc = takeBack(now, saved, which)
  const name = (id: number) => title(all(sent).find(x => x.id === id)!.entry)
  const stuck = !which.size || (old && fresh(doc, saved).size > 0) // what is left could not be saved either
  return {
    doc: stuck ? saved : doc,
    which,
    why: old ? `“${name(old.id)}” does not work any more. Remove it first.` : found[0]?.error ?? message
  }
}

// ---------- the words for them, and an entry made by hand ----------

const NAMES = ['OpenAI', 'ChatGPT', 'GPT', 'AI', 'YouTube', 'TikTok', 'LinkedIn', 'WhatsApp', 'GitHub', 'iPhone', 'CEO', 'TV', 'USA']

/** overlays/robot-sad.svg: Robot sad. */
export const title = (e: Overlay | SoundEffect): string => {
  if ('text' in e) return e.text
  const s = e.asset
    .replace(/^.*\/|\.\w+$/g, '')
    .replace(/^(scene|sfx|article)[-_]|[-_]+/g, (_, own) => (own ? '' : ' '))
    .trim()
  return s ? (s[0].toUpperCase() + s.slice(1)).replace(/\w+/g, w => NAMES.find(n => n.toLowerCase() === w.toLowerCase()) ?? w) : e.asset
}

/** Claude's note on it, without the files that it speaks of: "'inside OpenAI': its real logo (library/logos/openai.svg) on a card, make/logos.py." */
export const say = (note: string): string => note
  .replace(/ \([^()]*(\w\/|\.(py|json))[^()]*\)/g, '')
  .split(/(?<=[.;]) /)
  .map(s => s.replace(/, [\w/-]*(\w\/|\.py).*/, '.'))
  .filter(s => !/\w\/|\.(py|json)\b|listened to|^Made\.$/.test(s))
  .join(' ')
  .replace(/;$/, '.')

/** What people call it. `made`: the pictures that a run made itself. */
export const kindOf = (e: Overlay | SoundEffect, made: Set<string>): string => {
  if (!('type' in e)) return 'Sound'
  if (e.type === 'icon') return 'Icon'
  if (isArticle(e)) return 'Article'
  if (e.type === 'meme') return made.has(e.asset) || /\/scene[-_]/.test(e.asset) ? 'Animation' : 'Meme'
  return /^[\p{Extended_Pictographic}\p{Emoji_Component}\s]+$/u.test(e.text) ? 'Emoji' : 'Text'
}

/** Where the edit finds a file that the user added to the library: the check brings it there, a picture of another kind as a PNG. */
export const assetOf = ({ kind, file }: LibraryFile): string => {
  const [, name, ext] = /^(.*?)(\.\w+)?$/.exec(file)!
  const as = kind === 'logos' ? /^\.(svg|png)$/i : /^\.(svg|png|gif)$/i
  return kind === 'sfx' ? `sfx/${file}` : `overlays/${name}${as.test(ext ?? '') ? ext : '.png'}`
}

/** Which folder of the library a file that Claude asked for goes into. */
export const homeOf = ({ entry }: Wanted): LibraryFile['kind'] => {
  if (!('type' in entry)) return 'sfx'
  return entry.type === 'icon' ? 'logos' : 'memes'
}

/** Something that a run asked for, and what becomes of it once the user gives the file, where its words are said: a logo floats by the head, a
 *  sound is heard, any other picture takes the upper half. The server fills in the rest of the entry. */
export const wantedOf = ({ kind, name, why, words }: Ask): Wanted => {
  const when = { words, nth: 1, by: 'user', note: why }
  const picture = kind === 'logo' ? { type: 'icon', position: 'tracking' } : { type: 'meme', layout: 'top-half' }
  return { do: 'picture', name, search: name, entry: kind === 'sound' ? when : { ...picture, ...when } } as Wanted
}

/** The changes that put in a file that the user gave. An icon comes in with a sound, as the others do. */
export const putIn = ({ entry, sound }: Wanted, asset: string, { overlays, effects }: Doc): CreativeChange[] => {
  const like = effects.find(s => overlays.some(({ entry: o }) => o.type === 'icon' && o.asset === s.entry.overlay))
  const its = sound ?? ('type' in entry && entry.type === 'icon' ? like?.entry : undefined)
  const file = { do: 'add', entry: { ...entry, asset } } as CreativeChange
  return its ? [file, { do: 'add', entry: { ...its, overlay: asset, nth: 1, by: 'user' } }] : [file]
}

/** The links in what the user pastes: one in each line, or among other words. */
export const linksIn = (text: string): string[] => {
  const clean = (l: string): string => (/[.,;:!?\]]$/.test(l) || (l.endsWith(')') && l.split(')').length > l.split('(').length)
    ? clean(l.slice(0, -1))
    : l)

  return (text.match(/(https?:\/\/|www\.)[^\s<>"']+/gi) ?? [])
    .map(l => clean(l).replace(/^www\./i, 'https://www.').replace(/^https?/i, s => s.toLowerCase()))
    .filter(l => URL.canParse(l) && new URL(l).hostname.includes('.'))
}

/** One change of something that is there. `id`: the card's own, or that of one of its sounds. */
const decided = (
  d: Doc,
  c: Exclude<CreativeChange, { do: 'undo' | 'picture' | 'add' }>,
  id: number,
  card: Card,
  deck: Card[]
): Doc => {
  const sound = id === card.id ? undefined : id
  switch (c.do) {
    case 'change': return change(d, id, c.entry)
    case 'remove': return remove(d, card, sound)
    case 'keep': return keep(d, card, sound)
    case 'back': return putBack(d, card, deck, sound)
  }
}

/** What Claude changed, made in the edit. "undo" is the page's: it keeps the edits before. */
export const made = (d: Doc, check: Check | null, changes: Exclude<CreativeChange, { do: 'undo' | 'picture' }>[]): Doc => {
  // what the change before put on the picture: the sound after it, on its name, is its own, not an older one's of that name
  let last: Own<Overlay> | undefined
  for (const c of changes) {
    const deck = cards(d, check)
    if (c.do === 'add') {
      const now = add(d, c.entry, (c.entry.words && said(check?.lines ?? [], c.entry.words)[c.entry.nth - 1]?.at) || null, deck)
      d = !('type' in c.entry) && last && c.entry.overlay === nameOf(last.entry) ? pointed(now.doc, new Map([[now.id, last.id]])) : now.doc
      last = 'type' in c.entry ? d.overlays.find(o => o.id === now.id) : undefined
      continue
    }
    last = undefined
    const x = all(d).find(x => x.key === c.key)
    const card = deck.find(k => k.id === x?.id || k.sounds.some(s => s.id === x?.id))
    if (x && card) d = decided(d, c, x.id, card, deck)
  }
  return d
}
