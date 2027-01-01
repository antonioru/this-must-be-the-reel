import { Accordion, Button, Group, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import { IconArrowBackUp, IconArrowRight, IconCheck, IconPalette, IconPlayerPlayFilled, IconWaveSine } from "@tabler/icons-react";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { api, ApiError, at } from "../../api";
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
import { useKeys } from "../../components/keys";
import { Slider } from "../../components/Slider";
import { Viewer, type Handle, type Now } from "../../components/Viewer";
import { Notice, Opening, Wizard } from "../../components/Wizard";

/** Step 2: which take of each scene plays, where it is cut, how fast it is, the colour and the smoothness. */
export function Scenes() {
  const { slug, detail } = useReel(), [film, setFilm] = useState<Film | null>(null), [error, setError] = useState<string | null>(null);
  const open = useCallback(() => { setError(null); load(slug).then(setFilm, e => setError(e.message)); }, [slug]);
  useEffect(open, [open]);
  if (film) return <Editor first={film} />;
  return (
    <Wizard stage="scenes" detail={detail} notice={error && <Notice text={error}><Button variant="default" size="xs" onClick={open}>Try again</Button></Notice>}>
      {!error && <Opening what="Opening your scenes…" />}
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
  const hear = (id: string) => { const s = spans(latest.current.S, latest.current.edit).find(x => x.scene.id === id); if (s) watch(s.from, s.to - 0.05); }; // one scene, and not into the next
  /** Makes the changes, and plays the spot of the first as it is now. */
  const makeAndSee = async (list: SceneChange[]): Promise<string | null> => {
    const wrong = await make(list), c = list.find(c => "scene" in c || "start" in c), { S, edit } = latest.current;
    if (wrong || !c) return wrong;
    if ("scene" in c) {
      const s = spans(S, edit).find(x => x.scene.id === c.scene);
      if (s) c.do === "speed" ? hear(c.scene) : c.do === "trim" && c.end != null ? watch(s.to - 2, s.to + 0.8) : watch(s.from - 0.8, s.from + 2);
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
    <Wizard stage="scenes" detail={detail} busy={again} title={<>Your scenes <small>{minutes(length(list))}</small></>}
      about="Watch the video, and open a scene to use another take, to start or end it elsewhere, to change its speed, or to leave it out."
      status={again ? `Correcting the captions…${job?.kind === "analyze" ? ` ${Math.round(100 * where(job).share)}%` : ""}` : saving ? "Saving…" : steps && !error && saving !== null ? "Saved" : ""}
      notice={(detail.problem || error) && <Notice text={detail.problem?.text ?? error!} onClose={detail.problem ? undefined : () => setError(null)} />}
      back={<Button variant="default" disabled={!steps} onClick={undo} leftSection={<IconArrowBackUp size={18} />}>Undo</Button>}
      next={<Button size="md" disabled={again} onClick={next} rightSection={<IconArrowRight size={18} />}>Next: {detail.single ? "export" : "creative"}</Button>}
      preview={<Viewer ref={viewer} S={S} list={list} color={edit.color} sound={edit.sound} graded={graded} onNow={setNow} onFail={setError}>
        <Button variant="light" onClick={() => setDialog("color")} leftSection={<IconPalette size={18} />}>Color</Button>
        <Button variant="light" onClick={() => setDialog("smooth")} leftSection={<IconWaveSine size={18} />}>Smoothness</Button>
      </Viewer>}>
      {!detail.single && <Hint like={open ? ["this scene ends too early", "zoom in a bit here"] : ["remove the long silences", "this cut feels abrupt"]} />}
      <Accordion className="scenes" value={open} onChange={id => { setOpen(id); const s = all.find(x => x.scene.id === id); if (s && s.to > s.from) viewer.current.show(s.from); }}>
        {all.map(({ scene, from, to }, i) => <Fragment key={scene.id}>
          {from > 0 && to > from && <Button className="cut" variant="subtle" color="gray" size="compact-sm" onClick={() => watch(from - 1.8, from + 1.8)} leftSection={<IconPlayerPlayFilled size={12} />}>Watch this cut</Button>}
          <SceneCard slug={slug} n={i + 1} scene={scene} edit={edit} here={now?.scene === scene.id} seconds={to - from} fastest={S.max_speed}
            onStep={(side, by) => step(scene, side, by)} onChange={c => makeAndSee([c])}
            onSpeed={speed => change([{ do: "speed", scene: scene.id, speed }], `speed ${scene.id}`)} onHear={() => hear(scene.id)}
            onTake={t => viewer.current.take(clipsOf(scene, t, speedOf(scene, edit, t)))} />
        </Fragment>)}
      </Accordion>
      <ColorDialog opened={dialog === "color"} {...play} value={edit.color} still={still} graded={graded} onGraded={setGraded}
        onChange={(values, step) => { setGraded(true); change([{ do: "color", values: values as Record<string, number> }], step); }} onClose={() => { setDialog(null); setGraded(true); }} />
      <SmoothDialog opened={dialog === "smooth"} {...play} value={edit.shots.smoothness} onChange={(values, step) => change([{ do: "smoothness", values: values as Record<string, number> }], step)} onClose={() => setDialog(null)} />
    </Wizard>
  );
}

const why = (t: SceneTake) => (!t.reason ? null : t.reason.startsWith("incomplete") ? "Not complete" : t.reason[0].toUpperCase() + t.reason.slice(1));

function SceneCard({ slug, n, scene, edit, here, seconds, fastest, onStep, onChange, onSpeed, onHear, onTake }: {
  slug: string; n: number; scene: Scene; edit: Edit; here: boolean; seconds: number; fastest: number;
  onStep: (side: "start" | "end", by: number) => void; onChange: (c: SceneChange) => void; onSpeed: (speed: number) => void; onHear: () => void; onTake: (t: SceneTake) => void;
}) {
  const t = chosen(scene, edit), speed = speedOf(scene, edit), out = !t.clips.length, takes = [...takesOf(scene)].sort((a, b) => a.start - b.start);
  const first = t.shots[0]?.start ?? t.start, last = t.shots.at(-1)?.end ?? t.end;
  const frame = (at_: number) => <img src={at(slug, `frame?at=${at_.toFixed(1)}`)} alt="" loading="lazy" onError={noFrame} />;
  return (
    <Accordion.Item value={scene.id} id={scene.id} className={`${here ? "here " : ""}${out ? "out" : ""}`}>
      <Accordion.Control icon={<span className="still">{frame(first + 0.3)}<b>{n}</b></span>}>
        <span className="said">{out ? scene.script_text : t.words.map(w => w.text).join(" ")}</span>
        <Text span size="sm" c="dimmed">{out ? "Left out" : minutes(seconds)}</Text>
      </Accordion.Control>
      <Accordion.Panel keepMounted={false}>
        <Stack gap="md" align="start">
          {!out && <div className="ends">
            {([["start", "Starts", first + 0.1], ["end", "Ends", last - 0.1]] as const).map(([side, name, when]) => (
              <Group key={side} gap="sm" wrap="nowrap">{frame(when)}
                <Stack gap={6}><b>{name}</b>
                  <Button variant="light" color="gray" size="xs" onClick={() => onStep(side, -0.25)}>Earlier</Button><Button variant="light" color="gray" size="xs" onClick={() => onStep(side, 0.25)}>Later</Button></Stack></Group>
            ))}
          </div>}
          {takes.length > 1 && <>
            <Title order={3}>{takes.length} takes of this scene</Title>
            <ul className="takes">{takes.map((x, i) => {
              const mine = !out && x.take === t.take, long = length(clipsOf(scene, x, speedOf(scene, edit, x)));
              return (
                <li key={x.take} className={mine ? "mine" : ""}>
                  <UnstyledButton className="see" aria-label={`Watch take ${i + 1}`} onClick={() => onTake(x)}>{frame(x.start + 0.6)}<IconPlayerPlayFilled size={14} /></UnstyledButton>
                  {mine ? <span className="good"><IconCheck size={16} />In use</span> : <Button variant="light" size="xs" aria-label={`Use this, take ${i + 1}`} onClick={() => onChange(x.take === t.take ? leave(scene, edit) : { do: "take", scene: scene.id, take: x.take })}>Use this</Button>}
                  <Text span size="sm" c="dimmed">{why(x) ?? (long > 0 && minutes(long))}</Text>
                </li>
              );
            })}</ul>
          </>}
          {!out && <Slider name="Speed" says={`${speed}×${speed === t.speed ? " automatic" : ""}`} from="1×" to={`${fastest}×`} min={1} max={fastest} step={0.01} value={speed} onChange={onSpeed} onLetGo={onHear} />}
          <Group gap="xs">
            <Button variant="light" color="gray" size="xs" onClick={() => onChange(leave(scene, edit))}>{out ? "Put this scene back" : "Leave this scene out"}</Button>
            {!out && speed !== t.speed && <Button variant="light" color="gray" size="xs" onClick={() => onChange({ do: "speed", scene: scene.id, speed: t.speed })}>Automatic speed</Button>}
          </Group>
        </Stack>
      </Accordion.Panel>
    </Accordion.Item>
  );
}
