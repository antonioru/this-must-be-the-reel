import { useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type Ref } from "react";
import { api, at } from "../api";
import { captionPages, CAPTION, drawCaption, type Page } from "../exact/captions";
import { setBlur, setGrade } from "../exact/grade";
import { confetti, poseAt, type Shown } from "../exact/overlays";
import { length, out, placeAt, Player, windowOf, type Clip } from "../exact/player";
import { SoundPreview } from "../exact/sound";
import { useReel } from "../reel";
import { Grade } from "../scenes/Grade";
import type { Color, Scenes, Sound } from "../types";
import { minutes } from "./format";
import { Icon } from "./Icon";

/** What lies on the picture: its picture's address, too. */
export type Laid = Shown & { src: string };
export type Heard = { url: string; start: number; end: number }; // seconds of the video
export type Now = { scene: string; take: string; playing: boolean };
export type Handle = {
  play: (from?: number, until?: number) => void; // seconds of the video; nothing: on from where it is
  show: (at: number) => void;
  take: (clips: Clip[]) => void; // one that is not in the video
  toggle: () => void;
  now: () => { at: number; source: number; scene: string } | null;
};
type Props = {
  S: Scenes; list: Clip[]; color: Color; sound: Sound; graded?: boolean; laid?: Laid[]; heard?: Heard[];
  onNow?: (now: Now) => void; onFail: (text: string) => void; children?: ReactNode; ref: Ref<Handle>;
};
const NONE: never[] = [];

/** The video as it will be, on a phone: the takes with their cuts, framing, colour, sound and captions, and what lies on it. Nothing is
 *  rendered for it: what plays is the recording. Drawn on every frame straight into the page, no React in there. */
