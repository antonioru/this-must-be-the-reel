// Between this page and Claude, who is in the conversation that opened it (server/claude.py). The page asks what to do and is held until there is
// something: to say what the user has in front of them, to make changes as its own buttons do, to go to a step, or to read something again. Then it
// asks anew, with what came of it.
import { useEffect, useLayoutEffect, useRef } from "react";
import { api, type ApiError } from "./api";
import { go, parse, stagePath } from "./route";
import type { About, Change, Said, Stage, Told } from "./types";

/** What a step lends Claude while it is open. */
type Hands = {
  stage: Stage;
  about?: () => About;
  ready?: () => Promise<unknown>; // what was changed by hand is saved: Claude reads the files
  make?: (changes: Change[]) => Promise<string | null>; // makes them, and says what could not be done
  open?: () => void; // without `make`: what the step shows before there is something to change goes
  reload?: () => unknown; // something that it shows is new on the disk
};
let hands: { current: Hands } | null = null;
export function useHands(mine: Hands): void {
  const now = useRef(mine);
  useLayoutEffect(() => { now.current = mine; });
  useEffect(() => { hands = now; return () => { if (hands === now) hands = null; }; }, []);
}

const pause = (ms: number) => new Promise(r => setTimeout(r, ms));
const where = () => { const r = parse(location.pathname); return r.at === "reel" ? { reel: r.slug, stage: r.stage } : { reel: null, stage: "analysis" as const }; };

async function make({ reel, stage, changes }: Extract<Told, { do: "make" }>): Promise<string | null> {
  if (where().reel !== reel) return "The page does not show that video any more, so nothing was changed.";
  if (where().stage !== stage) go(stagePath(reel, stage)); // what they are about to see is there
  for (let i = 0; i < 100; i++) {
    const it = hands?.current;
    if (it?.stage === stage && it.make) return it.make(changes);
    if (it?.stage === stage) it.open?.();
    await pause(150);
  }
  return "That step takes no changes now, so nothing was changed.";
}
async function act(told: Told): Promise<Said> {
  let wrong: string | null = null;
  try {
    if (told.do === "make") wrong = await make(told);
    else if (told.do === "open") {
      go(stagePath(told.reel, told.stage));
      document.dispatchEvent(new Event("visibilitychange")); // useJobs asks anew then, and not in ten seconds
    } else await (told.do === "look" ? hands?.current.ready?.() : hands?.current.reload?.());
  } catch (e) {
    wrong = (e as Error).message;
  }
  return { id: told.id, ...where(), about: hands?.current.about?.() ?? {}, wrong };
}

/** For as long as the page is open. Of several, the one that the user used last is meant. */
export async function listen(): Promise<void> {
  const page = Math.random().toString(36).slice(2);
  let used = Date.now(), asked = 0, said: Said | null = null, asking: AbortController | null = null;
  const touched = () => { used = Date.now(); if (used - asked > 5000) asking?.abort(); }; // asks again, and so says that it is this one
  addEventListener("focus", touched);
  addEventListener("pointerdown", touched, true);
  for (;;) {
    let told: Told | object = {};
    asking = new AbortController();
    asked = Date.now();
    try {
      told = await api.page({ page, used: used / 1000, said }, asking.signal);
      said = null;
    } catch (e) {
      if ((e as ApiError).status === 409) return; // a server for one edit: nobody has it opened from a conversation
      if (!asking.signal.aborted) await pause(3000);
    }
    asking = null;
    if ("id" in told) said = await act(told as Told);
  }
}
