import { beforeEach, expect, test, vi } from "vitest";
import project from "../../tests/server/fixtures/api/project.json";
import type { Detail, StageState } from "./types";

const location = { pathname: "/" }, on: Record<string, () => void> = {};
const history = { pushState: (_: unknown, __: string, p: string) => { location.pathname = p; }, replaceState: (_: unknown, __: string, p: string) => { location.pathname = p; } };
vi.stubGlobal("location", location);
vi.stubGlobal("history", history);
vi.stubGlobal("addEventListener", (name: string, f: () => void) => { on[name] = f; });
const { firstStage, go, opens, parse, setGuard } = await import("./route");
beforeEach(() => setGuard(null));

test("addresses", () => {
  expect(parse("/")).toEqual({ at: "home" });
  expect(parse("/p/harbour-walk")).toEqual({ at: "reel", slug: "harbour-walk", stage: null });
  expect(parse("/p/edit/scenes")).toEqual({ at: "reel", slug: "edit", stage: "scenes" });
  expect(parse("/p/a/render")).toEqual({ at: "reel", slug: "a", stage: null });
  for (const p of ["/p/", "/p/Harbour", "/p/a--b", "/p/..", "/p/a/scenes/more", "/elsewhere", "/new"]) expect(parse(p), p).toEqual({ at: "home" });
});

test("a video opens at the first step that is not behind the user", () => {
  const as = (analysis: string, scenes: string, creative: string, exported: string, more = {}) => ({
    single: false, summary: project.summary,
    stages: Object.fromEntries(Object.entries({ analysis, scenes, creative, export: exported }).map(([k, state]) => [k, { state, note: "" } as StageState])), ...more,
  } as Pick<Detail, "stages" | "summary" | "single">);
  const none = { summary: null };
  expect(firstStage(as("ready", "blocked", "blocked", "blocked", none))).toBe("analysis");
  expect(firstStage(as("attention", "blocked", "blocked", "blocked", none))).toBe("analysis"); // it failed
  expect(firstStage(as("running", "done", "done", "done"))).toBe("analysis");
  expect(firstStage(as("attention", "ready", "blocked", "blocked"))).toBe("scenes"); // the script it wrote itself is nobody's matter here
  expect(firstStage(as("done", "done", "attention", "ready"))).toBe("creative");
  expect(firstStage(as("done", "done", "done", "ready"))).toBe("export");
  expect(firstStage(as("blocked", "ready", "blocked", "ready", { single: true }))).toBe("scenes");
  const early = as("done", "ready", "blocked", "blocked");
  expect((["analysis", "scenes", "creative", "export"] as const).map(s => opens(early, s))).toEqual([true, true, false, false]);
});

test("unsaved changes are asked about, going away and going back", () => {
  go("/p/edit/scenes");
  let leave = null as (() => void) | null;
  setGuard(f => { leave = f; });
  go("/");
  expect(location.pathname).toBe("/p/edit/scenes");
  leave!();
  expect(location.pathname).toBe("/");
  leave = null;
  location.pathname = "/p/edit/scenes"; // the browser's back button
  on.popstate();
  expect(location.pathname).toBe("/"); // still there, asking
  leave!();
  expect(location.pathname).toBe("/p/edit/scenes");
});
