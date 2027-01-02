import { Badge, Button, Card, Group, Modal, Stack, Text, Title, UnstyledButton } from '@mantine/core'
import { IconArrowBackUp, IconArrowLeft, IconArrowRight, IconBulb, IconCheck, IconMusic, IconPlus } from '@tabler/icons-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type ApiError, at } from '../../api'
import wand8bit from '../../art/wand-8-bit.png'
import wand from '../../art/wand.svg'
import { useHands } from '../../claude'
import { Asks, useAsks } from './Asks'
import {
  body, cards, inEdit, keep, kindOf, made, open, putBack, refusal, rekeyed, remove, same, say, takeBack, title, undone,
  type Card as Idea, type Doc
} from './doc'
import { heardIn, laidOut, undrawn } from './laid'
import { News, useNews } from './News'
import { busy, coming, failure, useJobsNow } from '../../jobs'
import { isArticle } from '../../preview/overlays'
import { useReel } from '../../reel'
import { follow, go, setGuard, stagePath } from '../../route'
import { statusOf, useEdits } from '../../saving'
import { editList, load, type Film } from '../scenes/edit'
import type { Creative as Answer, CreativeChange, IconStyle, Job } from '../../types'
import { Hint, Write } from '../../components/Claude'
import { Fold } from '../../components/Fold'
import { minutes } from '../../components/format'
import { noFrame, Thumb } from '../../components/Frame'
import { useKeys } from '../../components/keys'
import { OneOf } from '../../components/OneOf'
import { Viewer, type Handle } from '../../components/Viewer'
import { Notice, Opening, Wizard, wrongIn } from '../../components/Wizard'
import { Working } from '../../components/Working'

/** The styles that icons can have: what each is called, and this step's wand drawn in it. */
const STYLES: Record<IconStyle, [name: string, art: string]> = { 'hand': ['Hand-drawn', wand], '8-bit': ['8-bit', wand8bit] }

const Style = ({ value, onChange }: { value: IconStyle, onChange: (style: IconStyle) => void }) => (
  <OneOf
    label="Icon style"
    cols={2}
    value={value}
    onChange={onChange}
    of={(Object.keys(STYLES) as IconStyle[]).map(id => ({
      id,
      name: STYLES[id][0],
      picture: <img src={STYLES[id][1]} alt="" />
    }))}
  />
)

/** What Claude is at while it makes the ideas, as its requests say it. Until it has begun: how the user calls it, when nobody hears the page. */
const At = ({ job, heard }: { job: Job, heard: boolean }) => {
  const now = job.detail
  if (now === 'waiting for Claude' && !heard) return <Write why="Claude is not at work on this yet." say="Make the ideas for my video" />
  if (now === 'quiet') {
    return <Write why="Claude has been quiet for a while. It may still be thinking." say="How far are the ideas for my video?" />
  }
  if (!now) return null
  const does = /^Claude/.test(now) ? now : `Claude is ${now}`
  return <Text c="dimmed" aria-live="polite">{now === 'waiting for Claude' ? 'Asking Claude in the chat…' : does}</Text>
}

