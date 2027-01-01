import { Button, Group } from "@mantine/core";
import { IconSearch } from "@tabler/icons-react";
import { useState } from "react";
import { Choose } from "./Choose";

export const lookFor = (what: string) => `https://www.google.com/search?tbm=isch&q=${encodeURIComponent(what)}`;

/** A picture (or a sound) that only the user can give: where to look for it, and a place to drop it. */
export function Picture({ search, sound, onFile, onSkip }: { search: string; sound?: boolean; onFile: (f: File) => Promise<void>; onSkip?: () => void }) {
  const [busy, setBusy] = useState(false), [over, setOver] = useState(false);
  const take = async (f: File | undefined) => { setOver(false); if (f) { setBusy(true); await onFile(f); setBusy(false); } };
  return (
    <Group gap={6} className={over ? "drop over" : "drop"} onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={e => { e.preventDefault(); take(e.dataTransfer.files[0]); }}>
      {!sound && <Button component="a" variant="light" color="gray" size="xs" href={lookFor(search)} target="_blank" rel="noreferrer" leftSection={<IconSearch size={15} />}>Find one</Button>}
      <Choose size="xs" variant="light" text={busy ? "Adding…" : sound ? "Add the sound" : "Add the picture"} accept={sound ? "audio/*" : "image/*"} disabled={busy} onFile={take} />
      {onSkip && <Button variant="subtle" color="gray" size="xs" onClick={onSkip}>No thanks</Button>}
    </Group>
  );
}
