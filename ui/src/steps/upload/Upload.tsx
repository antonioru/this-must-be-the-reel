import { useCallback, useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { api, ApiError, at } from "../../api";
import scissors from "../../art/scissors.svg";
import uploadArt from "../../art/upload.svg";
import words from "../../art/words.svg";
import { coming, failure, found, next, OTHER_LANGUAGE, prepares, STEPS, stepsOf, useJobsNow, where } from "../../jobs";
import { useReel } from "../../reel";
import { follow, go, stagePath } from "../../route";
import { about, decode, isScript, left, noFrame, plain, stands } from "./start";
import type { Card, Job, Kind, NewProject, Projects, RecordingCheck } from "../../types";
import { Dialog } from "../../components/Dialog";
import { bytes, minutes } from "../../components/format";
import { Icon } from "../../components/Icon";
import { Notice, Progress, Title, Wizard } from "../../components/Wizard";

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
  <label className="style">You speak
    <select value={value} onChange={e => onChange(e.target.value)}>
      {[...new Set(["en", value, ...Object.keys(all)])].sort((a, b) => +(b === "en") - +(a === "en") || called(a).localeCompare(called(b)))
        .map(l => <option key={l} value={l}>{called(l)}{beta(l) && " (beta)"}</option>)}
    </select>
  </label>
);

const Download = ({ language, onYes, onNo }: { language: string; onYes: () => void; onNo: () => void }) => (
  <Dialog title={`${called(language)} needs a download`} onClose={onNo}>
    <p>To understand {called(language)}, the app downloads 0.7 GB, once. The same download is for all the languages in the list, except English.</p>
    <div className="row spread"><button type="button" className="pill" data-first onClick={onNo}>Cancel</button><button type="button" className="pill dark" onClick={onYes}>Download</button></div>
  </Dialog>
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
      <div className="speaks">
        <Languages value={language} all={all} onChange={l => (l === "en" || all[l] || getting ? set(l) : setAsking(l))} />
        {getting ? <><Progress share={where(getting).share} label="Downloading" />
            <p className="soft">Downloading what understands {called(language)}, {Math.round(where(getting).share * 100)}%. You can go on meanwhile. <button type="button" className="quiet" onClick={() => api.stopModels().then(refresh, e => onError(e.message))}>Stop</button></p></>
          : beta(language) && <p className="soft">Nobody has tried {called(language)} with a real video yet, so look over the captions before you post.</p>}
        {asking && <Download language={asking} onNo={() => setAsking(null)}
          onYes={() => { set(asking); api.startModels(asking).then(refresh, (e: ApiError) => { if (e.code !== "busy") onError(e.message); }); }} />}
      </div>
    ),
  };
}

