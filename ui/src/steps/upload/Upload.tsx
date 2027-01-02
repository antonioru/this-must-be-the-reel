import { Button, Card, Group, Modal, NativeSelect, Stack, Text, Textarea, ThemeIcon, Timeline, Title, UnstyledButton } from "@mantine/core";
import { IconArrowRight, IconCheck, IconCloudUpload, IconFileText, IconMovie } from "@tabler/icons-react";
import { useCallback, useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { api, ApiError, at } from "../../api";
import { coming, failure, found, next, OTHER_LANGUAGE, prepares, STEPS, stepsOf, useJobsNow, where } from "../../jobs";
import { useReel } from "../../reel";
import { follow, go, stagePath } from "../../route";
import { about, decode, isScript, left, noFrame, plain, remarksIn, stands } from "./start";
import type { Card as Mine, Job, Kind, NewProject, Projects, RecordingCheck } from "../../types";
import { Choose } from "../../components/Choose";
import { Fold } from "../../components/Fold";
import { bytes, minutes } from "../../components/format";
import { Frame, Thumb } from "../../components/Frame";
import { HowFar, Notice, Wizard } from "../../components/Wizard";

type Video = { file: File; sent: number; check: RecordingCheck | null; error: string | null; stop: () => void };

const names = new Intl.DisplayNames(["en"], { type: "language" }), called = (language: string) => names.of(language)!;
/** Nobody has tried it yet with a real video of somebody who speaks it. */
const beta = (language: string) => language !== "en";

const remember = (language: string) => { try { localStorage.setItem("language", language); } catch { /* until the page closes */ } };
const remembered = () => { try { return localStorage.getItem("language") ?? "en"; } catch { return "en"; } };

/** The languages, and whether the tool that understands each is on this computer. */
function useLanguages(): Projects["languages"] {
  const { running } = useJobsNow(), [languages, set] = useState<Projects["languages"]>({});
  useEffect(() => { api.projects().then(p => set(p.languages), () => {}); }, [running?.kind]); // a download can have ended
  return languages;
}

const Languages = ({ value, all, onChange }: { value: string; all: Projects["languages"]; onChange: (language: string) => void }) => (
  <NativeSelect label="You speak" value={value} onChange={e => onChange(e.target.value)}
    data={[...new Set(["en", value, ...Object.keys(all)])].sort((a, b) => +(b === "en") - +(a === "en") || called(a).localeCompare(called(b)))
      .map(l => ({ value: l, label: `${called(l)}${beta(l) ? " (beta)" : ""}` }))} />
);

/** `language` null: nothing is asked. */
const Download = ({ language, onYes, onNo }: { language: string | null; onYes: () => void; onNo: () => void }) => (
  <Modal opened={!!language} onClose={onNo} title={language && `${called(language)} needs a download`}>
    {language && <>
      <Text>To understand {called(language)}, the app downloads 0.7 GB, once. The same download is for all the languages in the list, except English.</Text>
      <Group justify="space-between" mt="lg"><Button variant="default" data-autofocus onClick={onNo}>Cancel</Button><Button onClick={onYes}>Download</Button></Group>
    </>}
  </Modal>
);

/** What is spoken in the new video: English, or what was chosen last. A language whose tool is not on this computer yet is chosen once its download is agreed to. */
function useLanguage(onError: (text: string) => void) {
  const { running, job, refresh } = useJobsNow(), getting = running?.kind === "models" && job?.options.language !== "en" ? job : null, was = useRef(false);
  const all = useLanguages(), [language, setLanguage] = useState(remembered), [asking, setAsking] = useState<string | null>(null);
  const set = (l: string) => { setAsking(null); setLanguage(l); remember(l); };
  useEffect(() => { // a download that failed is told here, while no video is open that needs it
    if (was.current && !running) api.models().then(j => { if (j.state === "failed") onError(failure(j)); }, () => {});
    was.current = running?.kind === "models";
  }, [running]);
  return {
    language, here: !!all[language], agreed: language === "en" || !!all[language] || !!getting,
    list: (
      <Card>
        <Languages value={language} all={all} onChange={l => (l === "en" || all[l] || getting ? set(l) : setAsking(l))} />
        {getting ? <Stack gap="xs" mt="sm" align="start"><HowFar share={where(getting).share} label="Downloading" />
            <Text size="sm" c="dimmed">Downloading what understands {called(language)}, {Math.round(where(getting).share * 100)}%. You can go on meanwhile.</Text>
            <Button variant="light" color="gray" size="xs" onClick={() => api.stopModels().then(refresh, e => onError(e.message))}>Stop</Button></Stack>
          : beta(language) && <Text size="sm" c="dimmed" mt="xs">Nobody has tried {called(language)} with a real video yet, so look over the captions before you post.</Text>}
        <Download language={asking} onNo={() => setAsking(null)}
          onYes={() => { const l = asking!; set(l); api.startModels(l).then(refresh, (e: ApiError) => { if (e.code !== "busy") onError(e.message); }); }} />
      </Card>
    ),
  };
}

/** Step 1, a new video: it is uploaded as soon as it is chosen. */
export function Upload() {
  const [video, setVideo] = useState<Video | null>(null), [script, setScript] = useState<NonNullable<NewProject["script"]> | null>(null);
  const [pasting, setPasting] = useState(false), [over, setOver] = useState(false), [wanted, setWanted] = useState(false), [error, setError] = useState<string | null>(null);
  const [mine, setMine] = useState<Mine[]>([]);
  useEffect(() => { api.projects().then(p => setMine(p.projects), e => setError(e.message)); }, []);
  const { language, here, agreed, list } = useLanguage(setError), [asking, setAsking] = useState(false);

  const takeVideo = (file: File) => {
    video?.stop();
    setError(null); setWanted(false);
    const { done, stop } = api.upload(file, sent => setVideo(v => (v?.file === file ? { ...v, sent } : v)));
    setVideo({ file, sent: 0, check: null, error: null, stop });
    done.then(check => setVideo(v => (v?.file === file ? { ...v, sent: 1, check, error: check.ok ? null : check.problems.map(p => p.text).join(" ") } : v)),
              (e: ApiError) => setVideo(v => (v?.file === file ? { ...v, error: e.message } : v)));
  };
  const takeScript = async (f: File) => {
    if (!isScript(f.name)) return setError(`${f.name} is not a text file. Save it as plain text (.txt), or paste the words.`);
    setError(null); setPasting(false);
    setScript({ name: f.name, text: decode(await f.arrayBuffer()) });
  };
  const take = (files: Iterable<File>) => { for (const f of files) f.type.startsWith("video/") || /\.(mov|mp4|m4v|mkv)$/i.test(f.name) ? takeVideo(f) : takeScript(f); };
  const drop = { onDragOver: (e: DragEvent) => { e.preventDefault(); setOver(true); }, onDragLeave: () => setOver(false),
    onDrop: (e: DragEvent) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); } };

  const ready = video?.check?.ok ? video.check : null, starting = useRef(false);
  useEffect(() => { // asked for while it was still on its way
    if (!wanted || !ready || starting.current) return;
    starting.current = true;
    (async () => {
      if (!ready.models || !here) await api.startModels(language).catch((e: ApiError) => { if (e.code !== "busy") throw e; }); // else this video waits for its turn
      const name = video!.file.name.replace(/\.\w+$/, "").trim().slice(0, 80);
      go(stagePath((await api.newProject({ video: ready.path, ...(name && { name }), ...(script?.text.trim() ? { script } : {}), language })).slug, "analysis"));
    })().catch((e: ApiError) => { starting.current = false; setWanted(false); setError(e.message); });
  }, [wanted, ready, script]);

  return (
    <Wizard stage="analysis" {...drop} data-over={over || undefined} notice={error && <Notice text={error} onClose={() => setError(null)} />} title="Drop in your talking head video"
      about="Made for one thing: you, talking to a camera. Stumble, start again, and upload it all: I find the good bits, cut the pauses and write the captions."
      preview={video ? <Frame picture={<Still key={video.file.name + video.file.size} file={video.file} />}>
        <Stack gap="xs" className="file">
          <Title order={2}>{video.file.name}</Title>
          {video.error ? <Text c="red.9" role="alert">{video.error}</Text>
            : ready ? <span className="good"><IconCheck size={18} />Ready. {ready.duration_s ? `${minutes(ready.duration_s)} long` : ""}</span>
            : <><HowFar share={video.sent} label="Uploading" /><Text size="sm" c="dimmed">{video.sent < 1 ? `Uploading, ${Math.round(video.sent * 100)}% of ${bytes(video.file.size)}. Keep this page open.` : "Checking it…"}</Text></>}
          <Choose text="Choose another" variant="light" color="gray" size="xs" accept={VIDEO} onFile={f => take([f])} />
        </Stack>
      </Frame> : <Frame picture={<Choose accept={VIDEO} onFile={f => take([f])}>{props => (
        <UnstyledButton className="dropzone" {...props}>
          <ThemeIcon variant="light" size={56} radius="xl"><IconCloudUpload size={28} /></ThemeIcon>
          <b>Drop your video here</b>
          <Button component="span" tabIndex={-1}>Choose a video</Button>
          <Text span size="sm" c="dimmed">MOV or MP4, straight from your phone or camera</Text>
        </UnstyledButton>
      )}</Choose>} />}
      next={<Button size="md" disabled={!video || !!video.error || wanted} onClick={() => (agreed ? setWanted(true) : setAsking(true))}>{wanted ? (ready ? "Starting…" : "Starts after the upload…") : "Analyze scenes"}</Button>}
      below={mine.length > 0 && <>
        <Title order={2}>Your videos</Title>
        <ul className="reels">{mine.map(c => (
          <li key={c.slug}><Card component="a" padding="xs" href={`/p/${c.slug}`} onClick={follow}>
            <img src={at(c.slug, "thumb.jpg")} alt="" onError={noFrame} /><b>{c.name}</b><Text span size="sm" c="dimmed">{stands(c)}</Text></Card></li>
        ))}</ul>
      </>}>
      <Card>
        <Group wrap="nowrap" align="start">
          <ThemeIcon variant="light" size={40} radius="xl"><IconFileText size={20} /></ThemeIcon>
          <Stack gap="xs" flex={1} align="start">
            <Title order={2}>Transcript <small>optional</small></Title>
            {pasting ? <Textarea w="100%" rows={5} autoFocus value={script?.text ?? ""} placeholder="Paste what you say in the video" aria-label="Transcript" onChange={e => setScript({ name: "pasted.md", text: e.target.value })} />
              : script ? <span className="good"><IconCheck size={18} />{script.name}</span> : <Text c="dimmed">If you read from a text, add it: the captions will spell everything the way it does.</Text>}
            <Group gap="xs">
              <Choose text={script && !pasting ? "Choose another" : "Choose a file"} variant="light" size="xs" accept=".md,.markdown,.txt,.srt,.vtt" onFile={f => take([f])} />
              {!pasting ? <Button variant="light" size="xs" onClick={() => { setPasting(true); setScript(null); }}>Paste it</Button>
                : <Button variant="light" color="gray" size="xs" onClick={() => { setPasting(false); setScript(null); }}>Without it</Button>}
            </Group>
          </Stack>
        </Group>
      </Card>
      {list}
      <Download language={asking ? language : null} onNo={() => setAsking(false)} onYes={() => { setAsking(false); setWanted(true); }} />
    </Wizard>
  );
}
const VIDEO = "video/*,.mov,.mkv";

