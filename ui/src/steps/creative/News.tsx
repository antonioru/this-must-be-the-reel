import { ActionIcon, Button, Group, Text, Textarea } from "@mantine/core";
import { IconPlayerPlayFilled, IconX } from "@tabler/icons-react";
import { useState } from "react";
import { api, type ApiError } from "../../api";
import { useJobsNow } from "../../jobs";
import type { Links } from "../../types";
import { Write } from "../../components/Claude";
import { minutes } from "../../components/format";
import { linksIn, type Card } from "./doc";

/** The links of a video, as the server has them, and what there is to say of the last change. */
export function useNews(slug: string) {
  const { asked, refresh } = useJobsNow(), [links, setLinks] = useState<Links["links"]>([]), [wrong, setWrong] = useState<string | null>(null);
  const act = async (what: Promise<Links>, says: string | null = null): Promise<boolean> => {
    setWrong(says);
    try { setLinks((await what).links); refresh(); return true; } catch (e) { setWrong((e as ApiError).message); return false; }
  };
  return { links, asked, wrong, setWrong, read: () => act(api.links(slug)), save: (urls: string[], says?: string | null) => act(api.saveLinks(slug, urls), says), show: () => act(api.showLinks(slug)) };
}

/** The news that the user speaks about, by their links. Claude shows each on a split screen, where the video comes to it: along with its other
 *  ideas, or by itself once they press the button. `find`: the card that shows a link now; without it there are no ideas yet. */
export function News({ news: { links, asked, wrong, setWrong, save, show }, heard, find, onWatch }: {
  news: ReturnType<typeof useNews>; heard: boolean; find?: (url: string) => Card | undefined; onWatch?: (card: Card) => void;
}) {
  const [text, setText] = useState("");
  const add = async (what: string) => {
    const found = linksIn(what), urls = [...new Set([...links.map(l => l.url), ...found])];
    if (urls.length === links.length) setWrong(what.trim() && !found.length ? "That is no link. It begins with https://" : null);
    else {
      const ok = await save(urls.slice(0, MOST), urls.length > MOST ? `${MOST} links at the most.` : null);
      setText(now => ok ? (now === what ? "" : now) : now || what); // they can have typed on meanwhile
    }
  };
  const left = find ? links.filter(l => !find(l.url)) : [], more = left.filter(l => !asked.includes(l.url));
  return (
    <div className="news">
      {links.length > 0 && <ul>{links.map(({ url, why }) => {
        const card = find?.(url), [, host, path] = /^https?:\/\/(?:www\.)?([^/]*)(.*)$/i.exec(url)!;
        return (
          <li key={url}>
            <div><a href={url} target="_blank" rel="noreferrer" title={url}><b>{host}</b><Text span size="sm" c="dimmed">{path}</Text></a>
              {find && !card && <Text size="sm" c="dimmed">{why ?? (heard && asked.includes(url) ? "Claude is on it…" : "Not in your video yet")}</Text>}</div>
            {card && card.start !== null && <Button variant="light" size="xs" onClick={() => onWatch!(card)} leftSection={<IconPlayerPlayFilled size={12} />}>At {minutes(card.start)}</Button>}
            <ActionIcon variant="light" color="gray" size="lg" aria-label={`Take out ${host}`} onClick={() => save(links.map(l => l.url).filter(u => u !== url))}><IconX size={16} /></ActionIcon>
          </li>
        );
      })}</ul>}
      <Textarea rows={links.length ? 1 : 2} value={text} aria-label="Links to news articles" placeholder="Paste the links here, https://…" error={wrong} onChange={e => setText(e.target.value)} onBlur={() => add(text)}
        onPaste={e => { const what = e.clipboardData.getData("text"); if (!text.trim() && linksIn(what).length) { e.preventDefault(); add(what); } }}
        onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); add(text); } }} />
      {left.length > 0 && (asked.length > 0 && !heard ? <Write why="Claude does not hear this page now." say="Show my news links in the video" />
        : more.length > 0 && <Group><Button size="xs" onClick={show}>{more.length === 1 ? "Show it in my video" : "Show them in my video"}</Button></Group>)}
    </div>
  );
}
const MOST = 12; // as shared.Links has it
