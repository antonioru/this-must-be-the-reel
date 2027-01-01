import { expect, test, vi } from "vitest";
import projects from "../../../../tests/server/fixtures/api/projects.json";
import script from "../../../../tests/server/fixtures/api/script.json";
import type { Card } from "../../types";
import { bytes, minutes, when } from "../../components/format";

vi.stubGlobal("location", { pathname: "/" }); // route.ts reads the address when it loads
vi.stubGlobal("addEventListener", () => {});
const { about, decode, isScript, left, plain, respelled, stands } = await import("./start");

test("where a video stands", () => {
  expect((projects.projects as Card[]).map(stands)).toMatchInlineSnapshot(`
    [
      "Working on it…",
      "Ready to analyze",
      "Next: scenes",
      "Ready to analyze",
      "Finished",
      "Video file not found",
    ]
  `);
});

test("a script's text", () => {
  expect(decode(new TextEncoder().encode("caf\u00e9").buffer)).toBe("caf\u00e9");
  expect(decode(new Uint8Array([99, 97, 102, 0xe9]).buffer)).toBe("caf\u00e9");
  expect(plain(script.text)).toMatch(/^Every morning[^]*the ferry goes\.\n$/);
  expect(respelled("Asmulia met Asmulia's friend (Asmuliana).", "Asmulia", "$& Åse")).toBe("$& Åse met $& Åse's friend (Asmuliana).");
  expect(respelled("Is it C++? Yes: C++.", "C++", "Rust")).toBe("Is it Rust? Yes: Rust.");
  expect(respelled("700 dollars, or 700.", "700", "700 dollars")).toBe("700 dollars, or 700 dollars."); // what reads right stays
  expect(respelled("the the cat", "the the", "the")).toBe("the cat");
  expect(["a.SRT", "my.notes.md", "a.docx", "txt"].map(isScript)).toEqual([true, true, false, false]);
});

test("how long it takes", () => {
  expect([about(725), about(30)]).toEqual(["about 3 minutes", "about 1 minute"]);
  const start = "2026-12-20T10:00:00Z", at = (s: number) => Date.parse(start) + s * 1000;
  expect([left(start, 0.05, at(60)), left(start, 0.5, at(5)), left(start, 0.5, at(120)), left(start, 0.9, at(180))]).toEqual([null, null, "about 2 minutes left", "less than a minute left"]);
});

test("sizes, lengths and days", () => {
  const now = new Date(2026, 11, 20, 18, 30);
  expect([minutes(724.6), minutes(59.9), minutes(0)]).toEqual(["12:05", "1:00", "0:00"]);
  expect([bytes(1.5e9), bytes(8.2e8), bytes(2000)]).toEqual(["1.5 GB", "820 MB", "2 KB"]);
  expect(when(new Date(2026, 11, 20, 18, 5).getTime(), now)).toBe("today 18:05");
  expect(when(new Date(2026, 11, 19, 23, 5).getTime(), now)).toBe("yesterday");
  expect(when(new Date(2024, 11, 19).getTime(), now)).toBe("19 December 2024");
});
