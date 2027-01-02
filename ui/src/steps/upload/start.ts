// What the Upload step says and reads, without React.
import { firstStage } from "../../route";
import type { Card, Script } from "../../types";

const NEXT = { analysis: "Ready to analyze", scenes: "Next: scenes", creative: "Next: creative", export: "Next: export" };
/** Where a video stands, in its card. */
export function stands({ stages, problem }: Card): string {
  if (problem) return "Video file not found";
  const at = Object.values(stages).find(s => s.state === "running");
  if (at) return "Working on it…";
  return stages.export.state === "done" ? "Finished" : NEXT[firstStage({ stages, summary: stages.scenes.state === "blocked" ? null : ({} as never), single: false })];
}

/** For an <img> that is not there: nothing, not the browser's broken picture. */
export const noFrame = (e: { currentTarget: HTMLImageElement }) => { e.currentTarget.src = "data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAA="; };

export const isScript = (name: string) => /\.(md|markdown|txt|srt|vtt)$/i.test(name);
/** A text file's contents: UTF-8, or else what Windows used to write (many subtitle files), as the engine reads them. */
export function decode(data: ArrayBuffer): string {
  try { return new TextDecoder("utf-8", { fatal: true }).decode(data); } catch { return new TextDecoder("windows-1252").decode(data); }
}
/** What is said, for the user to read: a script that the analysis wrote has a comment at its head, which goes. */
export const plain = ({ text, source }: Script): string =>
  (source === "generated" ? `${text.replace(/<!--.*?-->/gs, "").trim()}\n` : text);
/** A sentence that the analysis left out of the script it wrote: in its place, in brackets
 *  (engine/analysis/write_script.py). `at`: in the uploaded video. */
export type Remark = { note: string; at: string; text: string };
export const remarksIn = (script: string): Remark[] =>
  [...script.matchAll(/\[Left out at (\d+:\d\d): ([^\]]*)\]/g)].map(([note, at, text]) => ({ note, at, text }));
export const putBack = (script: string, { note, text }: Remark): string => script.replace(note, () => text);
/** A word (or a few) written another way, wherever it stands by itself and does not read so already: "700 dollars" needs no more dollars. */
export const respelled = (text: string, wrong: string, right: string): string => {
  const any = (right.includes(wrong) ? [right, wrong] : [wrong]).map(x => x.replace(/[\\^$.*+?()[\]{}|]/g, "\\$&")).join("|");
  return text.replace(new RegExp(`(?<![\\p{L}\\p{N}])(?:${any})(?![\\p{L}\\p{N}])`, "gu"), () => right);
};

/** How long an analysis takes: about a quarter of the video. */
export const about = (seconds: number): string => { const min = Math.max(1, Math.round(seconds / 4 / 60)); return `about ${min} minute${min > 1 ? "s" : ""}`; };
/** How long something still takes, by how long it took so far; null: too early to tell. */
export function left(started: string, share: number, now = Date.now()): string | null {
  const gone = (now - Date.parse(started)) / 1000, s = share > 0 ? (gone * (1 - share)) / share : 0;
  if (share < 0.08 || gone < 10) return null;
  return s < 50 ? "less than a minute left" : `about ${Math.round(s / 60) || 1} minute${Math.round(s / 60) > 1 ? "s" : ""} left`;
}