/** The chosen video's own picture; a browser that cannot play it shows a sign. */
function Still({ file }: { file: File }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => { const url = URL.createObjectURL(file); setSrc(url); return () => URL.revokeObjectURL(url); }, [file]);
  return src ? <video src={`${src}#t=1`} muted playsInline preload="metadata" onError={() => setSrc(null)} /> : <IconMovie size={48} />;
}

/** Something that takes minutes, told step by step. `job` null: it has not been seen at work yet. `now`: what it is at, or waits for. */
export function Working({ kind = "analyze", job, label, usually, now, onStop }: { kind?: Kind; job: Job | null; label: string; usually: string; now?: ReactNode; onStop: () => void }) {
  const steps = job ? stepsOf(job) : STEPS[kind] ?? [], on = job?.state === "running", { step, share } = on ? where(job) : { step: 0, share: 0 };
  return (
    <Card>
      <Stack gap="md" align="start">
        <HowFar share={share} label={label} />
        <Text c="dimmed">{(on && kind !== "creative" && left(job.started!, share)) || usually /* how long Claude takes, no count tells */}</Text>
        <Timeline active={step} bulletSize={22} lineWidth={2}>{steps.map((s, i) => <Timeline.Item key={s.text} title={s.text} bullet={i < step && <IconCheck size={13} />} aria-current={i === step ? "step" : undefined} />)}</Timeline>
        {now}
        {on && <Button variant="light" color="gray" size="xs" onClick={onStop}>Stop</Button>}
      </Stack>
    </Card>
  );
}

