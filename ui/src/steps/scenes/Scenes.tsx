import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { api, ApiError, at } from "../../api";
import palette from "../../art/palette.svg";
import steady from "../../art/steady.svg";
import { useHands } from "../../claude";
import { Queue } from "../creative/doc";
import { length, reelAt } from "../../preview/player";
import { failure, NO_MODELS, over, useJobsNow, where } from "../../jobs";
import { useReel } from "../../reel";
import { go, setGuard, stagePath } from "../../route";
import { ColorDialog, SmoothDialog } from "./Dialogs";
import { apply, chosen, clipsOf, cutBody, editList, leave, load, nudge, sceneClips, snapshot, soundBody, speedOf, takesOf, type Edit, type Film, type Part } from "./edit";
import { noFrame, plain, respelled } from "../upload/start";
import type { Scene, SceneChange, Scenes as Takes, SceneTake } from "../../types";
import { Hint } from "../../components/Claude";
import { minutes } from "../../components/format";
import { Icon } from "../../components/Icon";
import { useKeys } from "../../components/keys";
import { Viewer, type Handle, type Now } from "../../components/Viewer";
import { Notice, Wizard } from "../../components/Wizard";

/** Step 2: which take of each scene plays, where it is cut, the colour and the smoothness. */
export function Scenes() {
  const { slug, detail } = useReel(), [film, setFilm] = useState<Film | null>(null), [error, setError] = useState<string | null>(null);
  const open = useCallback(() => { setError(null); load(slug).then(setFilm, e => setError(e.message)); }, [slug]);
  useEffect(open, [open]);
  if (film) return <Editor first={film} />;
  return (
    <Wizard stage="scenes" detail={detail} notice={error && <Notice text={error}><button type="button" className="small" onClick={open}>Try again</button></Notice>}>
      {!error && <p className="loading"><span className="spin" />Opening your scenes…</p>}
    </Wizard>
  );
}

const PARTS: Part[] = ["shots", "cut", "color", "sound"];
/** When each scene plays, in seconds of the video. */
function spans(S: Takes, e: Edit): { scene: Scene; from: number; to: number }[] {
  let t = 0;
  return S.scenes.map(scene => ({ scene, from: t, to: (t += length(sceneClips(scene, e))) }));
}

