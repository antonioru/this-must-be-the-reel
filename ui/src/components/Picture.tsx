import { useState } from "react";
import { Icon } from "./Icon";

export const lookFor = (what: string) => `https://www.google.com/search?tbm=isch&q=${encodeURIComponent(what)}`;

/** A picture (or a sound) that only the user can give: where to look for it, and a place to drop it. */
export function Picture({ search, sound, onFile, onSkip }: { search: string; sound?: boolean; onFile: (f: File) => Promise<void>; onSkip?: () => void }) {
  const [busy, setBusy] = useState(false), [over, setOver] = useState(false);
  const take = async (f: File | undefined) => { setOver(false); if (f) { setBusy(true); await onFile(f); setBusy(false); } };
  return (
    <div className={over ? "drop over" : "drop"} onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={e => { e.preventDefault(); take(e.dataTransfer.files[0]); }}>
      {!sound && <a className="small" href={lookFor(search)} target="_blank" rel="noreferrer"><Icon name="search" />Find one</a>}
      <label className="small dark">{busy ? "Adding…" : sound ? "Add the sound" : "Add the picture"}<input type="file" accept={sound ? "audio/*" : "image/*"} disabled={busy} onChange={e => { take(e.target.files?.[0]); e.target.value = ""; }} /></label>
      {onSkip && <button type="button" className="quiet" onClick={onSkip}>No thanks</button>}
    </div>
  );
}