/** Step 1 of a video that is uploaded: the analysis at work, or what it found. */
export function Analysis() {
  const { slug, detail, reload } = useReel(), { jobs, running, job: now, refresh } = useJobsNow(), { summary } = detail;
  const [error, setError] = useState<string | null>(null), asked = useRef<string | boolean>(false), before = useRef<string | null>(undefined);
  const job = jobs?.analyze ?? null, on = job?.state === "running", tools = running?.kind === "models";
  const { kind, wrong: failed, auto } = jobs ? next(jobs.analyze, jobs.models, summary?.analysed_at, detail.language, detail.language_sure) : { wrong: null };
  const starting = () => !!jobs && coming(asked.current, jobs.analyze, jobs.models);
  const start = useCallback(async () => {
    if (starting()) return; // clicked twice
    asked.current = true;
    setError(null);
    try {
      asked.current = (await (kind === "models" ? api.startModels(detail.language) : api.start(slug, "analyze"))).started!;
    } catch (e) {
      asked.current = false;
      setError((e as ApiError).message);
    }
    refresh();
  }, [slug, refresh, kind, jobs, detail.language]);
  useEffect(() => { // a new video starts by itself, as soon as nothing else runs. So does one that was done when this page was opened, but its scenes were deleted
    const goes = auto || (job?.state === "done" && !summary && job.started === before.current);
    if (!running) { if (goes && !error) start(); }
    else if (on || goes) setError(null); // refused, because this runs already, or another video: then it goes on by itself
  }, [running, on, auto, job, summary, error, start]);
  useEffect(() => { // and goes on by itself, unless it was over when this page was opened
    if (!job) return;
    if (before.current === undefined) before.current = on ? null : job.started;
    else if (job.state === "done" && job.started !== before.current) summary ? go(stagePath(slug, "scenes")) : reload(); // over before it was seen at work
  }, [on, job, summary, slug, reload]);
  const stop = async () => { try { await (tools ? api.stopModels() : api.stop(slug, "analyze")); } catch (e) { setError((e as ApiError).message); } refresh(); };

  if (!running && !starting() && failed?.error?.startsWith(OTHER_LANGUAGE)) return <Which error={error} onError={setError} />;
  const wrong = error ?? (!running && failed && !starting() ? (failed.state === "stopped" ? "You stopped it." : failure(failed, !summary)) : null);
  const preview = <Thumb slug={slug} />, other = <Button component="a" variant="default" href="/" onClick={follow}>Use another video</Button>;
  if (wrong !== null && !summary) return (
    <Wizard stage="analysis" detail={detail} title="That did not work" about={wrong} preview={preview} back={other} next={<Button size="md" onClick={start}>Try again</Button>} />
  );
  if (on || auto || !summary) {
    const waits = running && !on && !tools ? `Waiting for “${running.name}” to be done` : null;
    return tools ? <Wizard stage="analysis" detail={detail} title="Getting ready" about="The tools for listening and seeing are fetched. This happens once, and goes on by itself. You can do something else meanwhile." preview={preview}>
        <Working job={now} label="Getting ready" usually="This takes some minutes" onStop={stop} />
      </Wizard> : <Wizard stage="analysis" detail={detail} title="Finding your best takes" about="You can do something else meanwhile. It goes on by itself, and then your scenes open." preview={preview}>
        <Working job={job} label="Finding your best takes" usually={waits ?? (prepares(job) ? "A video from a phone takes longer: it is prepared first" : `Usually ${about(detail.duration_s)}`)} onStop={stop} />
      </Wizard>;
  }
  return (
    <Wizard stage="analysis" detail={detail} title={found(summary.scenes, summary.takes + summary.left_out).join(" ")} preview={preview}
      about="Your scenes are ready: look through them next. If a name or a word is spelled wrong in the captions, correct it here first."
      notice={(wrong || detail.problem) && <Notice text={wrong ?? detail.problem!.text} onClose={error ? () => setError(null) : undefined}><Button variant="default" size="xs" disabled={!!running} onClick={start}>Try again</Button></Notice>}
      back={<Button component="a" variant="default" href="/" onClick={follow}>New video</Button>}
      next={<Button component="a" size="md" href={stagePath(slug, "scenes")} onClick={follow} rightSection={<IconArrowRight size={18} />}>Next: scenes</Button>}>
      <Captions slug={slug} onAgain={async () => { await start(); reload(); }} waits={!!running} />
    </Wizard>
  );
}

