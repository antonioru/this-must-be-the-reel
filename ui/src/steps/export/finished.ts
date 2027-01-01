import type { Credit, Export } from "../../types";

// Export's own logic, without React.

/** What goes under the post: the credits that a licence asks for, one a line, each once. */
export const toPaste = (credits: Credit[]): string => [...new Set(credits.filter(c => c.licence === "credit").map(c => c.text))].join("\n");
/** The sounds that nobody says who made. */
export const unknown = (credits: Credit[]): string => credits.filter(c => c.licence === "unknown").map(c => c.file).join(", ");

/** The words of the captions that sound like others in the finished video: they may be written wrong. */
export const doubts = (captions: Export["captions"]): { at: number; written: string; heard: string }[] =>
  (captions?.to_check ?? []).flatMap(({ at, text }) => {
    const m = /captioned "(.*?)", heard "(.*?)"/.exec(text);
    return m ? [{ at, written: m[1], heard: m[2] }] : [];
  });
