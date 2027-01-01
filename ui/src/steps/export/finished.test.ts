import { expect, test } from "vitest";
import file from "../../../../tests/server/fixtures/api/exports.json";
import type { Credit, Exports } from "../../types";
import { doubts, toPaste, unknown } from "./finished";

const { credits, exports } = file as Exports;

test("the text to copy: the credits that are asked for, and no unknown one", () => {
  expect(toPaste(credits)).toBe('"Soft wave" by Example Sounds (CC BY 4.0)');
  const pop: Credit = { file: "pop.mp3", licence: "credit", text: "“Pop” by Somebody (CC BY 4.0)" };
  expect(toPaste([pop, { ...pop, file: "pop2.mp3" }, ...credits])).toBe('“Pop” by Somebody (CC BY 4.0)\n"Soft wave" by Example Sounds (CC BY 4.0)');
  expect(toPaste(credits.filter(c => c.licence !== "credit"))).toBe("");
  expect(unknown([{ ...pop, licence: "unknown" }, pop])).toBe("pop.mp3");
});

test("the words to look at again", () => {
  expect(doubts(exports[0].captions)).toEqual([{ at: 9.78, written: "tidemark", heard: "tide mark" }, { at: 14.9, written: "gulls", heard: "girls" }]);
  expect(doubts(null)).toEqual([]);
});