/** It does not sound like the language that was chosen. So it asks, and never changes that by itself: a strong accent sounds much the same. The answer starts
 *  the analysis anew (jobs.ts, `next`), which fetches first what it needs. */
function Which({ error, onError }: { error: string | null; onError: (text: string | null) => void }) {
  const { slug, detail, reload } = useReel(), all = useLanguages(), [language, setLanguage] = useState("en"), [asking, setAsking] = useState(false);
  const say = () => { setAsking(false); onError(null); api.setLanguage(slug, language).then(() => { remember(language); reload(); }, e => onError(e.message)); };
  return (
    <Wizard stage="analysis" detail={detail} notice={error && <Notice text={error} onClose={() => onError(null)} />} title={`Is this ${called(detail.language)}?`} preview={<Thumb slug={slug} />}
      about={detail.language === "en" ? "I hardly understood it. A strong accent can do that, and so can another language. Say what you speak in it, and I listen again." : "It sounds like English to me. Say what you speak in it, and I listen again."}
      back={<Button component="a" variant="default" href="/" onClick={follow}>Use another video</Button>}
      next={<Button size="md" onClick={() => (language === "en" || all[language] ? say() : setAsking(true))}>It is {called(language)}</Button>}>
      <Card><Languages value={language} all={all} onChange={setLanguage} /></Card>
      <Download language={asking ? language : null} onNo={() => setAsking(false)} onYes={say} />
    </Wizard>
  );
}

/** The captions are written as the script has them: a misheard name is mended here, and the scenes are cut again by it. */
function Captions({ slug, onAgain, waits }: { slug: string; onAgain: () => Promise<void>; waits: boolean }) {
  const [text, setText] = useState<string | null>(null), [error, setError] = useState<string | null>(null), [was, setWas] = useState("");
  useEffect(() => {
    api.script(slug).then(plain).then(t => { setText(t); setWas(t); }, e => setError(e.message));
  }, [slug]);
  const save = async () => { try { await api.saveScript(slug, text!); await onAgain(); } catch (e) { setError((e as ApiError).message); } };
  return (
    <Fold title="Is a word in the captions wrong?">
      <Stack gap="sm" align="start">
        <Text c="dimmed">
          {`This is what is said in your video${remarksIn(was).length ? ", and in brackets what I left out of it" : ""}. `
            + "Correct a name or a word, and the captions follow."}
        </Text>
        <Textarea w="100%" rows={10} value={text ?? ""} disabled={text === null} aria-label="What is said" onChange={e => setText(e.target.value)} error={error} />
        <Button disabled={waits || text === null || text === was || !text.trim()} onClick={save}>Save and analyze again</Button>
      </Stack>
    </Fold>
  );
}
