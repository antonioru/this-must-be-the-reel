import { expect, test } from 'vitest'
import file from '../../../../tests/server/fixtures/api/creative.json'
import type { Check, Creative, Icon, Overlay, SoundEffect, Wanted } from '../../types'
import {
  add, assetOf, blamed, body, cards, change, fresh, homeOf, keep, kindOf, linksIn, made, nameOf, open, putBack, putIn,
  refusal, rekeyed, remove, said, same, say, takeBack, title, undone, wantedOf, type Doc
} from './doc'
import { undrawn } from './laid'

const C = file as unknown as Creative
const check = C.check!
const hello = (words: string): Overlay => ({ ...C.overlays[1].entry, text: 'Hello', words, by: 'user' }) as Overlay
const at = (d: Doc, name: string, k: Check | null = check) => cards(d, k).find(c => nameOf((c.overlay ?? c.sounds[0]).entry) === name)!
const sounds = (l: { entry: SoundEffect }[]) => l.map(({ entry: e }) => `${e.asset} ${e.overlay} ${e.nth}`)

test('the cards: the reel\'s order, without a time last; a sound with its picture; the states', () => {
  const list = cards(open(C), check)
  expect(list.map(c => [nameOf((c.overlay ?? c.sounds[0]).entry), c.overlay ? c.sounds.length : 'sound', c.state])).toEqual([
    ['overlays/sunrise.svg', 0, 'kept'],
    ['sfx/soft-wave.mp3', 'sound', 'kept'],
    ['7:00', 1, 'todo'],
    ['overlays/sleepy-cat.gif', 0, 'todo'],
    ['Tidemark', 0, 'kept'],
    ['sfx/blip.wav', 'sound', 'kept'],
    ['overlays/ferry.png', 1, 'todo'],
    ['overlays/clock.svg', 0, 'kept'],
    ['overlays/gull.svg', 0, 'kept'],
    ['overlays/flag.svg', 0, 'removed'],
    ['sfx/drum-loop.wav', 'sound', 'removed']
  ])
  expect(list.find(c => c.leftOut)).toMatchObject({ start: null, leftOut: expect.stringContaining('not said') })
  expect(at(open(C), 'overlays/gull.svg').refused).toContain('no file')
  expect(cards(open(C), null)).toHaveLength(list.length)
})

test('keep, remove, put back: the picture with its sounds, or one sound', () => {
  const d = open(C)
  const ferry = at(d, 'overlays/ferry.png')
  const kept = keep(d, ferry)
  expect(at(kept, 'overlays/ferry.png').state).toBe('kept')
  expect(kept.effects.at(-1)!.entry.by).toBe('user')
  expect(at(d, 'overlays/ferry.png').state).toBe('todo') // the one before is as it was
  const bell = keep(d, ferry, ferry.sounds[0].id)
  expect([bell.effects.at(-1)!.entry.by, bell.overlays.at(-1)!.entry.by, at(bell, 'overlays/ferry.png').state])
    .toEqual(['user', 'auto', 'todo'])

  const mute = remove(d, ferry, ferry.sounds[0].id)
  const card = at(mute, 'overlays/ferry.png')
  expect([card.sounds.length, card.gone.size, card.state]).toEqual([1, 1, 'todo']) // it stays on its card, to put back
  expect(keep(mute, card).removed.effects.at(-1)!.entry.by).toBe('auto') // and Keep does not bring it back
  expect(at(putBack(mute, card, cards(mute, check), card.sounds[0].id), 'overlays/ferry.png'))
    .toMatchObject({ gone: new Set(), state: 'todo' })

  const gone = remove(d, ferry)
  expect([gone.overlays.length, gone.effects.length, gone.removed.overlays.length, gone.removed.effects.length]).toEqual([6, 3, 2, 2])
  expect(at(gone, 'overlays/ferry.png')).toMatchObject({ state: 'removed', start: 16.24, sounds: [{}] })
  const back = putBack(gone, at(gone, 'overlays/ferry.png'), cards(gone, check))
  expect(at(back, 'overlays/ferry.png').state).toBe('kept')
  expect(back.removed).toEqual(d.removed)
  const cat = remove(d, at(d, 'overlays/sleepy-cat.gif'))
  const again = putBack(cat, at(cat, 'overlays/sleepy-cat.gif'), cards(cat, check))
  expect(again.overlays.map(o => o.id)).toEqual(d.overlays.map(o => o.id)) // before the first one that starts later: it is drawn under it
})

