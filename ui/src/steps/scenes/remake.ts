// The scenes, worked out again by a changed script: what the first page does, without leaving this one.
import { api } from "../../api";
import { ended, failure, NO_MODELS, over } from "../../jobs";
import { plain } from "../upload/start";
import { load, type Film } from "./edit";

/** Changes the script, and waits until the scenes are made by it. `made`: the script that they are made by now.
 *  `onJob`: a job has begun, or ended. Gives the scenes as they are then, with the script that those are made by, and
 *  why the change is not in them (`wrong`); null where a tool is missing, which the first step fetches. Throws why it
 *  could not begin, or why the scenes do not come. */
export async function remake(
  slug: string, made: string, change: (script: string) => string, onJob: () => void,
): Promise<{ film: Film; script: string; wrong: string | null } | null> {
  const was = plain(await api.script(slug)), now = change(was);
  // when the last analysis did not get to its end, it can be right already, and the scenes are not
  if (now === made && !over((await api.jobs(slug)).jobs.analyze)) throw new Error("That word is not in what is said.");
  const back = () => api.saveScript(slug, was); // it stays the one that the scenes are made by
  await api.saveScript(slug, now);
  const begun = await api.start(slug, "analyze").catch(async e => {
    await back();
    throw e;
  });
  onJob();
  const job = await ended(slug, begun);
  onJob();
  if (job.error?.startsWith(NO_MODELS)) return null;
  if (job.state === "done") return { film: await load(slug), script: now, wrong: null };
  const wrong = await back().then(() => failure(job) || "It was stopped.", (e: Error) => e.message);
  return { film: await load(slug), script: made, wrong };
}
