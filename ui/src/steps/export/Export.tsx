import { Anchor, Button, Card, Group, Loader, Modal, Stack, Text, Textarea, ThemeIcon, Title } from '@mantine/core'
import {
  IconArrowLeft, IconCheck, IconDownload, IconFolderOpen, IconMovie, IconPhoto, IconPlayerPlayFilled, type Icon
} from '@tabler/icons-react'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, type ApiError, at } from '../../api'
import { useHands } from '../../claude'
import { heardIn, laidOut, undrawn } from '../creative/laid'
import { doubts, toPaste, unknown } from './finished'
import { busy, coming, failure, left, STEPS, useJobsNow, where } from '../../jobs'
import { useReel } from '../../reel'
import { follow, stagePath } from '../../route'
import { editList, load, type Film } from '../scenes/edit'
import type { CoverState, Creative, Exports } from '../../types'
import { Copy, Write } from '../../components/Claude'
import { Fold } from '../../components/Fold'
import { useKeys } from '../../components/keys'
import { Viewer, type Handle } from '../../components/Viewer'
import { HowFar, Opening, Wizard, wrongIn } from '../../components/Wizard'

// only a Mac has a Finder; an iPad calls itself one, and has fingers
const MAC = navigator.platform.startsWith('Mac') && !navigator.maxTouchPoints