// two pictures of one name, as the plug at the end of the owner's reel; the sound is on the second
const plug = (words: string): Overlay => ({ ...(C.overlays[0].entry as Icon), asset: 'overlays/plug.svg', words, by: 'auto' })
const tone = (nth: number, asset = 'sfx/tone.wav'): SoundEffect => ({ ...C.effects[3].entry, asset, overlay: 'overlays/plug.svg', nth })

const twins: Creative = {
  ...C,
  overlays: [{ key: 'a', entry: plug('the shops open') }, { key: 'b', entry: plug('any clock') }],
  effects: [{ key: 't', entry: tone(2) }],
  removed: { overlays: [], effects: [] },
  check: {
    ...check,
    overlays: [
      { key: 'a', start: 3, end: 4, frame: null, frame_end: null, track: [], media: null },
      { key: 'b', start: 12, end: 13, frame: null, frame_end: null, track: [], media: null }
    ]
  }
}

/** As the server gives it back after a save: only what is in the files, under new keys. */
const saved = (d: Doc): Doc => open({ ...twins, ...JSON.parse(JSON.stringify(d)) })

test('two pictures of one name: a sound stays with its own when the other goes and comes back', () => {
  const d = open(twins)
  const [a, b] = cards(d, twins.check)
  expect([a.sounds.length, b.sounds.length]).toEqual([0, 1])
  const gone = remove(d, a)
  expect(sounds(gone.effects)).toEqual(['sfx/tone.wav overlays/plug.svg 1']) // the render counts those that are left
  expect(cards(gone, twins.check).map(c => [c.state, c.sounds.length])).toEqual([['removed', 0], ['todo', 1]])
  const later = saved(gone)
  const back = putBack(later, cards(later, twins.check)[0], cards(later, twins.check))
  expect(back.overlays.map(o => o.entry.words)).toEqual(['the shops open', 'any clock'])
  expect(sounds(back.effects)).toEqual(['sfx/tone.wav overlays/plug.svg 2'])
})

test('two pictures of one name: the one with the sound goes and comes back, also after the page was closed', () => {
  const d = open(twins)
  const gone = saved(remove(d, cards(d, twins.check)[1]))
  const deck = cards(gone, twins.check)
  expect([gone.effects.length, sounds(gone.removed.effects)]).toEqual([0, ['sfx/tone.wav overlays/plug.svg 2']])
  expect(deck.map(c => [c.state, c.sounds.length])).toEqual([['todo', 0], ['removed', 1]])
  const both = saved(remove(gone, deck[0]))
  const none = cards(both, twins.check)
  expect(none.map(c => [c.state, c.overlay!.entry.words, c.sounds.length]))
    .toEqual([['removed', 'the shops open', 0], ['removed', 'any clock', 1]])
  const back = putBack(both, none[1], none)
  expect([back.overlays[0].entry.words, sounds(back.effects)]).toEqual(['any clock', ['sfx/tone.wav overlays/plug.svg 1']])
})

test('a change keeps it; undo goes back, and what was added goes to the removed ones', () => {
  const d = open(C)
  const seven = at(d, '7:00')
  const wide = change(d, seven.id, { width: 0.6 })
  expect(at(wide, '7:00').overlay!.entry).toMatchObject({ width: 0.6, by: 'user' })
  expect(at(wide, '7:00').overlay!.key).toBe(seven.overlay!.key)
  expect(same(undone(wide, d), d)).toBe(true)
  const { doc, id } = add(d, hello('the ferry goes'), 16.5, cards(d, check))
  const back = undone(doc, d)
  expect([back.overlays.length, back.removed.overlays.at(-1)!.id]).toEqual([d.overlays.length, id])
  expect(all(back)).toBe(all(doc)) // the server counts them
})

const all = (d: Doc) => d.overlays.length + d.effects.length + d.removed.overlays.length + d.removed.effects.length

