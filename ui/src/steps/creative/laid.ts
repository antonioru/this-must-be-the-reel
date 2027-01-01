import { at } from "../../api";
import type { Check, Item, Overlay, SoundEffect } from "../../types";
import type { Heard, Laid } from "../../components/Viewer";

const media = (slug: string, check: Check, file: string) => at(slug, `media/${file}?made=${encodeURIComponent(check.made_at)}`);
/** What lies on the video, for the preview: where and when the last check has it. `last`: the picture that each showed before, until a
 *  changed one is drawn again. */
export function laidOut(slug: string, overlays: (Item<Overlay> & { id?: number })[], check: Check | null, last = new Map<number, string>()): Laid[] {
  return overlays.flatMap(({ key, entry, id }) => {
    const shown = check?.overlays.find(x => x.key === key);
    const src = entry.type === "meme" ? at(slug, `media/${entry.asset}`) : shown?.media ? media(slug, check!, shown.media) : last.get(id ?? -1);
    if (src && id !== undefined) last.set(id, src);
    return shown && src ? [{ entry, at: shown, src }] : [];
  });
}
export const heardIn = (slug: string, effects: Item<SoundEffect>[], check: Check | null): Heard[] => effects.flatMap(({ key }) => {
  const s = check?.sounds.find(x => x.key === key);
  return s?.media ? [{ url: media(slug, check!, s.media), start: s.start, end: s.end }] : [];
});
