import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, at } from "../../api";
import coverArt from "../../art/cover.svg";
import ready from "../../art/done.svg";
import out from "../../art/export.svg";
import { useHands } from "../../claude";
import { heardIn, laidOut } from "../creative/laid";
import { doubts, toPaste, unknown } from "./finished";
import { busy, failure, STEPS, useJobsNow, where } from "../../jobs";
import { useReel } from "../../reel";
import { follow, stagePath } from "../../route";
import { editList, load, type Film } from "../scenes/edit";
import { left } from "../upload/start";
import type { CoverState, Creative, Exports } from "../../types";
import { Copy, Write } from "../../components/Claude";
import { Dialog } from "../../components/Dialog";
import { Icon } from "../../components/Icon";
import { useKeys } from "../../components/keys";
import { Viewer, type Handle } from "../../components/Viewer";
import { Notice, Progress, Wizard } from "../../components/Wizard";

const MAC = navigator.platform.startsWith("Mac") && !navigator.maxTouchPoints; // only a Mac has a Finder; an iPad calls itself one, and has fingers

/** Step 4: the video in 4K, and its cover. */
export function Export() {
  const { slug, detail } = useReel(), { jobs } = useJobsNow(), viewer = useRef<Handle>(null);
  const [film, setFilm] = useState<Film | null>(null), [c, setC] = useState<Creative | null>(null), [error, setError] = useState<string | null>(null);
  useEffect(() => {
    load(slug).then(setFilm, e => setError(e.message));
    if (!detail.single) api.creative(slug).then(setC, e => setError(e.message));
  }, [slug, detail.single]);
  const list = useMemo(() => (film ? editList(film.S.scenes, film.edit) : []), [film]);
  const laid = useMemo(() => (c ? laidOut(slug, c.overlays, c.check) : []), [slug, c]), heard = useMemo(() => (c ? heardIn(slug, c.effects, c.check) : []), [slug, c]);
  useKeys({ " ": () => viewer.current?.toggle() });
  const back = detail.single ? "scenes" : "creative";
  return (
    <Wizard stage="export" detail={detail} notice={(detail.problem || error) && <Notice text={detail.problem?.text ?? error!} onClose={detail.problem ? undefined : () => setError(null)} />}
      back={<a className="pill" href={stagePath(slug, back)} onClick={follow}><Icon name="back" />{detail.single ? "Scenes" : "Creative"}</a>}>
      {film && jobs ? <div className="work last">
        <Viewer ref={viewer} S={film.S} list={list} color={film.edit.color} sound={film.edit.sound} laid={laid} heard={heard} onFail={setError} />
        <Finished onFail={setError} onPlay={t => viewer.current?.play(Math.max(0, t - 0.7), t + 2)} />
        {!detail.single && <Cover onFail={setError} />}
      </div> : !error && <p className="loading"><span className="spin" />Opening…</p>}
    </Wizard>
  );
}