/** Step 1, a new video: it is uploaded as soon as it is chosen. */
export function Upload() {
  const [video, setVideo] = useState<Video | null>(null), [script, setScript] = useState<NonNullable<NewProject["script"]> | null>(null);
  const [pasting, setPasting] = useState(false), [over, setOver] = useState(false), [wanted, setWanted] = useState(false), [error, setError] = useState<string | null>(null);
  const [mine, setMine] = useState<Card[]>([]);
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
    <Wizard stage="analysis" notice={error && <Notice text={error} onClose={() => setError(null)} />}>
      <div className="start" {...drop}>
        <Title last="I'll find the good bits">Drop in your talking head video.</Title>
        <p className="lead">Made for one thing: you, talking to a camera. Stumble, start again, and upload it all: I keep your best takes, cut the pauses and write the captions.</p>
        <div className="zones">
          <section className={`zone main${over ? " over" : ""}${video ? " has" : ""}`}>
            {video ? <>
              <Still key={video.file.name + video.file.size} file={video.file} />
              <div>
                <h2>{video.file.name}</h2>
                {video.error ? <p className="wrong" role="alert">{video.error}</p>
                  : ready ? <p className="good"><Icon name="tick" />Ready. {ready.duration_s ? `${minutes(ready.duration_s)} long` : ""}</p>
                  : <><Progress share={video.sent} label="Uploading" /><p className="soft">{video.sent < 1 ? `Uploading, ${Math.round(video.sent * 100)}% of ${bytes(video.file.size)}. Keep this page open.` : "Checking it…"}</p></>}
                <Choose text="Choose another" accept="video/*,.mov,.mkv" onFiles={take} />
              </div>
            </> : <>
              <img src={uploadArt} alt="" />
              <h2>Drop your video here</h2>
              <Choose text="Choose a video" accept="video/*,.mov,.mkv" onFiles={take} main />
              <p className="soft">MOV or MP4, straight from your phone or camera</p>
            </>}
          </section>
          <section className="zone">
            <img src={words} alt="" />
            <h2>Transcript <small>optional</small></h2>
            {pasting ? <textarea rows={5} autoFocus value={script?.text ?? ""} placeholder="Paste what you say in the video" aria-label="Transcript" onChange={e => setScript({ name: "pasted.md", text: e.target.value })} />
              : script ? <p className="good"><Icon name="tick" />{script.name}</p> : <p className="soft">If you read from a text, add it: the captions will spell everything the way it does.</p>}
            <div className="row">
              <Choose text={script && !pasting ? "Choose another" : "Choose a file"} accept=".md,.markdown,.txt,.srt,.vtt" onFiles={take} />
              {!pasting ? <button type="button" className="small" onClick={() => { setPasting(true); setScript(null); }}>Paste it</button>
                : <button type="button" className="small" onClick={() => { setPasting(false); setScript(null); }}>Without it</button>}
            </div>
          </section>
          {list}
          <button type="button" className="big" disabled={!video || !!video.error || wanted} onClick={() => (agreed ? setWanted(true) : setAsking(true))}>{wanted ? (ready ? "Starting…" : "Starts after the upload…") : "Analyze scenes"}</button>
          {asking && <Download language={language} onNo={() => setAsking(false)} onYes={() => { setAsking(false); setWanted(true); }} />}
        </div>
        {mine.length > 0 && <section className="reels">
          <h2>Your videos</h2>
          <ul>{mine.map(c => (
            <li key={c.slug}><a href={`/p/${c.slug}`} onClick={follow}>
              <img src={at(c.slug, "thumb.jpg")} alt="" onError={noFrame} /><b>{c.name}</b><span>{stands(c)}</span></a></li>
          ))}</ul>
        </section>}
      </div>
    </Wizard>
  );
}

/** The chosen video's own picture; a browser that cannot play it shows the drawing. */
function Still({ file }: { file: File }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => { const url = URL.createObjectURL(file); setSrc(url); return () => URL.revokeObjectURL(url); }, [file]);
  return src ? <video className="still" src={`${src}#t=1`} muted playsInline preload="metadata" onError={() => setSrc(null)} /> : <img src={uploadArt} alt="" />;
}

const Choose = ({ text, accept, onFiles, main }: { text: string; accept: string; onFiles: (f: Iterable<File>) => void; main?: boolean }) => (
  <label className={main ? "pill dark" : "small"}>{text}<input type="file" accept={accept} onChange={e => { onFiles([...(e.target.files ?? [])]); e.target.value = ""; }} /></label>
);