/** Step 3: what goes on top. Claude proposes it, the user looks through it and says what to change. */
export const Creative = () => {
  const { slug, detail } = useReel()
  const { jobs, running, heard, refresh } = useJobsNow()
  const [opened, setOpened] = useState(false)
  const [data, setData] = useState<{ film: Film, c: Answer, n: number, why?: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [asked, setAsked] = useState<string | boolean>(false)
  const job = jobs?.creative
  const on = job?.state === 'running'
  const n = useRef(0)
  const [picked, setPicked] = useState<IconStyle | null>(null)
  const style = [picked, job?.options.icons, data?.c.report?.icons].find((s): s is IconStyle => !!s && s in STYLES) ?? 'hand'
  const news = useNews(slug)

  const read = useCallback(async (why?: string) => { // why: what the new review says first
    try {
      const [film, c] = await Promise.all([load(slug), api.creative(slug)])
      setData({ film, c, n: ++n.current, why })
    }
    catch (e) {
      setError((e as ApiError).message)
    }
  }, [slug])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- else the old ideas would show again until the new ones are read
    if (on) setData(null)
    else {
      read()
      news.read()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `news` is a new object each time
  }, [on, read]) // what a run brought is another review

  const anew = !!data && detail.summary!.analysed_at > data.film.S.generated_at

  useEffect(() => { // other scenes, by another window or since "Put it back": they play, and the ideas stay as they are
    if (anew) load(slug).then(film => setData(d => d && { ...d, film }), () => {}) // if not now, with the next save
  }, [anew, detail, slug])

  const start = async (): Promise<string | null> => { // why it was refused, for the screen that asked
    setError(null)
    try {
      setAsked((await api.start(slug, 'creative', { icons: style })).started!)
      refresh()
      return null
    }
    catch (e) {
      return (e as ApiError).message
    }
  }

  const stop = async () => {
    try {
      await api.stop(slug, 'creative')
    }
    catch (e) {
      setError((e as ApiError).message)
    }
    refresh()
  }

  const notice = error && <Notice text={error} onClose={() => setError(null)} />
  const back = (
    <Button component="a" variant="default" href={stagePath(slug, 'scenes')} onClick={follow} leftSection={<IconArrowLeft size={18} />}>
      Scenes
    </Button>
  )

  if (on || coming(asked, job)) return (
    <Wizard
      stage="creative"
      detail={detail}
      notice={notice}
      back={back}
      title="Coming up with the fun part"
      preview={<Thumb slug={slug} />}
      about={'Claude works on it beside your chat. You can do something else meanwhile: it goes on by itself, '
        + 'and then you look through the ideas.'}
    >
      <Working
        kind="creative"
        job={on ? job : null}
        label="Coming up with the fun part"
        usually="Usually 10 to 15 minutes"
        now={on && <At job={job} heard={heard} />}
        onStop={stop}
      />
    </Wizard>
  )
  if (!data || !job) return (
    <Opening
      stage="creative"
      detail={detail}
      back={back}
      error={error}
      onAgain={() => {
        setError(null)
        read()
      }}
    />
  )
  const { film, c } = data
  const waits = busy(running, slug)
  // "Claude stopped": of a version that started a Claude of its own, on an account that need not be the user's
  const wrong = ['failed', 'interrupted'].includes(job.state) && !job.error?.startsWith('Claude stopped:') ? failure(job) : null
  if (!opened && !c.report && !c.overlays.length && !c.effects.length) return (
    <Wizard
      stage="creative"
      detail={detail}
      notice={notice || (wrong && <Notice text={wrong} />)}
      back={back}
      title="Now comes the fun part"
      preview={<Plain film={film} onFail={setError} />}
      about={'Claude watches your video and finds the moments for memes, emojis, icons, animations and sounds. '
        + 'You see every idea before it goes in.'}
      next={(
        <Group gap="xs" justify="flex-end">
          <Button component="a" variant="default" href={stagePath(slug, 'export')} onClick={follow}>Skip this step</Button>
          <Button size="md" disabled={!!waits} onClick={async () => setError(await start())}>Analyze</Button>
        </Group>
      )}
    >
      <Lend open={() => setOpened(true)} reload={news.read} />
      <Card><Style value={style} onChange={setPicked} /></Card>
      <Card>
        <Title order={2}>
          {'Do you talk about the news? '}
          <small>optional</small>
        </Title>
        <Text c="dimmed" mb="sm">
          Paste the links to the articles. Each one shows on a split screen while you speak about it, with the words that matter marked.
        </Text>
        <News news={news} heard={heard} />
      </Card>
      <Text c="dimmed">
        {waits ?? 'It takes 10 to 15 minutes. Claude works on it beside your chat, and you can do something else meanwhile.'}
      </Text>
    </Wizard>
  )
  return (
    <Review
      key={data.n}
      film={film}
      first={c}
      waits={waits}
      wrong={data.why ?? wrong ?? error}
      style={style}
      news={news}
      onStyle={setPicked}
      onAgain={start}
      onReload={read}
    />
  )
}

/** Before there are any ideas, Claude can add the first ones all the same: that opens the list. */
const Lend = ({ open, reload }: { open: () => void, reload: () => unknown }) => {
  useHands({ stage: 'creative', open, reload })
  return null
}

/** The video as it is before any idea is in it. */
const Plain = ({ film: { S, edit }, onFail }: { film: Film, onFail: (text: string) => void }) => {
  const viewer = useRef<Handle>(null)
  const list = useMemo(() => editList(S, edit), [S, edit])
  useKeys({ ' ': () => viewer.current?.toggle() })
  return <Viewer ref={viewer} S={S} list={list} color={edit.color} sound={edit.sound} onFail={onFail} />
}

