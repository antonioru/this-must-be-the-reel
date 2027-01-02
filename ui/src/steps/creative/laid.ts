import { at } from '../../api'
import type { Check, Creative, Item, Overlay, SoundEffect } from '../../types'
import type { Heard, Laid } from '../../components/Viewer'

/** Until the check has run again, the preview has some ideas at other moments than the video will, or not at all. */
export const undrawn = ({ check, check_stale }: Creative): boolean =>
  check_stale || !!check?.overlays.some(x => !x.frame) || !!check?.sounds.some(x => !x.media)

const media = (slug: string, check: Check, file: string) => at(slug, `media/${file}`, check.made_at)

/** What lies on the video, for the preview: where and when the last check has it. `last`: the picture that each showed before, until a
 *  changed one is drawn again. */
export const laidOut = (
  slug: string,
  overlays: (Item<Overlay> & { id?: number })[],
  check: Check | null,
  last = new Map<number, string>()
): Laid[] => overlays.flatMap(({ key, entry, id }) => {
  const shown = check?.overlays.find(x => x.key === key)
  const drawn = shown?.media ? media(slug, check!, shown.media) : last.get(id ?? -1)
  const src = entry.type === 'meme' ? at(slug, `media/${entry.asset}`) : drawn
  // a pattern has its name from a file of the user's, which may have a space in it
  const ground = entry.type === 'meme' && entry.pattern
    ? at(slug, `media/${entry.pattern.split('/').map(encodeURIComponent).join('/')}`)
    : undefined
  if (src && id !== undefined) last.set(id, src)
  return shown && src ? [{ entry, at: shown, src, ground }] : []
})

export const heardIn = (slug: string, effects: Item<SoundEffect>[], check: Check | null): Heard[] => effects.flatMap(({ key }) => {
  const s = check?.sounds.find(x => x.key === key)
  return s?.media ? [{ url: media(slug, check!, s.media), start: s.start, end: s.end }] : []
})