export function Viewer({ S, list, color, sound, graded = true, laid = NONE, heard = NONE, onNow, onFail, children, ref }: Props) {
  const { slug, detail, reload } = useReel(), [W, H] = S.output;
  const va = useRef<HTMLVideoElement>(null), vb = useRef<HTMLVideoElement>(null), phone = useRef<HTMLDivElement>(null), footage = useRef<HTMLDivElement>(null);
  const layer = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), caption = useRef<SVGTextElement>(null), lift = useRef<SVGGElement>(null);
  const seek = useRef<HTMLInputElement>(null), time = useRef<HTMLSpanElement>(null), grade = useRef<SVGSVGElement>(null), blur = useRef(0);
  const player = useRef<Player>(null!), hear = useRef<SoundPreview>(null!), until = useRef<number | null>(null), redraw = useRef(() => {});
  const [now, setNow] = useState<Now | null>(null);
  const wide = useMemo(() => windowOf(S.source, S.output), [S.source, S.output]);
  const latest = useRef({ list, laid, heard, onNow, onFail });
  useLayoutEffect(() => { latest.current = { list, laid, heard, onNow, onFail }; });

  useEffect(() => {
    const vids: [HTMLVideoElement, HTMLVideoElement] = [va.current!, vb.current!], text = caption.current!, preview = hear.current = new SoundPreview(sound);
    let queue: Clip[] | null = null, pages: Page[] = [], total = 0, late: number[] = [], was: Now | null = null, bars: [string, number, number][] = [];
    const visible = new Map<Element, string>(); // the moving pictures on screen: each starts anew when it comes
    const paint = () => {
      const p = player.current, m = p.now();
      if (!m) return;
      const { laid, heard } = latest.current, i = Math.min(p.qi, p.queue.length - 1), reel = p.mode === "edit";
      if (queue !== p.queue) {
        queue = p.queue; pages = captionPages(queue); total = length(queue);
        let exact = 0, frames = 0; // the export has whole frames in every clip: what lies on it goes by those
        late = queue.map(c => { const d = frames / 25 - exact; exact += out(c); frames += Math.max(1, Math.round(out(c) * 25)); return d; });
        bars = [];
        let t = 0;
        for (const c of queue) { const b = bars.at(-1); b?.[0] === c.scene ? b[2] += out(c) : bars.push([c.scene, t, t + out(c)]); t += out(c); }
      }
      if (until.current !== null && p.playing && m.at >= until.current) { until.current = null; p.halt(); }
      const t = m.at + late[i];
      let down = 0, up = 0;
      [...layer.current!.children].forEach((el, k) => {
        const s = laid[k], pose = s && reel ? poseAt(s, laid, t) : null, img = el as HTMLImageElement;
        img.style.visibility = pose ? "visible" : "hidden";
        if (!pose) return void visible.delete(img);
        if (visible.get(img) !== s.src) { visible.set(img, s.src); if (/\.gif|\/article-/.test(s.src)) restart(img, s.src); }
        img.style.cssText = `visibility: visible; left: ${100 * pose.x}%; top: ${100 * pose.y}%; width: ${100 * pose.w}%; height: ${100 * pose.h}%; opacity: ${pose.opacity}`;
        down = Math.max(down, pose.down); up = Math.max(up, pose.up);
      });
      footage.current!.style.transform = down ? `translateY(${100 * down}%)` : "";
      lift.current!.setAttribute("transform", `translate(0 ${-up * H})`);
      drawCaption(text, pages, m.at, S.output);
      const c = canvas.current;
      if (c) { const g = c.getContext("2d")!; g.clearRect(0, 0, c.width, c.height); if (reel) laid.forEach(s => confetti(g, s, laid, t)); }
      const on = p.playing && reel ? heard.filter(h => h.start <= t && t < h.end) : [];
      on.forEach(h => preview.effect(h.url, t - h.start));
      preview.quiet(new Set(on.map(h => h.url)));
      const { scene, take } = m.clip, bar = seek.current!;
      bar.max = String(total); bar.value = String(m.at);
      bar.setAttribute("aria-valuetext", `${minutes(m.at)} of ${minutes(total)}`);
      const drawn = bar.previousElementSibling!;
      if (drawn.children.length !== bars.length) drawn.replaceChildren(...bars.map(() => document.createElement("i")));
      bars.forEach(([, a, b], k) => { const el = drawn.children[k] as HTMLElement; el.style.flexGrow = String(b - a); el.style.setProperty("--done", String(Math.min(1, Math.max(0, (m.at - a) / (b - a))))); });
      time.current!.textContent = `${minutes(m.at)} / ${minutes(total)}`;
      if (was?.scene !== scene || was.take !== take || was.playing !== p.playing) {
        was = { scene, take, playing: p.playing };
        setNow(was);
        latest.current.onNow?.(was);
      }
    };
    redraw.current = paint;
    player.current = new Player(vids, wide, {
      paint, fail: text => latest.current.onFail(text),
      prime: () => preview.start(vids).catch(e => { console.error(e); latest.current.onFail("This browser plays the sound without the voice settings. The exported video has them."); }),
    });
    document.fonts.load("800 10px Geist").catch(() => {}).then(() => { text.textContent = ""; paint(); }); // a caption drawn before is sized for another font
    const size = new ResizeObserver(() => setBlur(grade.current!, blur.current, phone.current!.clientWidth / wide[0]));
    size.observe(phone.current!);
    return () => {
      player.current.halt();
      size.disconnect();
      preview.close();
      vids.forEach(v => { v.removeAttribute("src"); v.load(); }); // lets go of the recording
    };
  }, []);
  useEffect(() => { player.current.update(list); }, [list]);
  useEffect(() => { redraw.current(); }, [laid, heard]);

  useEffect(() => { // the SVG filter, set to what the server computes for these values
    let gone = false; // a later change is on its way
    api.colorTables(color).then(t => {
      if (gone) return;
      setGrade(grade.current!, t);
      setBlur(grade.current!, blur.current = t.blur, phone.current!.clientWidth / wide[0]);
    }).catch(e => { if (!gone) latest.current.onFail(e.message); });
    return () => { gone = true; };
  }, [color, wide]);
  useEffect(() => { // the gains that bring the voice to the video's loudness, measured by the server
    let gone = false;
    const { by: _, ...values } = sound;
    hear.current.set({ sound });
    api.soundLevel(slug, values).then(gains => { if (!gone) hear.current.set({ gains }); }).catch(e => { if (!gone) latest.current.onFail(e.message); });
    return () => { gone = true; };
  }, [sound, slug]);

  const from = (t: number, end: number | null = null) => {
    until.current = end;
    const list = latest.current.list, [i, offset] = placeAt(list, t);
    player.current.start(list, i, "edit", offset);
  };
  const show = (t: number) => { until.current = null; const list = latest.current.list, [i, offset] = placeAt(list, t); player.current.cue(list, i, offset); };
  const toggle = () => { until.current = null; player.current.toggle(latest.current.list); };
  useImperativeHandle(ref, () => ({
    show, toggle,
    play: (t, end) => { if (t !== undefined) from(t, end); else if (!player.current.playing) toggle(); },
    take: clips => { until.current = null; player.current.start(clips, 0, "take"); },
    now: () => { const m = player.current.now(); return m && { at: m.at, source: m.source, scene: m.clip.scene }; },
  }), []);

  const notPlaying = async (why: MediaError | null) => { // the server knows whether the recording is there; else it is the browser
    console.error(why);
    await reload(); // which shows a recording that is gone
    onFail("This browser cannot play your video. Open the page in Chrome or Safari.");
  };

  return (
    <section className="viewer" aria-label="Preview">
      <div className="screen">
        <div ref={phone} className="phone" style={{ aspectRatio: `${W} / ${H}`, ...(!detail.single && { backgroundImage: `url(${at(slug, "thumb.jpg")})` }) }}>
          <div ref={footage} className={graded ? "footage graded" : "footage"}>
            {[va, vb].map((ref, i) => ( // the class is the player's: React sets it once
              <video key={i} ref={ref} className={i ? "back" : ""} src={at(slug, "video")} preload="auto" playsInline
                onError={e => { if (e.currentTarget.getAttribute("src")) notPlaying(e.currentTarget.error); }} />
            ))}
          </div>
          {laid.some(s => s.entry.type === "icon" && s.entry.confetti) && <canvas ref={canvas} width={W} height={H} />}
          <div ref={layer} className="laid">{laid.map(s => <img key={s.at.key} src={s.src} alt="" />)}</div>
          <svg className="caption" viewBox={`0 0 ${W} ${H}`} aria-hidden="true"><g ref={lift}><text ref={caption} x={W / 2} y={CAPTION.baseline * H} /></g></svg>
          <button type="button" className="tap" aria-label={now?.playing ? "Pause" : "Play"} onClick={toggle}>{!now?.playing && <span><Icon name="play" /></span>}</button>
          <div className="bars">
            <div aria-hidden="true" />
            <input ref={seek} type="range" min="0" step="0.05" defaultValue="0" aria-label="Where in the video"
              onInput={e => { const t = Number(e.currentTarget.value); player.current.playing ? from(t) : show(t); }} />
          </div>
        </div>
        <p className="time"><span ref={time}>0:00</span></p>
      </div>
      {children && <div className="rail">{children}</div>}
      <Grade ref={grade} />
    </section>
  );
}

/** A GIF, or an article, from its first frame, as the export has it: another address for the same file starts it anew. */
const files = new Map<string, Promise<Blob>>();
function restart(img: HTMLImageElement, src: string): void {
  if (!files.has(src)) files.set(src, fetch(src).then(r => r.blob()));
  files.get(src)!.then(b => {
    const old = img.src;
    img.src = URL.createObjectURL(b);
    if (old.startsWith("blob:")) URL.revokeObjectURL(old);
  }).catch(e => console.error(src, e));
}
