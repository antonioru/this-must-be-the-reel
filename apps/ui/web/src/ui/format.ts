/** Seconds as 1:04.2 */
export const clock = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;
/** A length as 12:05 */
export const minutes = (s: number) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;
/** 1.5 GB, 820 MB, 2 KB, as the Finder counts */
export const bytes = (n: number) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.ceil(n / 1e3)} KB`);
/** today 18:05, yesterday, 19 December, 19 December 2024 */
export function when(time: string | number, now = new Date()): string {
  const t = new Date(time), day = (back: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - back).toDateString();
  if (t.toDateString() === day(0)) return `today ${t.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
  if (t.toDateString() === day(1)) return "yesterday";
  return t.toLocaleDateString("en-GB", { day: "numeric", month: "long", ...(t.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) });
}
