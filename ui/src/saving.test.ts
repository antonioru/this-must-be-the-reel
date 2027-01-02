import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Queue } from "./saving";

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });
test("the queue: a second after the last change, never two at once", async () => {
  const sent: ((ok: boolean) => void)[] = [], q = new Queue(() => new Promise(done => sent.push(done)));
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