/** Something that takes minutes, told step by step. `job` null: it has not been seen at work yet. `now`: what it is at, or waits for. */
export function Working({ kind = "analyze", job, title, last, art, usually, now, onStop }: {
  kind?: Kind; job: Job | null; title: string; last?: string; art: string; usually: string; now?: ReactNode; onStop: () => void;
}) {
  const steps = job ? stepsOf(job) : STEPS[kind] ?? [], on = job?.state === "running", { step, share } = on ? where(job) : { step: 0, share: 0 };
  return (
    <div className="working">
      <img src={art} alt="" />
      <Title last={last}>{title}</Title>
      <div className="sheet">
        <Progress share={share} label={title} />
        <p className="soft">{(on && kind !== "creative" && left(job.started!, share)) || usually /* how long Claude takes, no count tells */}</p>
        <ol>{steps.map((s, i) => <li key={s.text} className={i < step ? "done" : i === step ? "here" : ""}>{i < step ? <Icon name="tick" /> : <i />}{s.text}</li>)}</ol>
        {now}
      </div>
      <p className="lead">You can do something else meanwhile. It goes on by itself.</p>
      {on && <button type="button" className="quiet" onClick={onStop}>Stop</button>}
    </div>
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
  if (wrong !== null && !summary) return (
    <Wizard stage="analysis" detail={detail}>
      <div className="working"><img src={scissors} alt="" /><Title>That did not work</Title>
        <div className="sheet">{wrong && <p>{wrong}</p>}<button type="button" className="big" onClick={start}>Try again</button></div>
        <a className="quiet" href="/" onClick={follow}>Use another video</a></div>
    </Wizard>
  );
  if (on || auto || !summary) {
    const waits = running && !on && !tools ? `Waiting for “${running.name}” to be done` : null;
    return (
      <Wizard stage="analysis" detail={detail}>
        {tools ? <Working job={now} title="Getting ready" art={scissors} usually="This happens once: the tools for listening and seeing are fetched." onStop={stop} />
          : <Working job={job} title="Finding your" last="best takes" art={scissors} usually={waits ?? (prepares(job) ? "A video from a phone takes longer: it is prepared first" : `Usually ${about(detail.duration_s)}`)} onStop={stop} />}
      </Wizard>
    );
  }
  const [scenes, takes] = found(summary.scenes, summary.takes + summary.left_out);
  return (
    <Wizard stage="analysis" detail={detail} notice={(wrong || detail.problem) && <Notice text={wrong ?? detail.problem!.text} onClose={error ? () => setError(null) : undefined}><button type="button" className="small" disabled={!!running} onClick={start}>Try again</button></Notice>}
      back={<a className="pill" href="/" onClick={follow}>New video</a>} next={<a className="big" href={stagePath(slug, "scenes")} onClick={follow}>Next: scenes<Icon name="next" /></a>}>
      <div className="working">
        <img src={scissors} alt="" />
        <Title last={takes}>{scenes}</Title>
        <Captions slug={slug} onAgain={async () => { await start(); reload(); }} waits={!!running} />
      </div>
    </Wizard>
  );
}

/** It does not sound like the language that was chosen. So it asks, and never changes that by itself: a strong accent sounds much the same. The answer starts
 *  the analysis anew (jobs.ts, `next`), which fetches first what it needs. */
function Which({ error, onError }: { error: string | null; onError: (text: string | null) => void }) {
  const { slug, detail, reload } = useReel(), all = useLanguages(), [language, setLanguage] = useState("en"), [asking, setAsking] = useState(false);
  const say = () => { setAsking(false); onError(null); api.setLanguage(slug, language).then(() => { remember(language); reload(); }, e => onError(e.message)); };
  return (
    <Wizard stage="analysis" detail={detail} notice={error && <Notice text={error} onClose={() => onError(null)} />}>
      <div className="working">
        <img src={words} alt="" />
        <Title last={`${called(detail.language)}?`}>Is this</Title>
        <div className="sheet">
          <p>{detail.language === "en" ? "I hardly understood it. A strong accent can do that, and so can another language." : "It sounds like English to me."}</p>
          <Languages value={language} all={all} onChange={setLanguage} />
          <button type="button" className="big" onClick={() => (language === "en" || all[language] ? say() : setAsking(true))}>It is {called(language)}</button>
        </div>
        <a className="quiet" href="/" onClick={follow}>Use another video</a>
      </div>
      {asking && <Download language={language} onNo={() => setAsking(false)} onYes={say} />}
    </Wizard>
  );
}

/** The captions are written as the script has them: a misheard name is mended here, and the scenes are cut again by it. */
function Captions({ slug, onAgain, waits }: { slug: string; onAgain: () => Promise<void>; waits: boolean }) {
  const [text, setText] = useState<string | null>(null), [error, setError] = useState<string | null>(null), [was, setWas] = useState("");
  useEffect(() => { api.script(slug).then(s => { const t = s.source === "generated" ? plain(s.text) : s.text; setText(t); setWas(t); }, e => setError(e.message)); }, [slug]);
  const save = async () => { try { await api.saveScript(slug, text!); await onAgain(); } catch (e) { setError((e as ApiError).message); } };
  return (
    <details className="sheet words"><summary>Is a word in the captions wrong?</summary>
      <p className="soft">This is what is said in your video. Correct a name or a word, and the captions follow.</p>
      <textarea rows={10} value={text ?? ""} disabled={text === null} aria-label="What is said" onChange={e => setText(e.target.value)} />
      {error && <p className="wrong" role="alert">{error}</p>}
      <button type="button" className="pill dark" disabled={waits || text === null || text === was || !text.trim()} onClick={save}>Save and analyze again</button>
    </details>
  );
}
