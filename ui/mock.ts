import { readFileSync } from "node:fs";
import type { Plugin } from "vite";

const read = (name: string) => JSON.parse(readFileSync(new URL(`../tests/server/fixtures/api/${name}.json`, import.meta.url), "utf8"));

// method and path after /api → fixture; `:p` is any reel (as ROUTES of tests/server/test_fixtures.py). The reels and their jobs: below
const ROUTES: [RegExp, string][] = Object.entries({
  "POST /projects": "project-new", "POST /uploads": "recording-check",
  "(GET|POST|DELETE) /models": "models",
  "(GET|PUT) :p/script": "script", "GET :p/scenes": "scenes", "(GET|PUT) :p/cut": "cut", "(GET|PUT) :p/shots": "shots", "(GET|PUT) :p/links": "links", "POST :p/links/show": "links", "(GET|PUT) :p/color": "color",
  "(GET|PUT) :p/sound": "sound", "GET :p/sound-level": "sound-level", "GET /color/default": "color-default",
  "GET /color/schema": "color-schema", "GET /color/tables": "color-tables", "GET /sound/schema": "sound-schema",
  "(GET|PUT) :p/creative": "creative", "GET /library": "library", "POST /library/\\w+": "library-file",
  "PUT /library/sfx/[^/]+/credit": "library", "GET :p/exports": "exports", "(GET|PUT) :p/cover": "cover", "POST :p/cover/auto": "cover",
}).map(([k, file]) => [new RegExp(`^${k.replace(":p", "/projects/[a-z0-9-]+")}$`), file]);

const STAGE = { analyze: "analysis", export: "export" } as Record<string, string>;

/** `pnpm mock`: the page on the example answers, without the server. On the page's address, ?job=running|failed|done says how the
 *  last job stands and &kind=analyze|creative|… which one it is (else the export); both hold until others are asked for. Stop and
 *  start change them too. There are no videos, pictures or sounds: those answer 404. */
export function mock(): Plugin {
  let job = "running", kind = "export", since = new Date().toISOString();
  const set = (j: string, k: string) => { [job, kind, since] = [j, k, new Date().toISOString()]; };
  return {
    name: "mock",
    configureServer: vite => void vite.middlewares.use((req, res, next) => {
      const { pathname, searchParams: q } = new URL(req.url!, "http://mock"), method = req.method;
      if (q.has("job")) set(q.get("job")!, q.get("kind") ?? "export");
      if (!pathname.startsWith("/api/")) return next();
      const answer = (code: number, body: unknown) => res.writeHead(code, { "Content-Type": "application/json" }).end(JSON.stringify(body));
      const path = pathname.slice(4), slug = /^\/projects\/([a-z0-9-]+)/.exec(path)?.[1], started = /\/jobs\/(\w+)$/.exec(path)?.[1];
      if (started && method !== "GET") set(method === "POST" ? "running" : "stopped", started);

      const all = read("projects"), jobs = read("jobs"), on = job === "running";
      Object.assign(all.projects[0].stages[STAGE[kind] ?? "creative"], { state: on ? "running" : job === "done" ? "done" : "attention", note: "" });
      if (kind !== "export") all.projects[0].stages.export = { state: "ready", note: "" };
      jobs.jobs.export = { ...jobs.jobs.export, state: "done" };
      Object.assign(jobs.jobs[kind], { state: job, started: since, ended: on ? null : since, error: job === "failed" ? "The example of what went wrong." : null });
      all.running = jobs.running = on ? { ...jobs.running, kind, started: since } : null;

      const card = all.projects.find((c: { slug: string }) => c.slug === slug);
      const file = ROUTES.find(([r]) => r.test(`${method} ${path}`))?.[1];
      if (slug && !card) return answer(404, { error: `No such reel in the examples: ${slug}`, code: "invalid" });
      if (started) return answer(method === "POST" ? 202 : 200, jobs.jobs[started]);
      if (path === `/projects/${slug}/jobs`) return answer(200, jobs);
      if (path === `/projects/${slug}`) return answer(200, { ...read("project"), ...card });
      if (path === "/projects" && method === "GET") return answer(200, all);
      if (path === "/page") return void setTimeout(() => answer(200, {}), 25000); // nobody has it do anything
      if (!file) return answer(404, { error: `Not in the example answers: ${path}`, code: "invalid" });
      answer(method === "POST" && !/show$|auto$/.test(path) ? 201 : 200, read(file));
    }),
  };
}