test('a save\'s answer: the keys are the server\'s, what was decided meanwhile stays', () => {
  const d = open(C)
  const sent = change(d, d.overlays[0].id, { width: 0.6 })
  const now = change(sent, d.overlays[1].id, { width: 0.7 })
  const answer = open({ ...C, overlays: C.overlays.map((_, i) => ({ key: `new${i}`, entry: sent.overlays[i].entry })) }, sent)
  expect(answer.overlays.map(o => o.id)).toEqual(sent.overlays.map(o => o.id))
  const next = rekeyed(now, sent, answer)
  expect([next.overlays[0].key, next.overlays[1].key]).toEqual(['new0', d.overlays[1].key]) // the second is not as it was sent
  expect(next.overlays[1].entry).toMatchObject({ width: 0.7 })
  expect(body(next, 'r').overlays).toHaveLength(7)
})

test('a refused save: that entry goes back to what it was, the other decisions stay', () => {
  const d = open(C)
  const ferry = at(d, 'overlays/ferry.png')
  const sun = d.overlays[0]
  const sent = change(remove(d, ferry), sun.id, { width: 0.6 })
  expect([...fresh(sent, d)]).toEqual([sun.id])
  expect(blamed(sent, d, [{ key: '', name: 'overlays/sunrise.svg', error: 'x' }])).toEqual([{ id: sun.id, error: 'x', old: false }])
  expect(blamed(sent, d, [{ key: '760e0534adfb', name: 'overlays/gull.svg', error: 'x' }])).toMatchObject([{ old: true }]) // it was there before
  const back = takeBack(sent, d, new Set([sun.id]))
  expect(same(back, remove(d, ferry))).toBe(true)
  const { doc, id } = add(d, hello('not said'), 3, [])
  expect(same(takeBack(doc, d, new Set([id])), d)).toBe(true)
  const gone = open({ ...twins, ...remove(open(twins), cards(open(twins), twins.check)[0]) })
  const put = putBack(gone, cards(gone, twins.check)[0], cards(gone, twins.check))
  expect(same(takeBack(put, gone, fresh(put, gone)), gone)).toBe(true) // put back, and its file is no longer there
})

test('what a refusal takes back, and what the user reads', () => {
  const d = open(C)
  const [sun, seven] = d.overlays
  const ferry = at(d, 'overlays/ferry.png')
  const sent = change(change(d, sun.id, { width: 0.6 }), seven.id, { width: 0.7 })
  const now = remove(sent, ferry) // while the save was on its way
  const named = refusal(now, sent, d, [{ key: '', name: 'overlays/sunrise.svg', error: 'Too wide.' }], 'Not saved.')
  expect([[...named.which], named.why]).toEqual([[sun.id], 'Too wide.'])
  expect(same(named.doc, remove(change(d, seven.id, { width: 0.7 }), ferry))).toBe(true)
  const none = refusal(now, sent, d, [], 'Not saved.')
  expect([none.why, same(none.doc, remove(d, ferry))]).toEqual(['Not saved.', true]) // all that was sent
  // one that was there before stops every change until it is removed, also those since
  const gull = [{ key: '760e0534adfb', name: 'overlays/gull.svg', error: 'No file.' }]
  const old = refusal(now, sent, d, gull, 'Not saved.')
  expect(old.why).toBe('“Gull” does not work any more. Remove it first.')
  expect(same(old.doc, remove(d, ferry))).toBe(true)
  expect(refusal(change(now, d.overlays[2].id, { width: 0.8 }), sent, d, gull, '').doc).toBe(d)
  expect(refusal(now, d, d, [], '').doc).toBe(d) // nothing of it was new, so what is left could not be saved either
})

test('when words are said', () => {
  expect(said(check.lines, 'the gulls')).toHaveLength(2)
  expect(said(check.lines, 'open. The OLD ferry')).toMatchObject([{ line: 2 }]) // over the end of a line
  expect(said(check.lines, 'gull')).toEqual([])
  expect(said(check.lines, ' … ')).toEqual([])
})

