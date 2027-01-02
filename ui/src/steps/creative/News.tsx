import { ActionIcon, Button, Group, Text, Textarea } from '@mantine/core'
import { IconPlayerPlayFilled, IconX } from '@tabler/icons-react'
import { useRef, useState } from 'react'
import { api, type ApiError } from '../../api'
import { useJobsNow } from '../../jobs'
import type { Links } from '../../types'
import { Write } from '../../components/Claude'
import { minutes } from '../../components/format'
import { linksIn, type Card } from './doc'

/** The links of a video, as the server has them, and what there is to say of the last change. */
export const useNews = (slug: string) => {
  const { asked, refresh } = useJobsNow()
  const [links, setLinks] = useState<Links['links']>([])
  const [wrong, setWrong] = useState<string | null>(null)
  const last = useRef<Promise<string[] | null>>(Promise.resolve(null))

  /** One after the other. The links that there are then; null when it was refused. */
  const act = (what: () => Promise<Links>) => (last.current = last.current.then(async () => {
    setWrong(null)
    try {
      const { links } = await what()
      setLinks(links)
      refresh()
      return links.map(l => l.url)
    }
    catch (e) {
      setWrong((e as ApiError).message)
      return null
    }
  }))

  /** `change`: of the list as it is when its turn comes. Who types a link and then takes out another one saves twice
   *  in the same moment. */
  const save = (change: (urls: string[]) => string[]) => act(async () => {
    const urls = change((await api.links(slug)).links.map(l => l.url))
    if (urls.length > MOST) setWrong(`${MOST} links at the most.`)
    return api.saveLinks(slug, urls.slice(0, MOST))
  })

  const read = () => act(() => api.links(slug))
  const show = () => act(() => api.showLinks(slug))
  return { links, asked, wrong, setWrong, read, save, show }
}

/** The news that the user speaks about, by their links. Claude shows each on a split screen, where the video comes to it: along with its other
 *  ideas, or by itself once they press the button. `find`: the card that shows a link now; without it there are no ideas yet. */
export const News = ({ news: { links, asked, wrong, setWrong, save, show }, heard, find, onWatch }: {
  news: ReturnType<typeof useNews>
  heard: boolean
  find?: (url: string) => Card | undefined
  onWatch?: (card: Card) => void
}) => {
  const [text, setText] = useState('')

  const add = async (what: string) => {
    const found = linksIn(what)
    if (!found.length) return setWrong(what.trim() ? 'That is no link. It begins with https://' : null)
    const all = await save(urls => [...new Set([...urls, ...found])])
    const stays = all ? found.filter(url => !all.includes(url)).join('\n') : what // one too many, or all when refused
    setText(now => (now && now !== what ? now : stays)) // they can have typed on meanwhile
  }

  const left = find ? links.filter(l => !find(l.url)) : []
  const more = left.filter(l => !asked.includes(l.url))
  return (
    <div className="news">
      {links.length > 0 && (
        <ul>
          {links.map(({ url, why }) => {
            const card = find?.(url)
            const [, host, path] = /^https?:\/\/(?:www\.)?([^/]*)(.*)$/i.exec(url)!
            return (
              <li key={url}>
                <div>
                  <a href={url} target="_blank" rel="noreferrer" title={url}>
                    <b>{host}</b>
                    <Text span size="sm" c="dimmed">{path}</Text>
                  </a>
                  {find && !card && (
                    <Text size="sm" c="dimmed">
                      {why ?? (heard && asked.includes(url) ? 'Claude is on it…' : 'Not in your video yet')}
                    </Text>
                  )}
                </div>
                {card && card.start !== null && (
                  <Button variant="light" size="xs" onClick={() => onWatch!(card)} leftSection={<IconPlayerPlayFilled size={12} />}>
                    {`At ${minutes(card.start)}`}
                  </Button>
                )}
                <ActionIcon
                  variant="light"
                  color="gray"
                  size="lg"
                  aria-label={`Take out ${host}`}
                  onClick={() => save(urls => urls.filter(u => u !== url))}
                >
                  <IconX size={16} />
                </ActionIcon>
              </li>
            )
          })}
        </ul>
      )}
      <Textarea
        rows={links.length ? 1 : 2}
        value={text}
        aria-label="Links to news articles"
        placeholder="Paste the links here, https://…"
        error={wrong}
        onChange={e => setText(e.target.value)}
        onBlur={() => add(text)}
        onPaste={(e) => {
          const what = e.clipboardData.getData('text')
          if (!text.trim() && linksIn(what).length) {
            e.preventDefault()
            add(what)
          }
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
            e.preventDefault()
            add(text)
          }
        }}
      />
      {left.length > 0 && (asked.length > 0 && !heard
        ? <Write why="Claude does not hear this page now." say="Show my news links in the video" />
        : more.length > 0 && (
          <Group>
            <Button size="xs" onClick={show}>{more.length === 1 ? 'Show it in my video' : 'Show them in my video'}</Button>
          </Group>
        ))}
    </div>
  )
}

const MOST = 12 // as shared.Links has it