const Review = ({ film: { S, edit }, first, waits, wrong, style, news, onStyle, onAgain, onReload }: {
  film: Film
  first: Answer
  waits: string | null
  wrong: string | null
  style: IconStyle
  news: ReturnType<typeof useNews>
  onStyle: (style: IconStyle) => void
  onAgain: () => Promise<string | null>
  onReload: (why: string) => void
}) => {
  const { slug, detail, reload } = useReel()
  const { jobs, running, heard: hears, refresh } = useJobsNow()
  const [saved, setSaved] = useState(() => ({ c: first, doc: open(first) }))
  const asSaved = useRef(saved) // for what runs later than it was drawn
  const [current, setCurrent] = useState<number | null>(null)
  const [again, setAgain] = useState(false)
  const viewer = useRef<Handle>(null!)
  const { c } = saved
  const { check, report } = c
  const asks = useAsks(slug, report?.asks)

  // ---------- changing, and saving by itself ----------

  const accept = (c: Answer, doc: Doc) => setSaved(asSaved.current = { c, doc })

  /** The server refused some of it: that goes back to what it was, and the rest is saved without it. */
  const refuse = (sent: Doc, e: ApiError) => {
    const was = asSaved.current.doc
    const { doc, which, why } = refusal(edits.now, sent, was, e.entries ?? [], e.message)
    edits.refuse(why)
    edits.restart(doc, edits.before.map(h => takeBack(h, was, which)))
  }

  const save = async (): Promise<void> => {
    const sent = edits.now
    const { c, doc: was } = asSaved.current
    if (same(sent, was)) return
    try {
      const answer = await api.saveCreative(slug, body(sent, c.rev))
      const is = open(answer, sent)
      accept(answer, is)
      edits.show({ now: rekeyed(edits.now, sent, is) })
      reload()
    }
    catch (e) {
      const { code, message } = e as ApiError
      if (code === 'refused') {
        refuse(sent, e as ApiError)
        return save()
      }
      if (code === 'changed_elsewhere') {
        edits.show({ now: was })
        onReload(message)
      }
      throw e
    }
  }

  const [look, edits] = useEdits(saved.doc, save, 400, wrong)
  const { now: doc, steps, saving, error } = look
  const setError = (error: string | null) => edits.show({ error })
  const undo = () => edits.undo(undone)

  const decide = (next: Doc) => {
    if (!same(next, edits.now)) edits.change(next)
  }

  const due = useRef<number | null>(null) // what Claude changed: it is played once it is drawn

  const make = (changes: CreativeChange[]): Promise<string | null> => edits.told(() => {
    const was = inEdit(edits.now)
    asks.add(changes.filter(c => c.do === 'picture'))
    if (changes.some(c => c.do === 'undo')) undo()
    decide(made(edits.now, asSaved.current.c.check, changes.filter(c => c.do !== 'undo' && c.do !== 'picture')))
    const shows = changes.some(c => ['change', 'add', 'back'].includes(c.do))
    due.current = shows ? inEdit(edits.now).find(x => !was.includes(x))?.id ?? null : null
  })

  // ---------- the check draws what changed, and all of it when the scenes did ----------

  const need = inEdit(doc).length > 0 && undrawn(c)
  const drawing = running?.kind === 'check' && running.project === slug
  const ended = `${jobs!.check.ended} ${S.generated_at}`
  const rev = `${c.rev} ${S.generated_at}`
  const looked = useRef(ended)
  const checked = useRef<string | null>(null)

  const watch = (x: Idea) => {
    due.current = null
    setCurrent(x.id)
    if (x.start !== null) viewer.current.play(Math.max(0, x.start - 0.8), x.end! + 0.6)
  }

  useEffect(() => { // it has ended, or the scenes are others: how it stands now
    if (ended === looked.current) return
    looked.current = ended
    edits.queue.idle().then(() => api.creative(slug)).then((now) => {
      if (now.rev !== asSaved.current.c.rev) return
      accept(now, asSaved.current.doc)
      const x = cards(edits.now, now.check).find(k => k.id === due.current || k.sounds.some(s => s.id === due.current))
      if (x && x.state !== 'removed') watch(x)
    }).catch((e: ApiError) => edits.show({ error: e.message }))
  }, [ended, slug, edits])

  useEffect(() => { // once for each edit of these scenes: one that failed is not tried for ever
    if (running && !drawing) checked.current = null // the check made room for that one, and comes after it
    if (!need || running || saving || checked.current === rev || ended !== looked.current) return
    checked.current = rev
    api.start(slug, 'check').then(refresh, (e: ApiError) => {
      if (e.code === 'busy') checked.current = null
      else edits.show({ error: e.message })
    })
  }, [need, running, drawing, saving, rev, ended, slug, refresh, edits])

  // ---------- the page ----------

  const list = useMemo(() => editList(S, edit), [S, edit])
  const pictures = useRef(new Map<number, string>())
  const frames = useRef(new Map<number, string>())
  // eslint-disable-next-line react-hooks/refs -- filled only from here: an idea keeps the picture that it had until there is a new one
  const laid = useMemo(() => laidOut(slug, doc.overlays, check, pictures.current), [slug, doc, check])
  const heard = useMemo(() => heardIn(slug, doc.effects, check), [slug, doc, check])
  const deck = useMemo(() => cards(doc, check), [doc, check])
  const here = deck.filter(x => x.state !== 'removed')
  const gone = deck.filter(x => x.state === 'removed')
  const todo = here.filter(x => x.state === 'todo')
  const drawn = useMemo(() => new Set((report?.added ?? []).filter(a => a.made_by).map(a => a.name)), [report])
  const card = here.find(x => x.id === current) ?? null

  const frame = (x: Idea): string | null => {
    const key = x.overlay?.key
    const shown = check?.overlays.find(o => o.key === key)
    const f = x.overlay && isArticle(x.overlay.entry) ? shown?.frame_end ?? shown?.frame : shown?.frame // once it is marked
    if (f) frames.current.set(x.id, at(slug, `media/${f}`, check!.made_at))
    else if (key && x.state === 'removed' && !frames.current.has(x.id)) frames.current.set(x.id, at(slug, `media/check/${key}.jpg`))
    return frames.current.get(x.id) ?? null
  }

  const drop = (x: Idea) => {
    if (x.id === current) setCurrent(null)
    decide(remove(edits.now, x))
  }

  const keepAll = () => decide(todo.reduce((d, x) => keep(d, x), edits.now))

  const next = async () => {
    if (todo.length) keepAll()
    if (!await edits.queue.flush()) return
    setGuard(null)
    go(stagePath(slug, 'export'))
  }

  const more = async () => {
    setAgain(false)
    if (await edits.queue.flush()) setError(await onAgain())
  }

  useHands({
    stage: 'creative',
    ready: () => edits.queue.flush(),
    make: c => make(c as CreativeChange[]),
    reload: news.read,
    about: () => {
      const w = viewer.current.now()
      return { ...(w && { at: w.source }), ...(card && { key: (card.overlay ?? card.sounds[0]).key }) }
    }
  })

  const shows = (url: string) => here.find(x => x.overlay?.entry.note.includes(url))
  useKeys({ ' ': () => viewer.current.toggle(), 'mod+z': undo })

  useEffect(() => {
    document.getElementById(`idea-${current}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [current])

  return (
    <Wizard
      stage="creative"
      detail={detail}
      notice={wrongIn(detail, error, () => setError(null))}
      title={counted(here.length)}
      about={here.length
        ? 'Tap an idea to see its moment in the video. Keep what you like, and remove the rest.'
        : 'Have Claude look for some, or say in the chat what you want to see.'}
      status={drawing ? 'Updating the preview…' : statusOf(look)}
      back={<Button variant="default" disabled={!steps} onClick={undo} leftSection={<IconArrowBackUp size={18} />}>Undo</Button>}
      next={<Button size="md" onClick={next} rightSection={<IconArrowRight size={18} />}>Next: export</Button>}
      preview={(
        <Viewer
          ref={viewer}
          S={S}
          list={list}
          color={edit.color}
          sound={edit.sound}
          laid={laid}
          heard={heard}
          onFail={setError}
        />
      )}
    >
      <Group gap="xs">
        {todo.length > 0 && <Button variant="light" onClick={keepAll} leftSection={<IconCheck size={18} />}>Keep all</Button>}
        <Button
          variant="light"
          disabled={!!waits}
          title={waits ?? undefined}
          onClick={() => setAgain(true)}
          leftSection={<IconPlus size={18} />}
        >
          More ideas
        </Button>
      </Group>
      <Hint like={card ? ['make it bigger', 'add a subtle sound to it'] : ['add a funny emoji here', 'fewer pictures, please']} />
      <Asks asks={asks} ideas={() => edits.now} make={make} onSay={setError} />
      <Fold title="News articles" note="Paste a link, and it shows on a split screen while you speak about it" open={news.links.length > 0}>
        <News news={news} heard={hears} find={shows} onWatch={watch} />
      </Fold>
      <ul className="ideas">
        {/* eslint-disable-next-line react-hooks/refs -- `frame` keeps pictures as `laid` does */}
        {here.map(x => (
          <Moment
            key={x.id}
            x={x}
            kind={kindOf((x.overlay ?? x.sounds[0]).entry, drawn)}
            src={frame(x)}
            open={x.id === current}
            onOpen={() => watch(x)}
            onKeep={() => decide(keep(edits.now, x))}
            onRemove={() => drop(x)}
          />
        ))}
      </ul>
      {gone.length > 0 && (
        <Fold title={`Removed (${gone.length})`}>
          <ul className="ideas">
            {/* eslint-disable-next-line react-hooks/refs -- `frame` keeps pictures as `laid` does */}
            {gone.map(x => (
              <Moment
                key={x.id}
                x={x}
                kind={kindOf((x.overlay ?? x.sounds[0]).entry, drawn)}
                src={frame(x)}
                open={false}
                onBack={() => decide(putBack(edits.now, x, deck))}
              />
            ))}
          </ul>
        </Fold>
      )}
      <Modal title="More ideas?" opened={again} onClose={() => setAgain(false)}>
        <Stack>
          <Text>
            What you kept stays. The ideas you did not decide on make room for new ones.
            It takes 10 to 15 minutes, and Claude works on it beside your chat.
          </Text>
          <Style value={style} onChange={onStyle} />
          <Group justify="space-between">
            <Button variant="default" data-autofocus onClick={() => setAgain(false)}>Not now</Button>
            <Button onClick={more}>Analyze again</Button>
          </Group>
        </Stack>
      </Modal>
    </Wizard>
  )
}

/** The title over the ideas. */
const counted = (n: number) => {
  if (!n) return 'No ideas yet'
  return n === 1 ? 'One idea' : `${n} ideas`
}

const Moment = ({ x, kind, src, open, onOpen, onKeep, onRemove, onBack }: {
  x: Idea
  kind: string
  src: string | null
  open: boolean
  onOpen?: () => void
  onKeep?: () => void
  onRemove?: () => void
  onBack?: () => void
}) => {
  const e = (x.overlay ?? x.sounds[0]).entry
  const name = title(e)
  const wrong = x.refused ?? x.leftOut
  const icon = x.overlay ? <IconBulb size={28} /> : <IconMusic size={28} />
  return (
    <Card component="li" id={`idea-${x.id}`} className={`idea${open ? ' open' : ''}${onBack ? ' out' : ''}`} padding="xs">
      <span className="shot">
        {src ? <img src={src} alt="" loading="lazy" onError={noFrame} /> : icon}
        <Badge variant="white" c="dimmed" fz={12} fw={600} tt="none">{kind}</Badge>
      </span>
      <UnstyledButton className="name" disabled={!onOpen} aria-pressed={open} onClick={onOpen}>{name}</UnstyledButton>
      <Text size="sm" c="dimmed">
        {[x.start !== null && minutes(x.start), x.overlay && x.sounds.length > 0 && 'with sound'].filter(Boolean).join(' · ')}
      </Text>
      {wrong && (
        <Text size="sm" c="red.9">
          {x.refused ? 'This one does not work any more.' : 'Its moment is not in the video any more.'}
        </Text>
      )}
      {open && say(x.note) && <Text size="sm">{say(x.note)}</Text>}
      <Group gap={6} grow className="does">
        {onBack
          ? <Button variant="light" size="xs" onClick={onBack}>Put back</Button>
          : (
              <>
                {x.state === 'kept'
                  ? (
                      <span className="good">
                        <IconCheck size={16} />
                        Kept
                      </span>
                    )
                  : <Button variant="light" size="xs" aria-label={`Keep ${name}`} onClick={onKeep}>Keep</Button>}
                <Button variant="light" color="gray" size="xs" aria-label={`Remove ${name}`} onClick={onRemove}>Remove</Button>
              </>
            )}
      </Group>
    </Card>
  )
}