/** Step 4: the video in 4K, and its cover. */
export const Export = () => {
  const { slug, detail } = useReel()
  const { jobs, running, refresh } = useJobsNow()
  const viewer = useRef<Handle>(null)
  const tried = useRef(false)
  const [film, setFilm] = useState<Film | null>(null)
  const [c, setC] = useState<Creative | null>(null)
  const [error, setError] = useState<string | null>(null)

  const read = useCallback(() => {
    load(slug).then(setFilm, e => setError(e.message))
    api.creative(slug).then(setC, e => setError(e.message))
  }, [slug])

  const drawing = running?.kind === 'check' && running.project === slug

  useEffect(() => { // and again when a job has ended: the ideas are drawn then, or the scenes are others
    if (running && !drawing) tried.current = false // the check made room for that one, or was refused for it
    if (!film || !running) read()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `film` is what it reads, and would start it again
  }, [read, running?.kind])

  useEffect(() => { // a scene was changed, and nobody looked at Creative since: then the ideas are drawn from here
    if (!film || !c || !(c.overlays.length + c.effects.length) || !undrawn(c) || running || tried.current) return
    tried.current = true // one that fails is not tried for ever
    api.start(slug, 'check').then(refresh, refresh)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [!film, c]) // only with a new reading: just after a check, `c` is still the old one, and it would be made twice

  const list = useMemo(() => (film ? editList(film.S, film.edit) : []), [film])
  const laid = useMemo(() => (c ? laidOut(slug, c.overlays, c.check) : []), [slug, c])
  const heard = useMemo(() => (c ? heardIn(slug, c.effects, c.check) : []), [slug, c])
  useKeys({ ' ': () => viewer.current?.toggle() })
  const back = (
    <Button component="a" variant="default" href={stagePath(slug, 'creative')} onClick={follow} leftSection={<IconArrowLeft size={18} />}>
      Creative
    </Button>
  )

  const again = () => {
    setError(null)
    read()
  }

  if (!film || !jobs) return <Opening stage="export" detail={detail} back={back} error={error} onAgain={again} />
  return (
    <Wizard
      stage="export"
      detail={detail}
      notice={wrongIn(detail, error, () => setError(null))}
      title="Your finished video"
      about="Watch it once more. Then make the finished video in 4K, and a cover that makes people stop."
      back={back}
      status={drawing && 'Updating the preview…'}
      preview={(
        <Viewer
          ref={viewer}
          S={film.S}
          list={list}
          color={film.edit.color}
          sound={film.edit.sound}
          laid={laid}
          heard={heard}
          onFail={setError}
        />
      )}
    >
      <Finished onFail={setError} onPlay={t => viewer.current?.play(Math.max(0, t - 0.7), t + 2)} />
      <Cover onFail={setError} />
    </Wizard>
  )
}

/** One of the two things to make here. */
const Make = ({ sign: Sign, title, children }: { sign: Icon, title: string, children: ReactNode }) => (
  <Card component="section">
    <Group wrap="nowrap" align="start">
      <ThemeIcon variant="light" size={40} radius="xl"><Sign size={20} /></ThemeIcon>
      <Stack gap="sm" flex={1} miw={0} align="start">
        <Title order={2} mt={8}>{title}</Title>
        {children}
      </Stack>
    </Group>
  </Card>
)

const Finished = ({ onFail, onPlay }: { onFail: (text: string | null) => void, onPlay: (at: number) => void }) => {
  const { slug } = useReel()
  const { jobs, running, refresh } = useJobsNow()
  const job = jobs!.export
  const on = job.state === 'running'
  const [data, setData] = useState<Exports | null>(null)
  const [watching, setWatching] = useState(false)
  const [asked, setAsked] = useState<string | boolean>(false)
  const starting = coming(asked, job)

  const read = useCallback(() => {
    api.exports(slug).then(setData, e => onFail(e.message))
  }, [slug, onFail])

  useEffect(read, [read, job.state, job.started, jobs!.check.ended]) // what was made, and what the check found

  const act = async (what: () => Promise<unknown>) => {
    onFail(null)
    try {
      await what()
    }
    catch (e) {
      onFail((e as ApiError).message)
      setAsked(false)
    }
  }

  const start = () => {
    setAsked(true)
    act(async () => {
      setAsked((await api.start(slug, 'export', { size: '4k' })).started!)
      refresh()
    })
  }

  const made = data?.exports.find(e => e.size === '4k') ?? null
  const fresh = made && !made.stale
  const waits = busy(running, slug)
  const odd = fresh ? doubts(made.to_check) : []
  const wrong = !on && ['failed', 'interrupted'].includes(job.state) && !(made && Date.parse(made.made_at) > Date.parse(job.ended!))
    ? failure(job)
    : null
  const { step, share } = where(job)
  const stops = data?.refused ?? 0
  const lost = data?.left_out ?? 0
  const paste = toPaste(data?.credits ?? [])
  const whose = unknown(data?.credits ?? [])
  const look = <Anchor href={stagePath(slug, 'creative')} onClick={follow}>{stops + lost === 1 ? 'Look at it' : 'Look at them'}</Anchor>
  const file = made && at(slug, `exports/${encodeURIComponent(made.file)}`, made.made_at)
  const title = fresh ? 'Your video is ready' : 'The video'
  const offer = made
    ? 'You changed something since the last one. Export it again to have it in the video.'
    : 'The finished video in 4K, ready to post.'
  const again = made ? 'Export again' : 'Export video'
  return (
    <Make sign={fresh && !on ? IconCheck : IconMovie} title={on ? 'Making your video' : title}>
      {on
        ? (
            <>
              <HowFar share={share} label="Making your video" />
              <Text c="dimmed">{`${STEPS.export![step].text}, ${left(job.started!, share) ?? 'this takes some minutes'}`}</Text>
              <Button
                variant="light"
                color="gray"
                size="xs"
                onClick={() => act(async () => {
                  await api.stop(slug, 'export')
                  refresh()
                })}
              >
                Stop
              </Button>
            </>
          )
        : (
            <>
              <Text c="dimmed">{fresh ? 'In 4K, ready to post.' : offer}</Text>
              {wrong && <Text c="red.9" role="alert">{wrong}</Text>}
              {stops > 0 && (
                <Text c="red.9">
                  {stops === 1
                    ? 'One idea does not work any more. The export stops on it, so remove it first.'
                    : `${stops} ideas do not work any more. The export stops on them, so remove them first.`}
                  {' '}
                  {look}
                </Text>
              )}
              {lost > 0 && (
                <Text c="dimmed">
                  {lost === 1
                    ? 'One idea has lost its place in the video, so it is left out.'
                    : `${lost} ideas have lost their place in the video, so they are left out.`}
                  {' '}
                  {look}
                </Text>
              )}
              {fresh
                ? (
                    <Group gap="xs">
                      <Keep href={file!} name={made.file} what="video" onReveal={() => act(() => api.reveal(slug, made.file))} />
                      <Button variant="light" onClick={() => setWatching(true)} leftSection={<IconPlayerPlayFilled size={16} />}>
                        Watch it
                      </Button>
                    </Group>
                  )
                : (
                    <Button size="md" disabled={!data || !!waits || starting} onClick={start}>
                      {starting ? 'Starting…' : again}
                    </Button>
                  )}
              {waits && !fresh && <Text c="dimmed">{waits}</Text>}
            </>
          )}
      {fresh && !on && (
        <>
          {odd.length > 0 && (
            <Fold title={`${odd.length === 1 ? 'One word' : `${odd.length} words`} in the captions to check`}>
              <Stack gap="xs" align="start">
                {odd.map((o, i) => (
                  <Group key={i} gap="xs">
                    <Button variant="light" size="xs" onClick={() => onPlay(o.at)} leftSection={<IconPlayerPlayFilled size={12} />}>
                      {`“${o.written}”`}
                    </Button>
                    <Text size="sm" c="dimmed">{`sounds like “${o.heard}”`}</Text>
                  </Group>
                ))}
                <Anchor href={stagePath(slug, 'analysis')} onClick={follow}>Correct a word</Anchor>
              </Stack>
            </Fold>
          )}
          {paste && (
            <div>
              <Text c="dimmed" mb="xs">
                A sound asks for a credit. Put this under your post: “
                <span className="say">{paste}</span>
                ”
              </Text>
              <Copy />
            </div>
          )}
          {whose && <Text c="dimmed">{`Make sure you may use these sounds: ${whose}`}</Text>}
        </>
      )}
      <Modal title="Your video" size="auto" opened={watching && !!made} onClose={() => setWatching(false)}>
        <video className="watch" src={file ?? undefined} controls autoPlay playsInline />
      </Modal>
    </Make>
  )
}

/** What is made is shown in the Finder; where there is none, it is saved. */
const Keep = ({ href, name, what, onReveal }: { href: string, name: string, what: 'video' | 'picture', onReveal: () => void }) => (MAC
  ? <Button onClick={onReveal} leftSection={<IconFolderOpen size={18} />}>Show in Finder</Button>
  : <Button component="a" href={href} download={name} leftSection={<IconDownload size={18} />}>{`Save the ${what}`}</Button>)

const Cover = ({ onFail }: { onFail: (text: string | null) => void }) => {
  const { slug } = useReel()
  const { heard } = useJobsNow()
  const [c, setC] = useState<CoverState & { plain?: boolean } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [typed, setTyped] = useState<string | null>(null) // typed: words that are not on it yet
  const read = useCallback(() => api.cover(slug).then(setC, e => onFail(e.message)), [slug, onFail])
  const text = typed ?? c?.cover.headline ?? ''

  useEffect(() => {
    read()
  }, [read])

  useHands({ stage: 'export', reload: read }) // one that they asked Claude for in the chat

  const act = async (says: string, what: () => Promise<CoverState>) => {
    onFail(null)
    setBusy(says)
    try {
      setC(await what())
      setTyped(null)
    }
    catch (e) {
      onFail((e as ApiError).message)
    }
    setBusy(null)
  }

  const made = c?.made_at ?? null
  const auto = () => act(heard ? 'Claude is on it…' : 'Making it…', () => api.autoCover(slug))
  const cover = made && at(slug, 'cover/cover.jpg', made)

  /** What there is to do with it. */
  const main = () => {
    if (busy) return <Button disabled leftSection={<Loader size="xs" color="gray.6" />}>{busy}</Button>
    if (!made) return <Button size="md" disabled={!c} onClick={auto}>Generate cover</Button>
    if (text !== c!.cover.headline) return (
      <Button onClick={() => act('Drawing it…', () => api.saveCover(slug, { ...c!.cover, headline: text }))}>Change the words</Button>
    )
    return (
      <Keep
        href={cover!}
        name="cover.jpg"
        what="picture"
        onReveal={() => {
          onFail(null)
          api.revealCover(slug).catch(e => onFail(e.message))
        }}
      />
    )
  }

  return (
    <Make sign={made ? IconCheck : IconPhoto} title={made ? 'Your cover' : 'The cover'}>
      {cover
        ? <img className={busy ? 'cover busy' : 'cover'} src={cover} alt="The cover" />
        : <Text c="dimmed">A picture that makes people stop: your best face, big words, a sticker or two.</Text>}
      {made && (
        <Textarea
          w="100%"
          label="Words on it"
          rows={2}
          maxLength={80}
          value={text}
          disabled={!!busy}
          onChange={e => setTyped(e.target.value)}
        />
      )}
      <Group gap="xs">
        {main()}
        {made && !busy && <Button variant="light" onClick={auto}>Try another</Button>}
      </Group>
      {c?.plain && !busy && <Write why="This is a plain one, and Claude makes better ones." say="Make a cover for my video" />}
    </Make>
  )
}