function Finished({ onFail, onPlay }: { onFail: (text: string | null) => void; onPlay: (at: number) => void }) {
  const { slug, detail } = useReel(), { jobs, running, refresh } = useJobsNow(), job = jobs!.export, on = job.state === "running";
  const [data, setData] = useState<Exports | null>(null), [starting, setStarting] = useState(false), [watching, setWatching] = useState(false);
  const read = useCallback(() => { api.exports(slug).then(setData, e => onFail(e.message)); }, [slug]);
  useEffect(() => { read(); setStarting(false); }, [read, job.state, job.started]); // one that ended is in the list
  const act = async (what: () => Promise<unknown>) => { onFail(null); try { await what(); } catch (e) { onFail((e as ApiError).message); setStarting(false); } };
  const start = () => { setStarting(true); act(async () => { await api.start(slug, "export", { size: "4k" }); refresh(); }); };

  const made = data?.exports.find(e => e.size === "4k") ?? null, fresh = made && !made.stale, waits = busy(running), odd = fresh ? doubts(made.captions) : [];
  const wrong = !on && ["failed", "interrupted"].includes(job.state) && !(made && Date.parse(made.made_at) > Date.parse(job.ended!)) ? failure(job) : null;
  const { step, share } = where(job), of = (code: string) => data?.open.filter(o => o.code === code).length ?? 0, stops = of("refused"), lost = of("left_out"), paste = toPaste(data?.credits ?? []), whose = unknown(data?.credits ?? []);
  const look = <a href={stagePath(slug, "creative")} onClick={follow}>Look at {stops + lost === 1 ? "it" : "them"}</a>;
  const file = made && `${at(slug, `exports/${encodeURIComponent(made.file)}`)}?made=${encodeURIComponent(made.made_at)}`;
  return (
    <section className="sheet finish">
      <img src={fresh && !on ? ready : out} alt="" />
      <h1>{on ? "Making your video" : fresh ? "Your video is ready" : "Export video"}</h1>
      {on ? <>
        <Progress share={share} label="Making your video" />
        <p className="soft">{STEPS.export![step].text}, {left(job.started!, share) ?? "this takes some minutes"}</p>
        <button type="button" className="quiet" onClick={() => act(async () => { await api.stop(slug, "export"); refresh(); })}>Stop</button>
      </> : <>
        <p>{fresh ? "In 4K, ready to post." : made ? "You changed something since the last one. Export it again to have it in the video." : "The finished video in 4K, ready to post."}</p>
        {wrong && <p className="wrong" role="alert">{wrong}</p>}
        {stops > 0 && <p className="wrong">{stops === 1 ? "One idea does not work any more. The export stops on it, so remove it first." : `${stops} ideas do not work any more. The export stops on them, so remove them first.`} {look}</p>}
        {lost > 0 && <p className="soft">{lost === 1 ? "One idea has lost its place in the video, so it is left out." : `${lost} ideas have lost their place in the video, so they are left out.`} {look}</p>}
        {fresh ? <>
          {MAC ? <button type="button" className="big" onClick={() => act(() => api.reveal(slug, made.file))}><Icon name="folder" />Show in Finder</button>
            : <a className="big" href={file!} download={made.file}><Icon name="save" />Save the video</a>}
          <button type="button" className="pill" onClick={() => setWatching(true)}><Icon name="play" />Watch it</button>
        </> : <button type="button" className="big" disabled={!data || !!waits || starting} onClick={start}>{starting ? "Starting…" : made ? "Export again" : "Export video"}</button>}
        {waits && !fresh && <p className="soft">{waits}</p>}
      </>}
      {fresh && !on && <>
        {odd.length > 0 && <details><summary>{odd.length === 1 ? "One word" : `${odd.length} words`} in the captions to check</summary>
          <ul>{odd.map((o, i) => <li key={i}><button type="button" className="small" onClick={() => onPlay(o.at)}><Icon name="play" />“{o.written}”</button><span className="soft">sounds like “{o.heard}”</span></li>)}</ul>
          {!detail.single && <a href={stagePath(slug, "analysis")} onClick={follow}>Correct a word</a>}</details>}
        {paste && <p className="soft">A sound asks for a credit. Put this under your post: “<span className="say">{paste}</span>” <Copy /></p>}
        {whose && <p className="soft">Make sure you may use these sounds: {whose}</p>}
      </>}
      {watching && made && <Dialog title="Your video" onClose={() => setWatching(false)}><video className="watch" src={file!} controls autoPlay playsInline /></Dialog>}
    </section>
  );
}

function Cover({ onFail }: { onFail: (text: string | null) => void }) {
  const { slug } = useReel(), { heard } = useJobsNow(), [c, setC] = useState<CoverState & { plain?: boolean } | null>(null), [busy, setBusy] = useState<string | null>(null), [typed, setTyped] = useState<string | null>(null); // typed: words that are not on it yet
  const read = () => api.cover(slug).then(setC, e => onFail(e.message)), text = typed ?? c?.cover.headline ?? "";
  useEffect(() => { setTyped(null); read(); }, [slug]);
  useHands({ stage: "export", reload: read }); // one that they asked Claude for in the chat
  const act = async (says: string, what: () => Promise<CoverState>) => { onFail(null); setBusy(says); try { setC(await what()); setTyped(null); } catch (e) { onFail((e as ApiError).message); } setBusy(null); };
  const made = c?.made_at ?? null, auto = () => act(heard ? "Claude is on it…" : "Making it…", () => api.autoCover(slug));
  return (
    <section className="sheet finish">
      {made ? <img className={busy ? "made busy" : "made"} src={`${at(slug, "cover/cover.jpg")}?made=${encodeURIComponent(made)}`} alt="The cover" /> : <img src={coverArt} alt="" />}
      <h1>{made ? "Your cover" : "Generate cover"}</h1>
      {!made && <p>A picture that makes people stop: your best face, big words, a sticker or two.</p>}
      {made && <label className="headline">Words on it
        <textarea rows={2} maxLength={80} value={text} disabled={!!busy} onChange={e => setTyped(e.target.value)} /></label>}
      {busy ? <button type="button" className="big" disabled><span className="spin" />{busy}</button>
        : !made ? <button type="button" className="big" disabled={!c} onClick={auto}>Generate cover</button>
        : text !== c!.cover.headline ? <button type="button" className="big" onClick={() => act("Drawing it…", () => api.saveCover(slug, { ...c!.cover, headline: text }))}>Change the words</button>
        : MAC ? <button type="button" className="big" onClick={() => { onFail(null); api.revealCover(slug).catch(e => onFail(e.message)); }}><Icon name="folder" />Show in Finder</button>
        : <a className="big" href={`${at(slug, "cover/cover.jpg")}?made=${encodeURIComponent(made)}`} download="cover.jpg"><Icon name="save" />Save the picture</a>}
      {made && !busy && <button type="button" className="pill" onClick={auto}>Try another</button>}
      {c?.plain && !busy && <Write why="This is a plain one, and Claude makes better ones." say="Make a cover for my video" />}
    </section>
  );
}