test('what Claude changes', () => {
  const d = open(C)
  const key = (name: string) => {
    const c = at(d, name)
    return (c.overlay ?? c.sounds[0]).key
  }
  const ferry = at(d, 'overlays/ferry.png')
  const wide = made(d, check, [
    { do: 'change', key: key('7:00'), entry: { ...C.overlays[1].entry, width: 0.6 } as Overlay },
    { do: 'remove', key: key('overlays/ferry.png') }
  ])
  expect(at(wide, '7:00')).toMatchObject({ overlay: { entry: { width: 0.6, by: 'user' } } })
  expect(at(wide, 'overlays/ferry.png').state).toBe('removed')
  expect(wide.effects.length).toBe(d.effects.length - 1) // its bell went with it
  expect(made(wide, check, [{ do: 'remove', key: ferry.sounds[0].key }]).effects.length).toBe(wide.effects.length) // which Claude says too
  expect(at(made(wide, check, [{ do: 'back', key: key('overlays/ferry.png') }]), 'overlays/ferry.png').state).toBe('kept')
  // its sound alone: the picture stays as it is
  const quiet = at(made(d, check, [{ do: 'remove', key: ferry.sounds[0].key }]), 'overlays/ferry.png')
  expect([quiet.state, quiet.gone.size]).toEqual([ferry.state, 1])
  expect(at(made(d, check, [{ do: 'keep', key: key('overlays/ferry.png') }]), 'overlays/ferry.png').state).toBe('kept')
  const more = made(d, check, [{ do: 'add', entry: hello('keep the time') }])
  const names = more.overlays.map(o => nameOf(o.entry))
  expect(names.indexOf('Hello') + 1).toBe(names.indexOf('overlays/ferry.png')) // drawn in the reel's order: before what comes later
  expect(made(d, check, [{ do: 'keep', key: 'none' }])).toBe(d)
})

test('what Claude adds with its sound: the sound is the new picture\'s, not an older one\'s of its name', () => {
  const d = open(twins)
  const pop = tone(1, 'sfx/pop.wav') // as the engine gives it: on the name, not counted
  const more = made(d, twins.check, [{ do: 'add', entry: plug('look at the gulls') }, { do: 'add', entry: pop }])
  expect(more.overlays.map(o => o.entry.words)).toEqual(['the shops open', 'any clock', 'look at the gulls'])
  expect(sounds(more.effects)).toEqual(['sfx/tone.wav overlays/plug.svg 2', 'sfx/pop.wav overlays/plug.svg 3'])
  expect(cards(more, twins.check).map(c => c.sounds.length)).toEqual([0, 1, 1])
  // only the sound that comes right after the picture it names: one on its own keeps its number
  expect(sounds(made(d, twins.check, [{ do: 'add', entry: pop }]).effects)[1]).toBe('sfx/pop.wav overlays/plug.svg 1')
  expect(sounds(made(d, twins.check, [{ do: 'add', entry: hello('look at the gulls') }, { do: 'add', entry: pop }]).effects)[1])
    .toBe('sfx/pop.wav overlays/plug.svg 1')
})

