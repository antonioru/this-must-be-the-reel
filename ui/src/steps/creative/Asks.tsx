import { Text } from "@mantine/core";
import { useLocalStorage } from "@mantine/hooks";
import { api, type ApiError } from "../../api";
import type { Ask, CreativeChange, SoundEffect, Wanted } from "../../types";
import { Fold } from "../../components/Fold";
import { Picture } from "../../components/Picture";
import { assetOf, homeOf, wantedOf, type Doc } from "./doc";

/** A list that stays in this browser. */
const KEPT = { defaultValue: [], getInitialValueInEffect: false };

/** The files that only the user has: what Claude asks for now, and what its last run did (`ran`). */
export function useAsks(slug: string, ran: Ask[] = []) {
  const [wants, setWants] = useLocalStorage<Wanted[]>({ key: `wants:${slug}`, ...KEPT });
  const [given, setGiven] = useLocalStorage<string[]>({ key: `given:${slug}`, ...KEPT });
  const list = [...wants, ...ran.filter(a => a.kind !== "clip" && !given.includes(a.name)).map(wantedOf)];
  const add = (more: Wanted[]) => {
    if (more.length) setWants(old => [...old.filter(w => !more.some(m => m.name === w.name)), ...more]);
  };
  const settle = (w: Wanted) => { // of the lists as they are then: two files can be on their way at once
    if (wants.includes(w)) setWants(old => old.filter(x => x.name !== w.name));
    else setGiven(old => [...old, w.name]);
  };
  return { list, now: wants.length > 0, add, settle };
}

/** Shows them, and puts what the user gives into the edit with `make`. `ideas`: what is in it once the file is there.
 *  `onSay`: what went wrong, or where the file is. */
export function Asks({ asks: { list, now, settle }, ideas, make, onSay }: {
  asks: ReturnType<typeof useAsks>; ideas: () => Doc; make: (changes: CreativeChange[]) => Promise<string | null>;
  onSay: (text: string) => void;
}) {
  const give = async (w: Wanted, f: File) => {
    try {
      const asset = assetOf(await api.addToLibrary(homeOf(w), f, w.name)), { overlays, effects } = ideas();
      const like = effects.find(s =>
        overlays.some(({ entry: o }) => o.type === "icon" && o.asset === s.entry.overlay))?.entry;
      // an icon comes in with a sound, as the others do
      const its = w.sound ?? ("type" in w.entry && w.entry.type === "icon" ? like : undefined);
      const changes: CreativeChange[] = [{ do: "add", entry: { ...w.entry, asset } as never }];
      if (its) changes.push({ do: "add", entry: { ...its, overlay: asset, nth: 1, by: "user" } as SoundEffect });
      const wrong = w.entry.words || w.entry.at !== undefined ? await make(changes)
        : `${w.name} is in your library now. Tell Claude in the chat where you want it.`;
      if (wrong) onSay(wrong);
      settle(w);
    } catch (e) {
      onSay((e as ApiError).message);
    }
  };
  if (!list.length) return null;
  const quoted = (words: string) => (words === words.toUpperCase() ? words.toLowerCase() : words);
  return (
    <Fold title={`Claude asks you for ${list.length === 1 ? "one file" : `${list.length} files`}`}
      note="Logos and memes that it could not find by itself" open={now}>
      <ul className="asks">{list.map(w => (
        <li key={w.name}>
          <div>
            <b>{w.name}</b>
            <Text size="sm" c="dimmed">
              {w.entry.words ? `For when you say “${quoted(w.entry.words)}”` : "To use where it fits"}
            </Text>
          </div>
          <Picture search={w.search} sound={!("type" in w.entry)} onFile={f => give(w, f)} onSkip={() => settle(w)} />
        </li>
      ))}</ul>
    </Fold>
  );
}