function Editor({ first }: { first: Film }) {
  const { slug, detail, reload } = useReel(), { refresh, job } = useJobsNow();
  const [S, setS] = useState(first.S), [edit, setEdit] = useState(first.edit), [steps, setSteps] = useState(0);
  const [saving, setSaving] = useState<boolean | null>(false), [again, setAgain] = useState(false), [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null), [now, setNow] = useState<Now | null>(null);
  const [dialog, setDialog] = useState<"color" | "smooth" | null>(null), [graded, setGraded] = useState(true);
  const viewer = useRef<Handle>(null!), latest = useRef({ S, edit, saved: snapshot(first.edit) }); // latest: for what runs later than it was drawn
  const history = useRef<Edit[]>([]), tag = useRef<string | null>(null), refused = useRef<string | null>(null);

  // ---------- changing, and saving by itself ----------

  const send = async (): Promise<boolean> => {
    const { edit, saved } = latest.current, now = snapshot(edit);
    for (const part of PARTS.filter(p => now[p] !== saved[p])) {
      try {
        if (part === "shots") {
          await api.saveShots(slug, edit.shots);
          const S = latest.current.S = await api.scenes(slug); // the server works out how the takes now play
          flushSync(() => setS(S));
        } else if (part === "cut") await api.saveCut(slug, { ...cutBody(edit), draft: true });
        else if (part === "color") await api.saveColor(slug, edit.color);
        else await api.saveSound(slug, soundBody(edit, latest.current.S.sound));
        saved[part] = now[part];
      } catch (e) {
        const { status, message } = e as ApiError;
        setError(refused.current = message);
        if (part !== "shots" || status !== 400) { setSaving(null); return false; } // null: it could not be saved
        history.current.pop(); // it cannot be done: as before
        setSteps(history.current.length);
        setEdit(latest.current.edit = { ...latest.current.edit, shots: JSON.parse(saved.shots) });
      }
    }
    setSaving(queue.current.waiting);
    return true;
  };
  const sender = useRef(send), queue = useRef<Queue>(null!);
  sender.current = send;
  queue.current ??= new Queue(() => sender.current(), 200);
  const put = (next: Edit) => { setEdit(latest.current.edit = next); setSaving(true); setError(null); queue.current.put(); };
  const undo = () => {
    const was = history.current.pop();
    if (!was) return;
    tag.current = null;
    setSteps(history.current.length);
    put(was);
  };
  /** `step`: changes with the same one are taken back together (a slider's way). */
  const change = (list: SceneChange[], step?: string) => {
    const was = latest.current.edit;
    let next = was;
    for (const c of list) { if (c.do === "undo") return undo(); next = apply(next, latest.current.S, c); }
    if (next === was) return;
    if (!step || step !== tag.current) history.current.push(was);
    tag.current = step ?? null;
    setSteps(history.current.length);
    put(next);
  };
  const make = async (list: SceneChange[]): Promise<string | null> => {
    refused.current = null;
    change(list);
    await queue.current.flush();
    const words = list.filter(c => c.do === "word").filter(c => !c.own); // the script's: a caption of the user's own is saved with the shots
    return refused.current ?? (words.length ? respell(words) : null);
  };
  /** Corrects words in the script, as on the first page, and stays until the scenes are worked out again by it. */
  const respell = async (words: { wrong: string; right: string }[]): Promise<string | null> => {
    setAgain(true);
    try {
      const { text, source } = await api.script(slug), was = source === "generated" ? plain(text) : text;
      const now = words.reduce((t, w) => respelled(t, w.wrong, w.right), was);
      if (now === was && !over((await api.jobs(slug)).jobs.analyze)) return "That word is not in what is said."; // else it is right already, and the scenes are not
      await api.saveScript(slug, now);
      let job = await api.start(slug, "analyze");
      for (refresh(); job.state === "running"; job = (await api.jobs(slug)).jobs.analyze) await new Promise(r => setTimeout(r, 700));
      if (job.error?.startsWith(NO_MODELS)) { go(stagePath(slug, "analysis")); return null; } // a tool is missing: the first step fetches it, and comes back by itself
      const film = await load(slug);
      latest.current = { ...film, saved: snapshot(film.edit) };
      setS(film.S);
      setEdit(film.edit);
      history.current = []; // the takes may be numbered anew
      setSteps(0);
      return job.state === "done" ? null : failure(job) || "It was stopped.";
    } catch (e) {
      return (e as ApiError).message;
    } finally {
      setAgain(false);
    }
  };

  const tried = useRef(false);
  useEffect(() => {
    const q = queue.current, warn = (e: BeforeUnloadEvent) => { if (q.waiting || q.busy) { e.preventDefault(); e.returnValue = ""; } };
    setGuard(async on => { if (await q.flush() || tried.current) { setGuard(null); on(); } else tried.current = true; }); // what cannot be saved is said once
    addEventListener("beforeunload", warn);
    return () => { q.stop(); setGuard(null); removeEventListener("beforeunload", warn); };
  }, []);
  const next = async () => {
    if (!(await queue.current.flush())) return;
    try {
      await api.saveCut(slug, cutBody(latest.current.edit)); // the user's yes to the scenes
      await reload();
      setGuard(null);
      go(stagePath(slug, detail.single ? "export" : "creative"));
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  // ---------- the page ----------

  const list = useMemo(() => editList(S.scenes, { picks: edit.picks, speeds: edit.speeds }), [S, edit.picks, edit.speeds]), all = spans(S, edit);
  const watch = (from: number, to: number) => viewer.current.play(Math.max(0, from), to);
  /** Makes the changes, and plays the spot of the first as it is now. */
  const makeAndSee = async (list: SceneChange[]): Promise<string | null> => {
    const wrong = await make(list), c = list.find(c => "scene" in c || "start" in c), { S, edit } = latest.current;
    if (wrong || !c) return wrong;
    if ("scene" in c) {
      const s = spans(S, edit).find(x => x.scene.id === c.scene);
      if (s) c.do === "trim" && c.end != null ? watch(s.to - 2, s.to + 0.8) : watch(s.from - 0.8, s.from + 2);
    } else if ("start" in c) {
      const t = reelAt(editList(S.scenes, edit), c.start);
      watch(t - 1.5, t + 2.5);
    }
    return null;
  };
  const step = (s: Scene, side: "start" | "end", by: number) => { const c = nudge(s, latest.current.edit, side, by, S.source.duration_s); if (c) makeAndSee([c]); };
  useEffect(() => { // the list goes along, but not away from a card that is being worked on
    if (now?.playing && !open) document.getElementById(now.scene)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [now?.scene, now?.playing, open]);
  useEffect(() => { if (open) document.getElementById(open)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [open]);
  useKeys({ " ": () => viewer.current.toggle(), "mod+z": undo });
  const still = at(slug, `frame?at=${(list[0]?.start ?? 1).toFixed(1)}`);
  const play = { playing: !!now?.playing, onPlay: () => viewer.current.toggle() };
  useHands({ stage: "scenes", ready: () => queue.current.flush(), make: c => makeAndSee(c as SceneChange[]),
    about: () => { const w = viewer.current.now(); return { ...(w && { at: w.source }), ...(open && { scene: open }) }; } });

  return (
    <Wizard stage="scenes" detail={detail} status={again ? `Correcting the captions…${job?.kind === "analyze" ? ` ${Math.round(100 * where(job).share)}%` : ""}` : saving ? "Saving…" : steps && !error && saving !== null ? "Saved" : ""}
      notice={(detail.problem || error) && <Notice text={detail.problem?.text ?? error!} onClose={detail.problem ? undefined : () => setError(null)} />}
      back={<button type="button" className="pill" aria-label="Undo" disabled={!steps} onClick={undo}><Icon name="undo" /><span>Undo</span></button>}
      next={<button type="button" className="big" disabled={again} onClick={next}>Next: {detail.single ? "export" : "creative"}<Icon name="next" /></button>}>
      <div className="work" inert={again}>
        <Viewer ref={viewer} S={S} list={list} color={edit.color} sound={edit.sound} graded={graded} onNow={setNow} onFail={setError}>
          <button type="button" className="tool" onClick={() => setDialog("color")}><img src={palette} alt="" />Color</button>
          <button type="button" className="tool" onClick={() => setDialog("smooth")}><img src={steady} alt="" />Smoothness</button>
        </Viewer>

        <section className="board" aria-label="Scenes">
          <h1>Your scenes <small>{minutes(length(list))}</small></h1>
          {!detail.single && <Hint like={open ? ["this scene ends too early", "zoom in a bit here"] : ["remove the long silences", "this cut feels abrupt"]} />}
          <ol>
            {all.map(({ scene, from, to }, i) => <li key={scene.id} id={scene.id}>
              {from > 0 && to > from && <button type="button" className="splice" onClick={() => watch(from - 1.8, from + 1.8)}><span><Icon name="play" />Watch this cut</span></button>}
              <SceneCard slug={slug} n={i + 1} scene={scene} edit={edit} open={open === scene.id} here={now?.scene === scene.id} seconds={to - from}
                onOpen={() => { setOpen(open === scene.id ? null : scene.id); if (open !== scene.id && to > from) viewer.current.show(from); }}
                onStep={(side, by) => step(scene, side, by)} onChange={c => makeAndSee([c])}
                onTake={t => viewer.current.take(clipsOf(scene, t, speedOf(scene, edit, t)))} />
            </li>)}
          </ol>
        </section>
      </div>
      {dialog === "color" && <ColorDialog {...play} value={edit.color} still={still} graded={graded} onGraded={setGraded}
        onChange={(values, step) => { setGraded(true); change([{ do: "color", values: values as Record<string, number> }], step); }} onClose={() => { setDialog(null); setGraded(true); }} />}
      {dialog === "smooth" && <SmoothDialog {...play} value={edit.shots.smoothness} onChange={(values, step) => change([{ do: "smoothness", values: values as Record<string, number> }], step)} onClose={() => setDialog(null)} />}
    </Wizard>
  );
}

const why = (t: SceneTake) => (!t.reason ? null : t.reason.startsWith("incomplete") ? "Not complete" : t.reason[0].toUpperCase() + t.reason.slice(1));

function SceneCard({ slug, n, scene, edit, open, here, seconds, onOpen, onStep, onChange, onTake }: {
  slug: string; n: number; scene: Scene; edit: Edit; open: boolean; here: boolean; seconds: number;
  onOpen: () => void; onStep: (side: "start" | "end", by: number) => void; onChange: (c: SceneChange) => void; onTake: (t: SceneTake) => void;
}) {
  const t = chosen(scene, edit), out = !t.clips.length, takes = [...takesOf(scene)].sort((a, b) => a.start - b.start);
  const first = t.shots[0]?.start ?? t.start, last = t.shots.at(-1)?.end ?? t.end;
  const frame = (at_: number) => <img src={at(slug, `frame?at=${at_.toFixed(1)}`)} alt="" loading="lazy" onError={noFrame} />;
  return (
    <article className={`scene${open ? " open" : ""}${here ? " here" : ""}${out ? " out" : ""}`}>
      <button type="button" className="face" aria-expanded={open} onClick={onOpen}>
        {frame(first + 0.3)}<b>{n}</b>
        <span className="said">{out ? scene.script_text : t.words.map(w => w.text).join(" ")}</span>
        <span className="soft">{out ? "Left out" : minutes(seconds)}</span>
      </button>
      {open && <div className="inside">
        {!out && <div className="ends">
          {([["start", "Starts", first + 0.1], ["end", "Ends", last - 0.1]] as const).map(([side, name, when]) => (
            <div key={side}>{frame(when)}<b>{name}</b>
              <button type="button" className="small" onClick={() => onStep(side, -0.25)}>Earlier</button><button type="button" className="small" onClick={() => onStep(side, 0.25)}>Later</button></div>
          ))}
        </div>}
        {takes.length > 1 && <>
          <h3>{takes.length} takes of this scene</h3>
          <ul className="takes">{takes.map((x, i) => {
            const mine = !out && x.take === t.take, long = length(clipsOf(scene, x, speedOf(scene, edit, x)));
            return (
              <li key={x.take} className={mine ? "mine" : ""}>
                <button type="button" className="see" aria-label={`Watch take ${i + 1}`} onClick={() => onTake(x)}>{frame(x.start + 0.6)}<Icon name="play" /></button>
                {mine ? <span className="good"><Icon name="tick" />In use</span> : <button type="button" className="small" aria-label={`Use this, take ${i + 1}`} onClick={() => onChange(x.take === t.take ? leave(scene, edit) : { do: "take", scene: scene.id, take: x.take })}>Use this</button>}
                <span className="soft">{why(x) ?? (long > 0 && minutes(long))}</span>
              </li>
            );
          })}</ul>
        </>}
        <button type="button" className="quiet" onClick={() => onChange(leave(scene, edit))}>{out ? "Put this scene back" : "Leave this scene out"}</button>
      </div>}
    </article>
  );
}
