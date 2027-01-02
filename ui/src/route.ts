import { useSyncExternalStore, type MouseEvent } from "react";
import type { Detail, Stage } from "./types";

/** The steps, in their order. */
export const STAGES: Stage[] = ["analysis", "scenes", "creative", "export"];
/** The wizard: `/` is its first step for a new video, `/p/<slug>/<stage>` a step of one. */
export type Route = { at: "home" } | { at: "reel"; slug: string; stage: Stage | null };

export function parse(path: string): Route {
  const [, slug, stage] = /^\/p\/([a-z0-9]+(?:-[a-z0-9]+)*)(?:\/([a-z]+))?\/?$/.exec(path) ?? [];
  return slug ? { at: "reel", slug, stage: STAGES.find(s => s === stage) ?? null } : { at: "home" };
}
export const stagePath = (slug: string, stage: Stage) => `/p/${slug}/${stage}`;

/** The step a video opens at: the first one that is not behind the user. The scenes are, once they are saved; Creative once it has run. */
export function firstStage({ stages, summary, single }: Pick<Detail, "stages" | "summary" | "single">): Stage {
  if (single) return "scenes";
  if (!summary || stages.analysis.state === "running") return "analysis";
  if (stages.scenes.state !== "done") return "scenes";
  return stages.creative.state === "done" || stages.export.state === "done" ? "export" : "creative";
}
/** Whether a step can be opened now. */
export const opens = ({ stages, summary, single }: Pick<Detail, "stages" | "summary" | "single">, s: Stage): boolean =>
  s === "analysis" ? !single : (single || !!summary) && stages[s].state !== "blocked";

// ---------- history ----------

let here = location.pathname, guard: ((leave: () => void) => void) | null = null;
const listeners = new Set<() => void>();
const show = (path: string) => { here = path; listeners.forEach(f => f()); };

/** Whoever has unsaved changes is asked before the page goes elsewhere, and calls `leave` if it may. One at a time; null: nobody. */
export function setGuard(ask: typeof guard): void { guard = ask; }

export function go(path: string, { replace = false } = {}): void {
  if (path === here) return;
  const leave = () => { history[replace ? "replaceState" : "pushState"](null, "", path); show(path); };
  guard ? guard(leave) : leave();
}
addEventListener("popstate", () => {
  const to = location.pathname;
  if (!guard || to === here) return show(to);
  history.pushState(null, "", here); // ponytail: back on the page that asks, which forgets what "forward" was
  guard(() => { history.pushState(null, "", to); show(to); });
});

export const useRoute = (): Route => parse(useSyncExternalStore(f => (listeners.add(f), () => listeners.delete(f)), () => here));

/** For an <a href>: goes there without loading the page again; a click with a modifier stays the browser's. */
export function follow(e: MouseEvent<HTMLAnchorElement>): void {
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return;
  e.preventDefault();
  go(e.currentTarget.pathname);
}
