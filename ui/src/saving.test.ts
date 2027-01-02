import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Edits as Edit, Look } from "./saving";

// what the browser would tell the page, and where the page went
const on: Record<string, (e: unknown) => void> = {}, went: string[] = [];
vi.stubGlobal("location", { pathname: "/" });
vi.stubGlobal("history", { pushState: (_: unknown, _title: string, path: string) => { went.push(path); } });
vi.stubGlobal("addEventListener", (name: string, f: () => void) => { on[name] = f; });
vi.stubGlobal("removeEventListener", (name: string) => { delete on[name]; });
const { go } = await import("./route"), { Edits, Queue, statusOf } = await import("./saving");

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });
test("the queue: a second after the last change, never two at once", async () => {
  const sent: ((ok: boolean) => void)[] = [], q = new Queue(() => new Promise(done => sent.push(done)), 1000);
  const settle = () => vi.advanceTimersByTimeAsync(0);
  q.put();
  await vi.advanceTimersByTimeAsync(900);
  q.put();
  await vi.advanceTimersByTimeAsync(900);
  expect(sent).toHaveLength(0);
  await vi.advanceTimersByTimeAsync(100);
  expect(sent).toHaveLength(1);
  q.put();
  await vi.advanceTimersByTimeAsync(5000);
  expect(sent).toHaveLength(1); // the first is not answered yet
  sent[0](true);
  await settle();
  expect(sent).toHaveLength(2);
  sent[1](true);
  await settle();
  expect([q.waiting, q.busy]).toEqual([false, false]);

  q.put();
  const left = q.flush(), twice = q.flush(); // leaving: at once
  await settle();
  sent[2](false);
  await settle();
  sent[3](false); // the second asks again
  expect(await Promise.all([left, twice])).toEqual([false, false]);
  expect(q.waiting).toBe(true);
  const last = q.flush();
  await settle();
  sent[4](true);
  expect(await last).toBe(true);
  expect(await q.flush()).toBe(true); // nothing to send
  expect(sent).toHaveLength(5);
});

/** Edits of a number, and what a step would draw: the number, the steps back, what its bar says, the message. */
function open(save: (e: Edit<number>) => unknown) {
  const first: Look<number> = { now: 0, steps: 0, saving: false, error: null };
  let look = first;
  const e: Edit<number> = new Edits(first, async () => save(e), 200, l => { look = l; });
  return { e, drawn: () => [look.now, look.steps, statusOf(look), look.error] };
}
const later = () => vi.advanceTimersByTimeAsync(200), settle = () => vi.advanceTimersByTimeAsync(0);

test("what the user changes is saved by itself, and taken back in steps", async () => {
  const sent: number[] = [], { e, drawn } = open(() => sent.push(e.now));
  e.undo(); // there is nothing to take back
  await later();
  expect([sent, drawn()]).toEqual([[], [0, 0, "", null]]);
  e.change(1);
  for (const x of [2, 3, 4]) e.change(x, "speed"); // a slider's way is one step
  expect(drawn()).toEqual([4, 2, "Saving…", null]);
  await later();
  expect([sent, drawn()]).toEqual([[4], [4, 2, "Saved", null]]);
  e.undo();
  e.change(5, "speed"); // moved again after undo: another step
  expect(drawn()).toEqual([5, 2, "Saving…", null]);
  e.undo();
  e.undo((now, was) => 10 * now + was); // as the step says
  await later();
  expect([sent, drawn()]).toEqual([[4, 10], [10, 0, "", null]]);
});

test("what the server made of it is not taken back, and what was before it only as far as the step says", async () => {
  const { e, drawn } = open(() => {});
  e.change(1, "speed");
  await later();
  e.restart(10);
  expect(drawn()).toEqual([10, 0, "", null]);
  e.change(11, "speed"); // the same slider: another step
  await later();
  expect(drawn()).toEqual([11, 1, "Saved", null]);
  e.restart(20, [5]);
  e.change(21, "speed");
  for (const x of [22, 23]) e.change(x, "tint"); // another slider
  expect(drawn()).toEqual([23, 3, "Saving…", null]);
  e.undo();
  expect(drawn()).toEqual([21, 2, "Saving…", null]);
  e.undo();
  expect(drawn()).toEqual([20, 1, "Saving…", null]);
  e.undo();
  expect(drawn()).toEqual([5, 0, "Saving…", null]);
});

test("what cannot be saved stays on the page, and goes with the next change", async () => {
  let wrong = true;
  const sent: number[] = [], { e, drawn } = open(() => {
    sent.push(e.now);
    if (wrong) throw new Error("No connection.");
  });
  e.change(1);
  await later();
  expect([sent, drawn()]).toEqual([[1], [1, 1, "", "No connection."]]);
  e.change(2);
  expect(drawn()).toEqual([2, 2, "Saving…", null]);
  await later();
  e.show({ error: null }); // the message is closed: it still does not say "Saved"
  expect(drawn()).toEqual([2, 2, "", null]);
  wrong = false;
  e.change(3);
  await later();
  expect([sent, drawn()]).toEqual([[1, 2, 3], [3, 3, "Saved", null]]);
});

test("it is saving for as long as something waits", async () => {
  const answers: (() => void)[] = [], { e, drawn } = open(() => new Promise<void>(done => answers.push(done)));
  e.change(1);
  await later();
  e.change(2); // while the first is on its way
  answers[0]();
  await settle();
  expect(drawn()).toEqual([2, 2, "Saving…", null]);
  await later();
  answers[1]();
  await settle();
  expect(drawn()).toEqual([2, 2, "Saved", null]);
});

test("Claude hears when its change is saved, or why it was not taken", async () => {
  const { e, drawn } = open(() => {
    if (e.now > 5) {
      e.refuse("Too much.");
      e.show({ now: 5 });
    }
  });
  expect(await e.told(() => e.change(3))).toBe(null);
  expect(await e.told(() => e.change(9))).toBe("Too much.");
  expect(drawn()).toEqual([5, 2, "", "Too much."]);
  expect(await e.told(() => e.change(1))).toBe(null);
});

test("nobody leaves with something unsaved, and what cannot be saved holds them once", async () => {
  let answer = () => {}, lost = (_why: Error) => {};
  const { e } = open(() => new Promise<void>((done, fail) => { answer = done; lost = fail; }));
  const asks = () => { // whether the browser asks before it closes the page
    const preventDefault = vi.fn();
    on.beforeunload({ preventDefault });
    return preventDefault.mock.calls.length > 0;
  };
  let close = e.guard();
  expect(asks()).toBe(false);
  e.change(1);
  expect(asks()).toBe(true);
  go("/p/tide/export");
  await settle();
  expect([went, asks()]).toEqual([[], true]); // it is on its way
  answer();
  await settle();
  expect([went, asks()]).toEqual([["/p/tide/export"], false]);
  go("/p/tide/scenes");
  expect(went).toHaveLength(2); // at once: whoever has left is not held again
  close();

  close = e.guard();
  e.change(2);
  for (const pages of [2, 3]) {
    go("/p/tide/export");
    await settle();
    lost(new Error("No connection."));
    await settle();
    expect([went.length, asks()]).toEqual([pages, true]);
  }
  close();

  close = e.guard();
  e.change(3);
  close(); // the step is closed: nothing is sent any more, and nobody is asked
  await later();
  go("/");
  expect([e.queue.waiting, went.at(-1), "beforeunload" in on]).toEqual([true, "/", false]);
});
