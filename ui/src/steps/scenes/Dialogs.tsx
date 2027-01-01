import { useEffect, useRef, useState } from "react";
import { api } from "../../api";
import palette from "../../art/palette.svg";
import steady from "../../art/steady.svg";
import { setBlur, setGrade } from "../../preview/grade";
import type { Color, Smoothness } from "../../types";
import { Dialog } from "../../components/Dialog";
import { Icon } from "../../components/Icon";
import { Grade } from "./Grade";

type Bar<K> = { key: K; name: string; from: string; to: string; min: number; max: number };
function Sliders<K extends string>({ bars, value, onChange }: { bars: Bar<K>[]; value: Record<K, number>; onChange: (key: K, v: number) => void }) {
  return <>{bars.map(({ key, name, from, to, min, max }) => (
    <label className="slider" key={key}><b>{name}</b>
      <input type="range" min={Math.min(min, value[key])} max={Math.max(max, value[key])} step={(max - min) / 100} value={value[key]} onChange={e => onChange(key, Math.round(Number(e.target.value) * 1000) / 1000)} />
      <span aria-hidden="true">{from}</span><span aria-hidden="true">{to}</span>
    </label>
  ))}</>;
}
type Common = { playing: boolean; onPlay: () => void; onClose: () => void };
const Foot = ({ playing, onPlay, onClose }: Common) => (
  <div className="row spread">
    <button type="button" className="pill" onClick={onPlay}><Icon name={playing ? "pause" : "play"} />{playing ? "Pause" : "Play"}</button>
    <button type="button" className="pill dark" data-first onClick={onClose}>Done</button>
  </div>
);

// ---------- colour ----------

const COLOR: Bar<keyof Color>[] = [
  { key: "exposure", name: "Brightness", from: "Darker", to: "Brighter", min: -1, max: 1 },
  { key: "contrast", name: "Contrast", from: "Softer", to: "Stronger", min: -0.5, max: 0.5 },
  { key: "temperature", name: "Warmth", from: "Cooler", to: "Warmer", min: -0.8, max: 0.8 },
  { key: "saturation", name: "Colors", from: "Paler", to: "Richer", min: 0, max: 2 },
  { key: "smoothing", name: "Skin", from: "Natural", to: "Smooth", min: 0, max: 1 },
];
const FINE: Bar<keyof Color>[] = [
  { key: "highlights", name: "Bright parts", from: "Darker", to: "Brighter", min: -1, max: 1 },
  { key: "shadows", name: "Dark parts", from: "Darker", to: "Brighter", min: -1, max: 1 },
  { key: "tint", name: "Tint", from: "Greener", to: "Pinker", min: -1, max: 1 },
];
const FILMED: Color = { exposure: 0, contrast: 0, highlights: 0, shadows: 0, temperature: 0, tint: 0, saturation: 1, smoothing: 0 };
const looks = (house: Color): [string, Color][] => [
  ["Automatic", house], ["As filmed", FILMED], ["Warm", { ...house, exposure: 0.08, temperature: 0.55, tint: -0.1 }], ["Fresh", { ...house, exposure: 0.25, temperature: -0.45, shadows: 0.1 }],
  ["Vivid", { ...house, contrast: 0.2, saturation: 1.4 }], ["Black & white", { ...house, contrast: 0.2, saturation: 0 }],
];

/** `still`: the picture the looks are shown on. */
export function ColorDialog({ value, still, graded, onGraded, onChange, ...common }: Common & {
  value: Color; still: string; graded: boolean; onGraded: (on: boolean) => void; onChange: (values: Partial<Color>, step: string) => void;
}) {
  const [house, setHouse] = useState<Color | null>(null), same = (a: Color) => JSON.stringify(a) === JSON.stringify(value);
  useEffect(() => { api.colorDefault().then(setHouse, () => {}); }, []);
  const set = (key: keyof Color, v: number) => onChange({ [key]: v }, `color ${key}`);
  return (
    <Dialog title="Color" picture={palette} beside onClose={common.onClose}>
      <ul className="looks">{house && looks(house).map(([name, look], i) => (
        <li key={name}><button type="button" aria-pressed={same({ ...value, ...look })} onClick={() => onChange(look, "look")}><Look id={`look-${i}`} look={look} still={still} />{name}</button></li>
      ))}</ul>
      <Sliders bars={COLOR} value={value} onChange={set} />
      <details><summary>Fine-tune</summary><Sliders bars={FINE} value={value} onChange={set} /></details>
      <label className="switch"><input type="checkbox" checked={!graded} onChange={e => onGraded(!e.target.checked)} />Compare with how it was filmed</label>
      <Foot {...common} />
    </Dialog>
  );
}
function Look({ id, look, still }: { id: string; look: Color; still: string }) {
  const grade = useRef<SVGSVGElement>(null);
  useEffect(() => { api.colorTables(look).then(t => { if (grade.current) { setGrade(grade.current, t); setBlur(grade.current, t.blur, 90); } }, () => {}); }, [look.exposure, look.temperature, look.saturation]);
  return <><img src={still} alt="" style={{ filter: `url(#${id})` }} /><Grade id={id} ref={grade} /></>;
}

// ---------- smoothness ----------

const SMOOTH: Bar<keyof Smoothness>[] = [
  { key: "closeups", name: "Close-ups", from: "None", to: "Strong", min: 0, max: 1.5 },
  { key: "zooms", name: "Slow zooms", from: "None", to: "Strong", min: 0, max: 2 },
  { key: "pauses", name: "Pauses", from: "Shorter", to: "Longer", min: -0.1, max: 0.5 },
];
const FEELS: [string, string, Smoothness][] = [
  ["Calm", "Soft cuts, and the camera hardly moves", { closeups: 0.4, zooms: 0.4, pauses: 0.15 }],
  ["Balanced", "Close-ups and zooms in moderation", { closeups: 1, zooms: 1, pauses: 0 }],
  ["Lively", "Bold close-ups and quick pauses", { closeups: 1.4, zooms: 1.6, pauses: -0.06 }],
];
export function SmoothDialog({ value, onChange, ...common }: Common & { value: Smoothness; onChange: (values: Partial<Smoothness>, step: string) => void }) {
  return (
    <Dialog title="Smoothness" picture={steady} beside onClose={common.onClose}>
      <ul className="feels">{FEELS.map(([name, text, feel]) => (
        <li key={name}><button type="button" aria-pressed={SMOOTH.every(({ key }) => feel[key] === value[key])} onClick={() => onChange(feel, "feel")}><b>{name}</b><span>{text}</span></button></li>
      ))}</ul>
      <Sliders bars={SMOOTH} value={value} onChange={(key, v) => onChange({ [key]: v }, `smooth ${key}`)} />
      <Foot {...common} />
    </Dialog>
  );
}
