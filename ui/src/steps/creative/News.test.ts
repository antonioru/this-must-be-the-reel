import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, test, vi } from "vitest";
import { JobsContext, type JobsNow } from "../../jobs";
import { useNews } from "./News";

afterEach(() => { vi.unstubAllGlobals(); });
test("the links: each save goes by what the one before it came to", async () => {
  let kept = ["https://a.com/"], news!: ReturnType<typeof useNews>;
  vi.stubGlobal("fetch", async (_: string, { method, body }: { method: string; body: string }) => {
    const sent = method === "PUT" ? (JSON.parse(body).links as { url: string }[]).map(l => l.url) : kept;
    await new Promise(r => setTimeout(r, 5));
    if (sent.includes("https://no.com/")) return Response.json({ error: "No.", code: "invalid" }, { status: 400 });
    return Response.json({ links: (kept = sent).map(url => ({ url, why: null })) });
  });
  const Page = () => { news = useNews("a-reel"); return null; };
  const value = { asked: [], refresh() {} } as unknown as JobsNow;
  renderToStaticMarkup(createElement(JobsContext.Provider, { value }, createElement(Page)));
  const add = (url: string) => news.save(urls => [...urls, url]);
  const out = (url: string) => news.save(urls => urls.filter(u => u !== url));
  // one that is typed is saved as its field is left, by the press that takes out another
  const at_once = [add("https://b.com/"), out("https://a.com/"), add("https://no.com/"), add("https://c.com/")];
  expect(await Promise.all(at_once)).toEqual(
    [["https://a.com/", "https://b.com/"], ["https://b.com/"], null, ["https://b.com/", "https://c.com/"]]);
  kept.push("https://claude.com/"); // it puts one on the list too, when the user gives it one in the chat
  for (let i = 0; i < 10; i++) await add(`https://more.com/${i}`);
  expect([kept.length, kept[2], kept[11]]).toEqual([12, "https://claude.com/", "https://more.com/8"]); // 12 at the most
});
