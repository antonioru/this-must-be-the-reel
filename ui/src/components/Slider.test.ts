import { expect, test } from "vitest";
import { grip } from "./Slider";

/** What comes of events, in the order in which Chrome sends them. */
function after(...events: [name: "down" | "input" | "cancel" | "done", value?: unknown][]) {
  const came: unknown[] = [], hand = grip(v => came.push(v), () => came.push("let go"));
  for (const [name, value] of events) (hand[name] as (value?: unknown) => void)(value);
  return came;
}

test("a slider goes along with the mouse, the keys and a finger, and says once that it was let go", () => {
  expect(after(["down", true], ["input", 1.1], ["input", 1.2], ["done"], ["done"])).toEqual([1.1, 1.2, "let go"]);
  expect(after(["input", 1.01], ["done"], ["input", 1.02], ["done"])).toEqual([1.01, "let go", 1.02, "let go"]);
  expect(after(["down", false], ["input", 1.1], ["input", 1.11], ["input", 1.12], ["done"], ["done"])).toEqual([1.11, 1.12, "let go"]);
  expect(after(["down", false], ["input", 1.1], ["done"])).toEqual([1.1, "let go"]); // a tap
  expect(after(["down", true], ["done"])).toEqual([]);
});

test("a finger that pushes the page over it changes nothing", () => {
  expect(after(["down", false], ["input", 1.1], ["cancel"], ["done"], ["down", false], ["done"])).toEqual([]);
});
