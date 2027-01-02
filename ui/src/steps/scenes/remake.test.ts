import { beforeEach, expect, test, vi } from "vitest";
import jobsFile from "../../../../tests/server/fixtures/api/jobs.json";
import scenesFile from "../../../../tests/server/fixtures/api/scenes.json";
import { api, ApiError } from "../../api";
import { NO_MODELS } from "../../jobs";
import type { Job, Jobs, Scenes } from "../../types";

vi.stubGlobal("location", { pathname: "/" }); // route.ts reads the address when it loads
vi.stubGlobal("addEventListener", () => {});
vi.stubGlobal("setTimeout", (f: () => void) => f()); // no pause before it asks again
const { remake } = await import("./remake");

const HEARD = "The tied comes in.\n", RIGHT = "The tide comes in.\n";
/** The server, as far as this asks it. `made`: the script that its scenes are made by. `ends`: how an analysis does.
 *  `silent`: what gets no answer. */
let server: { script: string; made: string; job: Job; ends: Partial<Job>; silent: string }, did: string[];
const asked = async (what: string, does: () => void) => {
  if (server.silent === what) throw new ApiError(0, { code: "offline", error: "No answer." });
  did.push(what);
  does();
};
beforeEach(() => {
  const job = { ...(jobsFile as unknown as Jobs).jobs.analyze, state: "done", error: null } as Job;
  server = { script: `<!-- By the analysis. -->\n${HEARD}`, made: HEARD, job, ends: { state: "done" }, silent: "" };
  did = [];
  vi.spyOn(api, "script").mockImplementation(async () => ({ source: "generated", text: server.script }));
  vi.spyOn(api, "saveScript").mockImplementation(async (_, text) => {
    await asked(text === HEARD ? "the old script" : "the new script", () => { server.script = text; });
    return { source: "given", text };
  });
  vi.spyOn(api, "start").mockImplementation(async () => {
    await asked("start", () => { server.job = { ...job, state: "running" }; });
    return server.job;
  });
  vi.spyOn(api, "jobs").mockImplementation(async () => {
    if (server.job.state === "running") await asked("end", () => {
      server.job = { ...job, ...server.ends };
      if (server.job.state === "done") server.made = server.script;
    });
    return { running: null, jobs: { analyze: server.job } } as Jobs;
  });
  vi.spyOn(api, "scenes").mockImplementation(async () => {
    await asked("scenes", () => {});
    return { ...scenesFile, generated_at: server.made } as unknown as Scenes; // so that it is seen which these are
  });
  for (const part of ["cut", "color", "sound", "shots"] as const) vi.spyOn(api, part).mockResolvedValue(null as never);
});
const correct = (wrong = "tied") =>
  remake("tide", HEARD, text => text.replace(wrong, "tide"), () => { did.push("look at the jobs"); });

test("the script is changed, and the scenes are made by it", async () => {
  expect(await correct()).toMatchObject({ film: { S: { generated_at: RIGHT } }, script: RIGHT, wrong: null });
  expect(did).toEqual(["the new script", "start", "look at the jobs", "end", "look at the jobs", "scenes"]);
});

test("when they could not be made by it, the script is again the one that they are made by", async () => {
  const old = { film: { S: { generated_at: HEARD } }, script: HEARD };
  server.ends = { state: "stopped" };
  expect(await correct()).toMatchObject({ ...old, wrong: "It was stopped." });
  expect(server.script).toBe(HEARD);
  server.ends = { state: "failed", error: "ValueError: it broke" };
  expect(await correct()).toMatchObject({ ...old, wrong: "That did not work. It broke" });
  expect(server.script).toBe(HEARD);
  server.silent = "scenes"; // nobody answers any more once the script is back, or before
  await expect(correct()).rejects.toThrow("No answer.");
  expect(server.script).toBe(HEARD);
  server.silent = "the old script";
  expect(await correct()).toMatchObject({ ...old, wrong: "No answer." });
});

test("when no analysis can start, the script stays as it was", async () => {
  server.silent = "start";
  await expect(correct()).rejects.toThrow("No answer.");
  expect([server.script, did]).toEqual([HEARD, ["the new script", "the old script"]]);
});

test("where a tool is missing, the first step goes on with the changed script", async () => {
  server.ends = { state: "failed", error: `${NO_MODELS} Run: reel download-models` };
  expect([await correct(), server.script]).toEqual([null, RIGHT]);
});

test("a word that is not there starts nothing, unless the scenes are still to be made by the script", async () => {
  await expect(correct("tined")).rejects.toThrow("That word is not in what is said.");
  expect(did).toEqual([]);
  server.job.state = "interrupted";
  expect(await correct("tined")).toMatchObject({ script: HEARD, wrong: null });
  expect(did).toContain("end");
});
