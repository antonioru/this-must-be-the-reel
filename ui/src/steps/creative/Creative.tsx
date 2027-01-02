import { Badge, Button, Card, Group, Modal, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import { IconArrowBackUp, IconArrowLeft, IconArrowRight, IconBulb, IconCheck, IconMusic, IconPlus } from "@tabler/icons-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, at } from "../../api";
import wand8bit from "../../art/wand-8-bit.png";
import wand from "../../art/wand.svg";
import { useHands } from "../../claude";
import { assetOf, blamed, body, cards, fresh, homeOf, isArticle, keep, kindOf, made, open, putBack, rekeyed, remove, same, say, takeBack, title, undone, wantedOf, type Card as Idea, type Doc } from "./doc";
import { heardIn, laidOut } from "./laid";
import { News, useNews } from "./News";
import { busy, failure, useJobsNow } from "../../jobs";
import { useReel } from "../../reel";
import { follow, go, setGuard, stagePath } from "../../route";
import { Queue } from "../../saving";
import { editList, load, type Film } from "../scenes/edit";
import { noFrame } from "../upload/start";
import type { Creative as Answer, CreativeChange, IconStyle, Job, SoundEffect, Wanted } from "../../types";
import { Hint, Write } from "../../components/Claude";
import { Fold } from "../../components/Fold";
import { minutes } from "../../components/format";
import { Thumb } from "../../components/Frame";
import { useKeys } from "../../components/keys";
import { OneOf } from "../../components/OneOf";
import { Picture } from "../../components/Picture";
import { Viewer, type Handle } from "../../components/Viewer";
import { Notice, Opening, Wizard } from "../../components/Wizard";
import { Working } from "../upload/Upload";

/** The styles that icons can have: what each is called, and this step's wand drawn in it. */
const STYLES: Record<IconStyle, [name: string, art: string]> = { hand: ["Hand-drawn", wand], "8-bit": ["8-bit", wand8bit] };
const Style = ({ value, onChange }: { value: IconStyle; onChange: (style: IconStyle) => void }) => (
  <OneOf label="Icon style" cols={2} value={value} onChange={onChange} of={(Object.keys(STYLES) as IconStyle[]).map(id => ({ id, name: STYLES[id][0], picture: <img src={STYLES[id][1]} alt="" /> }))} />
);

/** What Claude is at while it makes the ideas, as its requests say it. Until it has begun: how the user calls it, when nobody hears the page. */
function At({ job, heard }: { job: Job; heard: boolean }) {
  const now = job.detail;
  if (now === "waiting for Claude" && !heard) return <Write why="Claude is not at work on this yet." say="Make the ideas for my video" />;
  if (now === "quiet") return <Write why="Claude has been quiet for a while. It may still be thinking." say="How far are the ideas for my video?" />;
  return now && <Text c="dimmed" aria-live="polite">{now === "waiting for Claude" ? "Asking Claude in the chat…" : /^Claude/.test(now) ? now : `Claude is ${now}`}</Text>;
}

/** Step 3: what goes on top. Claude proposes it, the user looks through it and says what to change. */
export function Creative() {
  const { slug, detail } = useReel(), { jobs, running, heard, refresh } = useJobsNow(), [opened, setOpened] = useState(false);
  const [data, setData] = useState<{ film: Film; c: Answer; n: number; why?: string } | null>(null), [error, setError] = useState<string | null>(null), [asked, setAsked] = useState<string | null>(null);
  const job = jobs?.creative, on = job?.state === "running", n = useRef(0);
  const pending = !on && !!asked && Date.parse(asked) > Date.parse(job?.started ?? "1970"); // started, not seen at work yet
  const [picked, setPicked] = useState<IconStyle | null>(null), style = [picked, job?.options.icons, data?.c.report?.icons].find((s): s is IconStyle => !!s && s in STYLES) ?? "hand";
  const news = useNews(slug);
  const read = useCallback(async (why?: string) => { // why: what the new review says first
    try {
      const [film, c] = await Promise.all([load(slug), api.creative(slug)]);
      setData({ film, c, n: ++n.current, why });
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, [slug]);
  useEffect(() => { on ? setData(null) : read(); if (!on) news.read(); }, [on, read]); // what a run brought is another review

  const start = async () => {
    setError(null);
    try { setAsked((await api.start(slug, "creative", { icons: style })).started); refresh(); } catch (e) { setError((e as ApiError).message); }
  };
  const stop = async () => { try { await api.stop(slug, "creative"); } catch (e) { setError((e as ApiError).message); } refresh(); };
  const notice = error && <Notice text={error} onClose={() => setError(null)} />, back = <Button component="a" variant="default" href={stagePath(slug, "scenes")} onClick={follow} leftSection={<IconArrowLeft size={18} />}>Scenes</Button>;

  if (on || pending) return (
    <Wizard stage="creative" detail={detail} notice={notice} back={back} title="Coming up with the fun part" preview={<Thumb slug={slug} />}
      about="Claude works on it beside your chat. You can do something else meanwhile: it goes on by itself, and then you look through the ideas.">
      <Working kind="creative" job={on ? job : null} label="Coming up with the fun part" usually="Usually 10 to 15 minutes" now={on && <At job={job} heard={heard} />} onStop={stop} />
    </Wizard>
  );
  if (!data || !job) return <Opening stage="creative" detail={detail} back={back} error={error} onAgain={() => { setError(null); read(); }} />;
  const { film, c } = data, waits = busy(running?.kind === "check" ? null : running);
  // "Claude stopped": of a version that started a Claude of its own, on an account that need not be the user's
  const wrong = ["failed", "interrupted"].includes(job.state) && !job.error?.startsWith("Claude stopped:") ? failure(job) : null;
  if (!opened && !c.report && !c.overlays.length && !c.effects.length) return (
    <Wizard stage="creative" detail={detail} notice={notice || (wrong && <Notice text={wrong} />)} back={back} title="Now comes the fun part" preview={<Plain film={film} onFail={setError} />}
      about="Claude watches your video and finds the moments for memes, emojis, icons, animations and sounds. You see every idea before it goes in."
      next={<Group gap="xs" justify="flex-end"><Button component="a" variant="default" href={stagePath(slug, "export")} onClick={follow}>Skip this step</Button><Button size="md" disabled={!!waits} onClick={start}>Analyze</Button></Group>}>
      <Lend open={() => setOpened(true)} reload={news.read} />
      <Card><Style value={style} onChange={setPicked} /></Card>
      <Card>
        <Title order={2}>Do you talk about the news? <small>optional</small></Title>
        <Text c="dimmed" mb="sm">Paste the links to the articles. Each one shows on a split screen while you speak about it, with the words that matter marked.</Text>
        <News news={news} heard={heard} />
      </Card>
      <Text c="dimmed">{waits ?? "It takes 10 to 15 minutes. Claude works on it beside your chat, and you can do something else meanwhile."}</Text>
    </Wizard>
  );
  return <Review key={data.n} film={film} first={c} waits={waits} wrong={data.why ?? wrong ?? error} style={style} news={news} onStyle={setPicked} onAgain={start} onReload={read} />;
}
/** Before there are any ideas, Claude can add the first ones all the same: that opens the list. */
const Lend = ({ open, reload }: { open: () => void; reload: () => unknown }) => { useHands({ stage: "creative", open, reload }); return null; };
/** The video as it is before any idea is in it. */
function Plain({ film: { S, edit }, onFail }: { film: Film; onFail: (text: string) => void }) {
  const viewer = useRef<Handle>(null), list = useMemo(() => editList(S, edit), [S, edit]);
  useKeys({ " ": () => viewer.current?.toggle() });
  return <Viewer ref={viewer} S={S} list={list} color={edit.color} sound={edit.sound} onFail={onFail} />;
}

const both = (d: Doc) => [...d.overlays, ...d.effects];
/** A list that stays in this browser. */
function useKept<T>(name: string): [T[], (list: T[]) => void] {
  const [list, setList] = useState<T[]>(() => { try { return JSON.parse(localStorage.getItem(name) ?? "[]"); } catch { return []; } });
  return [list, l => { setList(l); try { localStorage.setItem(name, JSON.stringify(l)); } catch { /* until the page closes */ } }];
}

function Review({ film: { S, edit }, first, waits, wrong, style, news, onStyle, onAgain, onReload }: {
  film: Film; first: Answer; waits: string | null; wrong: string | null; style: IconStyle; news: ReturnType<typeof useNews>;
  onStyle: (style: IconStyle) => void; onAgain: () => void; onReload: (why: string) => void;
}) {
  const { slug, detail, reload } = useReel(), { jobs, running, heard: hears, refresh } = useJobsNow();
  const [doc, setDoc] = useState(() => open(first)), [saved, setSaved] = useState(() => ({ c: first, doc })), [steps, setSteps] = useState(0);
  const [wants, setWants] = useKept<Wanted>(`wants:${slug}`), [given, setGiven] = useKept<string>(`given:${slug}`);
  const [saving, setSaving] = useState<boolean | null>(false), [error, setError] = useState<string | null>(wrong), [current, setCurrent] = useState<number | null>(null), [again, setAgain] = useState(false);
  const viewer = useRef<Handle>(null!), history = useRef<Doc[]>([]), refused = useRef<string | null>(null), latest = useRef({ doc, saved }); // latest: for what runs later than it was drawn
  const { c } = saved, { check, report } = c;

  // ---------- changing, and saving by itself ----------

  const show = (next: Doc) => setDoc(latest.current.doc = next);
  const accept = (c: Answer, is: Doc) => setSaved(latest.current.saved = { c, doc: is });
  /** The server refused some of it: that goes back to what it was, and the rest is saved without it. */
  const refuse = (sent: Doc, e: ApiError) => {
    const was = latest.current.saved.doc, found = blamed(sent, was, e.entries ?? []), old = found.find(f => f.old), now = fresh(sent, was);
    const which = old || !found.length ? now : new Set(found.map(f => f.id));
    let next = takeBack(latest.current.doc, was, which);
    if (!which.size || (old && fresh(next, was).size)) next = was; // what is left could not be saved either
    history.current = history.current.map(h => takeBack(h, was, which));
    setError(refused.current = old ? `“${title(both(sent).find(x => x.id === old.id)!.entry)}” does not work any more. Remove it first.` : found[0]?.error ?? e.message);
    show(next);
  };
  const send = useRef(async () => true), queue = useRef<Queue>(null!);
  send.current = async () => {
    for (;;) {
      const sent = latest.current.doc, { c, doc: was } = latest.current.saved;
      if (same(sent, was)) { setSaving(false); return true; }
      try {
        const answer = await api.saveCreative(slug, body(sent, c.rev)), is = open(answer, sent);
        accept(answer, is);
        show(rekeyed(latest.current.doc, sent, is));
        setSaving(queue.current.waiting);
        reload();
        return true;
      } catch (e) {
        const x = e as ApiError;
        if (x.code === "refused") { refuse(sent, x); continue; }
        setError(refused.current = x.message);
        setSaving(null); // it could not be saved
        if (x.code === "changed_elsewhere") { show(was); onReload(x.message); }
        return false;
      }
    }
  };
  queue.current ??= new Queue(() => send.current(), 400);
  const decide = (next: Doc) => {
    if (same(next, latest.current.doc)) return;
    history.current.push(latest.current.doc);
    setSteps(history.current.length);
    setError(null); setSaving(true);
    show(next);
    queue.current.put();
  };
  const undo = () => {
    const was = history.current.pop();
    if (!was) return;
    setSteps(history.current.length);
    setError(null); setSaving(true);
    show(undone(latest.current.doc, was));
    queue.current.put();
  };
  const make = async (changes: CreativeChange[]): Promise<string | null> => {
    const was = both(latest.current.doc), asks = changes.filter(c => c.do === "picture");
    if (asks.length) setWants([...wants.filter(w => !asks.some(a => a.name === w.name)), ...asks]);
    refused.current = null;
    if (changes.some(c => c.do === "undo")) undo();
    decide(made(latest.current.doc, latest.current.saved.c.check, changes.filter(c => c.do !== "undo" && c.do !== "picture")));
    due.current = changes.some(c => ["change", "add", "back"].includes(c.do)) ? both(latest.current.doc).find(x => !was.includes(x))?.id ?? null : null;
    await queue.current.flush();
    return refused.current;
  };
  const due = useRef<number | null>(null); // what Claude changed: it is played once it is drawn
  const tried = useRef(false);
  useEffect(() => {
    const q = queue.current, warn = (e: BeforeUnloadEvent) => { if (q.waiting || q.busy) { e.preventDefault(); e.returnValue = ""; } };
    setGuard(async on => { if (await q.flush() || tried.current) { setGuard(null); on(); } else tried.current = true; }); // what cannot be saved is said once
    addEventListener("beforeunload", warn);
    return () => { q.stop(); setGuard(null); removeEventListener("beforeunload", warn); };
  }, []);

  // ---------- the check draws what changed, and all of it when the scenes did ----------

  const need = both(doc).length > 0 && (c.check_stale || !!check?.overlays.some(x => !x.frame) || !!check?.sounds.some(x => !x.media));
  const looked = useRef(jobs!.check.ended), checked = useRef<string | null>(null), drawing = running?.kind === "check" && running.project === slug, ended = jobs!.check.ended;
  useEffect(() => { // it has ended: how it stands now
    if (ended === looked.current) return;
    looked.current = ended;
    queue.current.idle().then(() => api.creative(slug)).then(now => {
      if (now.rev !== latest.current.saved.c.rev) return;
      accept(now, latest.current.saved.doc);
      const x = cards(latest.current.doc, now.check).find(k => k.id === due.current || k.sounds.some(s => s.id === due.current));
      if (x && x.state !== "removed") watch(x);
    }).catch((e: ApiError) => setError(e.message));
  }, [ended, slug]);
  useEffect(() => { // once for each edit: one that failed is not tried for ever
    if (!need || running || saving || checked.current === c.rev || ended !== looked.current) return;
    checked.current = c.rev;
    api.start(slug, "check").then(refresh, (e: ApiError) => { if (e.code === "busy") checked.current = null; else setError(e.message); });
  }, [need, running, saving, c.rev, ended, slug, refresh]);

  // ---------- the page ----------

  const list = useMemo(() => editList(S, edit), [S, edit]), pictures = useRef(new Map<number, string>()), frames = useRef(new Map<number, string>());
  const laid = useMemo(() => laidOut(slug, doc.overlays, check, pictures.current), [slug, doc, check]), heard = useMemo(() => heardIn(slug, doc.effects, check), [slug, doc, check]);
  const deck = useMemo(() => cards(doc, check), [doc, check]), here = deck.filter(x => x.state !== "removed"), gone = deck.filter(x => x.state === "removed"), todo = here.filter(x => x.state === "todo");
  const drawn = useMemo(() => new Set((report?.added ?? []).filter(a => a.made_by).map(a => a.name)), [report]), card = here.find(x => x.id === current) ?? null;
  const frame = (x: Idea): string | null => {
    const key = x.overlay?.key, shown = check?.overlays.find(o => o.key === key);
    const f = x.overlay && isArticle(x.overlay.entry) ? shown?.frame_end ?? shown?.frame : shown?.frame; // once it is marked
    if (f) frames.current.set(x.id, at(slug, `media/${f}?made=${encodeURIComponent(check!.made_at)}`));
    else if (key && x.state === "removed" && !frames.current.has(x.id)) frames.current.set(x.id, at(slug, `media/check/${key}.jpg`));
    return frames.current.get(x.id) ?? null;
  };
  const watch = (x: Idea) => { due.current = null; setCurrent(x.id); if (x.start !== null) viewer.current.play(Math.max(0, x.start - 0.8), x.end! + 0.6); };
  const keepAll = () => decide(todo.reduce((d, x) => keep(d, x), latest.current.doc));
  const next = async () => { if (todo.length) keepAll(); if (await queue.current.flush()) { setGuard(null); go(stagePath(slug, "export")); } };
  // files that only the user has: what Claude asks for now, and what its last run did
  const asks = [...wants, ...(report?.asks ?? []).filter(a => a.kind !== "clip" && !given.includes(a.name)).map(wantedOf)];
  const settle = (w: Wanted) => (wants.includes(w) ? setWants(wants.filter(x => x !== w)) : setGiven([...given, w.name]));
  const give = async (w: Wanted, f: File) => {
    try {
      const asset = assetOf(await api.addToLibrary(homeOf(w), f, w.name)), like = latest.current.doc.effects.find(s => latest.current.doc.overlays.some(({ entry: o }) => o.type === "icon" && o.asset === s.entry.overlay))?.entry;
      const its = w.sound ?? ("type" in w.entry && w.entry.type === "icon" ? like : undefined); // an icon comes in with a sound, as the others do
      const wrong = w.entry.words || w.entry.at !== undefined ? await make([{ do: "add", entry: { ...w.entry, asset } as never }, ...(its ? [{ do: "add" as const, entry: { ...its, overlay: asset, nth: 1, by: "user" } as SoundEffect }] : [])])
        : `${w.name} is in your library now. Tell Claude in the chat where you want it.`;
      if (wrong) setError(wrong);
      settle(w);
    } catch (e) {
      setError((e as ApiError).message);
    }
  };
  useHands({ stage: "creative", ready: () => queue.current.flush(), make: c => make(c as CreativeChange[]), reload: news.read,
    about: () => { const w = viewer.current.now(); return { ...(w && { at: w.source }), ...(card && { key: (card.overlay ?? card.sounds[0]).key }) }; } });
  const shows = (url: string) => here.find(x => x.overlay?.entry.note.includes(url));
  useKeys({ " ": () => viewer.current.toggle(), "mod+z": undo });
  useEffect(() => { document.getElementById(`idea-${current}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [current]);

  return (
    <Wizard stage="creative" detail={detail} notice={(detail.problem || error) && <Notice text={detail.problem?.text ?? error!} onClose={detail.problem ? undefined : () => setError(null)} />}
      title={here.length === 1 ? "One idea" : here.length ? `${here.length} ideas` : "No ideas yet"}
      about={here.length ? "Tap an idea to see its moment in the video. Keep what you like, and remove the rest." : "Have Claude look for some, or say in the chat what you want to see."}
      status={drawing ? "Updating the preview…" : saving ? "Saving…" : steps && !error && saving !== null ? "Saved" : ""}
      back={<Button variant="default" disabled={!steps} onClick={undo} leftSection={<IconArrowBackUp size={18} />}>Undo</Button>}
      next={<Button size="md" onClick={next} rightSection={<IconArrowRight size={18} />}>Next: export</Button>}
      preview={<Viewer ref={viewer} S={S} list={list} color={edit.color} sound={edit.sound} laid={laid} heard={heard} onFail={setError} />}>
      <Group gap="xs">
        {todo.length > 0 && <Button variant="light" onClick={keepAll} leftSection={<IconCheck size={18} />}>Keep all</Button>}
        <Button variant="light" disabled={!!waits} title={waits ?? undefined} onClick={() => setAgain(true)} leftSection={<IconPlus size={18} />}>More ideas</Button>
      </Group>
      <Hint like={card ? ["make it bigger", "add a subtle sound to it"] : ["add a funny emoji here", "fewer pictures, please"]} />
      {asks.length > 0 && <Fold title={`Claude asks you for ${asks.length === 1 ? "one file" : `${asks.length} files`}`} note="Logos and memes that it could not find by itself" open={wants.length > 0}>
        <ul className="asks">{asks.map(a => <li key={a.name}><div><b>{a.name}</b><Text size="sm" c="dimmed">{a.entry.words ? `For when you say “${a.entry.words === a.entry.words.toUpperCase() ? a.entry.words.toLowerCase() : a.entry.words}”` : "To use where it fits"}</Text></div>
          <Picture search={a.search} sound={!("type" in a.entry)} onFile={f => give(a, f)} onSkip={() => settle(a)} /></li>)}</ul></Fold>}
      <Fold title="News articles" note="Paste a link, and it shows on a split screen while you speak about it" open={news.links.length > 0}>
        <News news={news} heard={hears} find={shows} onWatch={watch} /></Fold>
      <ul className="ideas">{here.map(x => <Moment key={x.id} x={x} kind={kindOf((x.overlay ?? x.sounds[0]).entry, drawn)} src={frame(x)} open={x.id === current} onOpen={() => watch(x)}
        onKeep={() => decide(keep(latest.current.doc, x))} onRemove={() => { if (x.id === current) setCurrent(null); decide(remove(latest.current.doc, x)); }} />)}</ul>
      {gone.length > 0 && <Fold title={`Removed (${gone.length})`}>
        <ul className="ideas">{gone.map(x => <Moment key={x.id} x={x} kind={kindOf((x.overlay ?? x.sounds[0]).entry, drawn)} src={frame(x)} open={false} onBack={() => decide(putBack(latest.current.doc, x, deck))} />)}</ul></Fold>}
      <Modal title="More ideas?" opened={again} onClose={() => setAgain(false)}>
        <Stack>
          <Text>What you kept stays. The ideas you did not decide on make room for new ones. It takes 10 to 15 minutes, and Claude works on it beside your chat.</Text>
          <Style value={style} onChange={onStyle} />
          <Group justify="space-between"><Button variant="default" data-autofocus onClick={() => setAgain(false)}>Not now</Button>
            <Button onClick={async () => { setAgain(false); if (await queue.current.flush()) onAgain(); }}>Analyze again</Button></Group>
        </Stack>
      </Modal>
    </Wizard>
  );
}

function Moment({ x, kind, src, open, onOpen, onKeep, onRemove, onBack }: {
  x: Idea; kind: string; src: string | null; open: boolean; onOpen?: () => void; onKeep?: () => void; onRemove?: () => void; onBack?: () => void;
}) {
  const e = (x.overlay ?? x.sounds[0]).entry, name = title(e), wrong = x.refused ?? x.leftOut;
  return (
    <Card component="li" id={`idea-${x.id}`} className={`idea${open ? " open" : ""}${onBack ? " out" : ""}`} padding="xs">
      <span className="shot">{src ? <img src={src} alt="" loading="lazy" onError={noFrame} /> : x.overlay ? <IconBulb size={28} /> : <IconMusic size={28} />}<Badge variant="white" c="dimmed" fz={12} fw={600} tt="none">{kind}</Badge></span>
      <UnstyledButton className="name" disabled={!onOpen} aria-pressed={open} onClick={onOpen}>{name}</UnstyledButton>
      <Text size="sm" c="dimmed">{[x.start !== null && minutes(x.start), x.overlay && x.sounds.length > 0 && "with sound"].filter(Boolean).join(" · ")}</Text>
      {wrong && <Text size="sm" c="red.9">{x.refused ? "This one does not work any more." : "Its moment is not in the video any more."}</Text>}
      {open && say(x.note) && <Text size="sm">{say(x.note)}</Text>}
      <Group gap={6} grow className="does">
        {onBack ? <Button variant="light" size="xs" onClick={onBack}>Put back</Button> : <>
          {x.state === "kept" ? <span className="good"><IconCheck size={16} />Kept</span> : <Button variant="light" size="xs" aria-label={`Keep ${name}`} onClick={onKeep}>Keep</Button>}
          <Button variant="light" color="gray" size="xs" aria-label={`Remove ${name}`} onClick={onRemove}>Remove</Button></>}
      </Group>
    </Card>
  );
}