test('the words for them', () => {
  const [sun, seven, cat] = C.overlays.map(o => o.entry)
  const drawn = new Set(['overlays/sleepy-cat.gif'])
  expect([title(sun), title(seven), title(cat)]).toEqual(['Sunrise', '7:00', 'Sleepy cat'])
  expect([
    sun,
    seven,
    cat,
    { ...seven, text: '\u{1F602} \u{1F44D}\u{1F3FD}' } as Overlay,
    { ...cat, asset: 'overlays/scene-counter.gif' } as Overlay,
    C.effects[0].entry
  ].map(e => kindOf(e, new Set()))).toEqual(['Icon', 'Text', 'Meme', 'Emoji', 'Animation', 'Sound'])
  expect(kindOf(cat, drawn)).toBe('Animation')
  const page = { ...cat, asset: 'overlays/article-surprise-bills.png' } as Overlay
  expect([kindOf(page, new Set()), title(page)]).toEqual(['Article', 'Surprise bills'])
  expect(['overlays/openai-card.svg', 'overlays/scene-ai_drift.gif'].map(asset => title({ ...cat, asset } as Overlay)))
    .toEqual(['OpenAI card', 'AI drift'])
  expect([
    '\'inside\': its logo (library/logos/openai.svg) on a white card, output/creative/make/logos.py.',
    '\'a baby\': a baby (no robot yet). Drawn with the pen, make/icons.py.',
    '\'rings\': two rings. icons.py.',
    '\'Twitter\': the name for now; the logo is not in library/logos/ (asked for in asks.json).',
    'As it lands: three notes going up. Made, sfx_songs.py; not listened to yet.',
    'Plain.'
  ].map(say)).toEqual([
    '\'inside\': its logo on a white card.',
    '\'a baby\': a baby (no robot yet). Drawn with the pen.',
    '\'rings\': two rings.',
    '\'Twitter\': the name for now.',
    'As it lands: three notes going up.',
    'Plain.'
  ])
  const asked = (['logo', 'sound', 'screenshot'] as const)
    .map(kind => wantedOf({ kind, name: 'Big Tide', why: 'They name it.', words: 'the big tide' }))
  expect(asked.map(homeOf)).toEqual(['logos', 'sfx', 'memes'])
  expect(asked.map(({ entry }) => entry))
    .toMatchObject([{ type: 'icon', position: 'tracking' }, { words: 'the big tide' }, { type: 'meme', layout: 'top-half' }])
  expect([['memes', 'a.goose.jpg'], ['memes', 'x.GIF'], ['logos', 'x.svg'], ['logos', 'x.jpg'], ['sfx', 'x.wav']]
    .map(([kind, file]) => assetOf({ kind, file } as never)))
    .toEqual(['overlays/a.goose.png', 'overlays/x.GIF', 'overlays/x.svg', 'overlays/x.png', 'sfx/x.wav'])
})

test('a file that the user gives: an icon comes in with a sound, as the others do', () => {
  const asked = (kind: 'logo' | 'meme') => wantedOf({ kind, name: 'Tide', why: '', words: 'the big tide' })
  const entries = (w: Wanted, c = C) => putIn(w, 'overlays/tide.svg', open(c)).map(x => 'entry' in x && x.entry)
  const icon = { type: 'icon', asset: 'overlays/tide.svg', words: 'the big tide', by: 'user' }
  const sound = { overlay: 'overlays/tide.svg', nth: 1, by: 'user' }
  const meow = { key: 'm', entry: { ...tone(1, 'sfx/meow.wav'), overlay: 'overlays/sleepy-cat.gif' } }
  // the meow comes first and goes with a meme, then the whoosh with a text
  expect(entries(asked('logo'), { ...C, effects: [meow, ...C.effects] }))
    .toMatchObject([icon, { ...sound, asset: 'sfx/ferry-bell.wav' }])
  expect(entries(asked('logo'), { ...C, effects: [] })).toMatchObject([icon])
  expect(entries(asked('meme'))).toMatchObject([{ ...icon, type: 'meme' }])
  const own = { ...asked('meme'), sound: tone(2, 'sfx/own.wav') }
  expect(entries(own)).toMatchObject([{ ...icon, type: 'meme' }, { ...sound, asset: 'sfx/own.wav' }])
})

test('the ideas have to be drawn: one has no picture yet, or no sound, or the scenes are others', () => {
  const drawn = { ...check, overlays: check.overlays.map(x => ({ ...x, frame: 'check/x.jpg' })) }
  const mute = { ...drawn, sounds: check.sounds.map(x => ({ ...x, media: null })) }
  const all = { ...C, check: drawn }
  const others = { ...all, check_stale: true }
  expect([all, C, { ...C, check: mute }, others].map(undrawn)).toEqual([false, true, true, true])
})

test('the links in what is pasted: a line each, or among words', () => {
  expect(linksIn('https://www.a.com/x?y=1\n http://b.org/\nwww.c.net/d, and (https://en.wikipedia.org/wiki/Tide_(sea)).'))
    .toEqual(['https://www.a.com/x?y=1', 'http://b.org/', 'https://www.c.net/d', 'https://en.wikipedia.org/wiki/Tide_(sea)'])
  expect(linksIn('read (https://a.com/x).')).toEqual(['https://a.com/x'])
  // a phone begins it with a capital, and the server wants it small
  expect(linksIn('Https://a.com/X HTTP://b.org HTTPS://C.org/Y')).toEqual(['https://a.com/X', 'http://b.org', 'https://C.org/Y'])
  expect(linksIn('no link, a.com, https://, https://localhost/x')).toEqual([])
})
