import { Accordion, Button, Group, Stack, Text, Title, UnstyledButton } from '@mantine/core'
import { IconArrowBackUp, IconArrowRight, IconCheck, IconPalette, IconPlayerPlayFilled, IconWaveSine } from '@tabler/icons-react'
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { api, type ApiError, at } from '../../api'
import { useHands } from '../../claude'
import { statusOf, useEdits } from '../../saving'
import { said } from '../creative/doc'
import { length, reelAt } from '../../preview/player'
import { busy, useJobsNow, where } from '../../jobs'
import { useReel } from '../../reel'
import { go, setGuard, stagePath } from '../../route'
import { ColorDialog, SmoothDialog } from './Dialogs'
import {
  apply, chosen, clipsOf, cutBody, editList, leave, load, nudge, saveChanged, snapshot, soundBody, speedOf, stillShown,
  takesOf, unheard, type Edit, type Film, type Part
} from './edit'
import { remake } from './remake'
import { plain, putBack, remarksIn, respelled, type Remark } from '../upload/start'
import type { Scene, SceneChange, Scenes as Takes, SceneTake } from '../../types'
import { Hint } from '../../components/Claude'
import { Fold } from '../../components/Fold'
import { minutes } from '../../components/format'
import { noFrame } from '../../components/Frame'
import { useKeys } from '../../components/keys'
import { Slider } from '../../components/Slider'
import { Viewer, type Handle, type Now } from '../../components/Viewer'
import { Opening, Wizard, wrongIn } from '../../components/Wizard'

/** The film, and the script that its scenes are made by. */
const filmOf = (slug: string): Promise<[Film, string]> =>
  Promise.all([load(slug), api.script(slug).then(plain)])

/** Step 2: which take of each scene plays, where it is cut, how fast it is, the colour and the smoothness. */
export const Scenes = () => {
  const { slug, detail } = useReel()
  const [film, setFilm] = useState<[Film, string] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const open = useCallback(async () => {
    setError(null)
    try {
      // left while they were worked out again, and opened before that is done: the first step says how far it is, and
      // leads back here
      const { jobs } = await api.jobs(slug)
      if (jobs.analyze.state === 'running') return go(stagePath(slug, 'analysis'), { replace: true })
      setFilm(await filmOf(slug))
    }
    catch (e) {
      setError((e as ApiError).message)
    }
  }, [slug])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- there is no error yet to take away, and the rest waits for the server
    open()
  }, [open])

  if (film) return <Editor first={film[0]} written={film[1]} />
  return <Opening stage="scenes" detail={detail} error={error} onAgain={open}>Opening your scenes…</Opening>
}

/** When each scene plays, in seconds of the video. */
const spans = (S: Takes, e: Edit): { scene: Scene, from: number, to: number }[] => {
  let t = 0
  return S.scenes.map(scene => ({ scene, from: t, to: (t += length(clipsOf(S, scene, e))) }))
}

const Editor = ({ first, written }: { first: Film, written: string }) => {
  const { slug, detail, reload } = useReel()
  const { refresh, job, running } = useJobsNow()
  const [script, setScript] = useState(written) // the one that these scenes are made by
  const [again, setAgain] = useState<string | null>(null) // what is changed while they are worked out again
  const [S, setS] = useState(first.S)
  const [open, setOpen] = useState<string | null>(null)
  const [now, setNow] = useState<Now | null>(null)
  const [dialog, setDialog] = useState<'color' | 'smooth' | null>(null)
  const [graded, setGraded] = useState(true)
  const viewer = useRef<Handle>(null!)
  const latest = useRef({ S, saved: snapshot(first.edit) }) // for what runs later than it was drawn

  // ---------- changing, and saving by itself ----------

  /** Puts other scenes on the page. Nothing is taken back then: the takes may be numbered anew. */
  const show = (film: Film, text: string) => {
    latest.current = { S: film.S, saved: snapshot(film.edit) }
    flushSync(() => { // what plays next is of these
      setS(film.S)
      // eslint-disable-next-line react-hooks/immutability -- runs only later: `edits` needs `save`, and `save` needs this
      edits.restart(film.edit)
    })
    setScript(text)
  }

  /** The scenes as they are now: asked before a take is saved by its number. */
  const fresh = async (): Promise<Takes> => stillShown(latest.current.S, await api.scenes(slug), async () => {
    show(...await filmOf(slug))
    setOpen(null) // by its number it can be another scene now
    edits.queue.put() // finds nothing left to save: then nobody is asked before the page closes
  })

  const send: Record<Part, (e: Edit) => Promise<unknown>> = {
    shots: async (e) => {
      await api.saveShots(slug, e.shots)
      const S = latest.current.S = await fresh() // the server works out how the takes now play
      flushSync(() => setS(S))
    },
    cut: async (e) => {
      await fresh()
      await api.saveCut(slug, { ...cutBody(e), draft: true })
    },
    color: e => api.saveColor(slug, e.color),
    sound: e => api.saveSound(slug, soundBody(e, latest.current.S.sound))
  }

  const save = (): Promise<void> => saveChanged(edits.now, latest.current.saved, send, (why, shots) => {
    edits.refuse(why)
    edits.restart({ ...edits.now, shots }, edits.before.slice(0, -1)) // it cannot be done: as before
  })

  const [look, edits] = useEdits(first.edit, save, 200)
  const { now: edit, steps, error } = look
  const setError = (error: string | null) => edits.show({ error })

  const undo = () => {
    if (!again) edits.undo()
  }

  /** `step`: as in `Edits.change`. */
  const change = (list: SceneChange[], step?: string) => {
    let next = edits.now
    for (const c of list) {
      if (c.do === 'undo') return undo()
      next = apply(next, latest.current.S, c)
    }
    if (next !== edits.now) edits.change(next, step)
  }

  const make = async (list: SceneChange[]): Promise<string | null> => {
    if (again) return `${again} Ask again in a moment.`
    const wrong = await edits.told(() => change(list))
    // the script's: a caption of the user's own is saved with the shots
    const words = list.filter(c => c.do === 'word').filter(c => !c.own)
    if (wrong || !words.length) return wrong
    return rewrite('Correcting the captions…', text => words.reduce((t, w) => respelled(t, w.wrong, w.right), text))
  }

  /** Changes the script, and stays until the scenes are worked out again by it. `says`: what it is at. */
  const rewrite = async (says: string, change: (script: string) => string): Promise<string | null> => {
    setAgain(says)
    try {
      const unsaved = await edits.told(() => {})
      if (unsaved) return unsaved
      const is = await remake(slug, script, change, refresh)
      if (is) show(is.film, is.script)
      else go(stagePath(slug, 'analysis')) // a tool is missing: the first step fetches it, and comes back by itself
      return is?.wrong ?? null
    }
    catch (e) {
      return (e as Error).message
    }
    finally {
      setAgain(null)
    }
  }

  const next = async () => {
    if (!await edits.queue.flush()) return
    if (latest.current.S.generated_at !== S.generated_at) return // a save opened others: they are still to be seen
    try {
      await fresh()
      await api.saveCut(slug, cutBody(edits.now)) // the user's yes to the scenes
      await reload()
      setGuard(null)
      go(stagePath(slug, 'creative'))
    }
    catch (e) {
      setError((e as ApiError).message)
    }
  }

  // ---------- the page ----------

  const list = useMemo(() => editList(S, { picks: edit.picks, speeds: edit.speeds }), [S, edit.picks, edit.speeds])
  const all = spans(S, edit)
  // no viewer: the step was left meanwhile
  const watch = (from: number, to: number) => viewer.current?.play(Math.max(0, from), to)

  const hear = (id: string) => { // one scene, and not into the next
    const s = spans(latest.current.S, edits.now).find(x => x.scene.id === id)
    if (s) watch(s.from, s.to - 0.05)
  }

  /** Makes the changes, and plays the spot of the first as it is now. */
  const makeAndSee = async (list: SceneChange[]): Promise<string | null> => {
    const wrong = await make(list)
    const c = list.find(c => 'scene' in c || 'start' in c)
    if (wrong || !c) return wrong
    const { S } = latest.current
    const edit = edits.now
    if ('scene' in c) {
      const s = spans(S, edit).find(x => x.scene.id === c.scene)
      if (!s) return null
      if (c.do === 'speed') hear(c.scene)
      else if (c.do === 'trim' && c.end != null) watch(s.to - 2, s.to + 0.8)
      else watch(s.from - 0.8, s.from + 2)
    }
    else if ('start' in c) {
      const t = reelAt(editList(S, edit), c.start)
      watch(t - 1.5, t + 2.5)
    }
    return null
  }

  /** A sentence that was left out goes back into the script, and plays where it is now. */
  const restore = async (x: Remark) => {
    setError(null)
    const wrong = await rewrite('Putting it back…', text => putBack(text, x))
    if (wrong) return setError(wrong)
    const { S } = latest.current
    const edit = edits.now
    setOpen(null) // by its number it can be another scene now, and the list goes along with what plays
    const lines = spans(S, edit).filter(s => s.to > s.from).map(({ scene, from, to }) => ({
      scene: scene.id,
      start: from,
      end: to,
      text: chosen(scene, edit).words.map(w => w.text).join(' ')
    }))
    const [there] = said(lines, x.text)
    if (there) return watch(there.at - 1.5, lines[there.line].end - 0.05)
    setError(`I could not fit “${x.text}” into a scene. `
      + 'Tell Claude in the chat that you want it, and it makes the scene next to it longer.')
  }

  const step = (s: Scene, side: 'start' | 'end', by: number) => {
    const c = nudge(s, edits.now, side, by, S.source.duration_s)
    if (c) makeAndSee([c])
  }

  useEffect(() => { // the list goes along, but not away from a card that is being worked on
    if (now?.playing && !open) document.getElementById(now.scene)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [now?.scene, now?.playing, open])

  useEffect(() => {
    if (open) document.getElementById(open)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [open])

  useKeys({ ' ': () => viewer.current.toggle(), 'mod+z': undo })
  const still = at(slug, `frame?at=${(list[0]?.start ?? 1).toFixed(1)}`)
  const play = { playing: !!now?.playing, onPlay: () => viewer.current.toggle() }

  useHands({
    stage: 'scenes',
    ready: () => edits.queue.flush(),
    make: c => makeAndSee(c as SceneChange[]),
    about: () => {
      const w = viewer.current.now()
      return { ...(w && { at: w.source }), ...(open && { scene: open }) }
    }
  })

  const share = job?.kind === 'analyze' ? ` ${Math.round(100 * where(job).share)}%` : ''
  return (
    <Wizard
      stage="scenes"
      detail={detail}
      busy={!!again}
      title={(
        <>
          {'Your scenes '}
          <small>{minutes(length(list))}</small>
        </>
      )}
      about="Watch the video, and open a scene to use another take, to start or end it elsewhere, to change its speed, or to leave it out."
      status={again ? again + share : statusOf(look)}
      notice={wrongIn(detail, error, () => setError(null))}
      back={(
        <Button
          variant="default"
          disabled={!steps || !!again}
          onClick={undo}
          leftSection={<IconArrowBackUp size={18} />}
        >
          Undo
        </Button>
      )}
      next={(
        <Button size="md" disabled={!!again} onClick={next} rightSection={<IconArrowRight size={18} />}>
          Next: creative
        </Button>
      )}
      preview={(
        <Viewer ref={viewer} S={S} list={list} color={edit.color} sound={edit.sound} graded={graded} onNow={setNow} onFail={setError}>
          <Button variant="light" onClick={() => setDialog('color')} leftSection={<IconPalette size={18} />}>Color</Button>
          <Button variant="light" onClick={() => setDialog('smooth')} leftSection={<IconWaveSine size={18} />}>Smoothness</Button>
        </Viewer>
      )}
    >
      <Hint like={open ? ['this scene ends too early', 'zoom in a bit here'] : ['remove the long silences', 'this cut feels abrupt']} />
      <LeftOut all={unheard(remarksIn(script), S, edit)} waits={again ? null : busy(running, slug)} onBack={restore} />
      <Accordion
        className="scenes"
        value={open}
        onChange={(id) => {
          setOpen(id)
          const s = all.find(x => x.scene.id === id)
          if (s && s.to > s.from) viewer.current.show(s.from)
        }}
      >
        {all.map(({ scene, from, to }, i) => (
          <Fragment key={scene.id}>
            {from > 0 && to > from && (
              <Button
                className="cut"
                variant="subtle"
                color="gray"
                size="compact-sm"
                onClick={() => watch(from - 1.8, from + 1.8)}
                leftSection={<IconPlayerPlayFilled size={12} />}
              >
                Watch this cut
              </Button>
            )}
            <SceneCard
              slug={slug}
              n={i + 1}
              S={S}
              scene={scene}
              edit={edit}
              here={now?.scene === scene.id}
              seconds={to - from}
              onStep={(side, by) => step(scene, side, by)}
              onChange={c => makeAndSee([c])}
              onSpeed={speed => change([{ do: 'speed', scene: scene.id, speed }], `speed ${scene.id}`)}
              onHear={() => hear(scene.id)}
              onTake={t => viewer.current.take(clipsOf(S, scene, edit, t))}
            />
          </Fragment>
        ))}
      </Accordion>
      <ColorDialog
        opened={dialog === 'color'}
        {...play}
        value={edit.color}
        still={still}
        graded={graded}
        onGraded={setGraded}
        onChange={(values, step) => {
          setGraded(true)
          change([{ do: 'color', values: values as Record<string, number> }], step)
        }}
        onClose={() => {
          setDialog(null)
          setGraded(true)
        }}
      />
      <SmoothDialog
        opened={dialog === 'smooth'}
        {...play}
        value={edit.shots.smoothness}
        onChange={(values, step) => change([{ do: 'smoothness', values: values as Record<string, number> }], step)}
        onClose={() => setDialog(null)}
      />
    </Wizard>
  )
}

/** What the script leaves out, as it sounded like a remark or a repeat. `waits`: why none can be put back now. */
const LeftOut = ({ all, waits, onBack }: { all: Remark[], waits: string | null, onBack: (x: Remark) => void }) => {
  if (!all.length) return null
  const what = all.length === 1
    ? 'one sentence that sounded like a remark or a repeat'
    : `${all.length} sentences that sounded like remarks or repeats`
  return (
    <Fold title={`I left out ${what}`}>
      <Stack gap="sm">
        {all.map(x => (
          <Group key={x.note} justify="space-between" wrap="nowrap">
            <span>
              {`“${x.text}” `}
              <Text span size="sm" c="dimmed">{`at\u00a0${x.at}`}</Text>
            </span>
            <Button
              variant="light"
              size="xs"
              flex="none"
              disabled={!!waits}
              aria-label={`Put it back: ${x.text}`}
              onClick={() => onBack(x)}
            >
              Put it back
            </Button>
          </Group>
        ))}
        <Text size="sm" c="dimmed">{waits ?? 'The times are those of the video that you uploaded.'}</Text>
      </Stack>
    </Fold>
  )
}

const why = ({ reason }: SceneTake) => {
  if (!reason) return null
  return reason.startsWith('incomplete') ? 'Not complete' : reason[0].toUpperCase() + reason.slice(1)
}

const SceneCard = ({ slug, n, S, scene, edit, here, seconds, onStep, onChange, onSpeed, onHear, onTake }: {
  slug: string
  n: number
  S: Takes
  scene: Scene
  edit: Edit
  here: boolean
  seconds: number
  onStep: (side: 'start' | 'end', by: number) => void
  onChange: (c: SceneChange) => void
  onSpeed: (speed: number) => void
  onHear: () => void
  onTake: (t: SceneTake) => void
}) => {
  const t = chosen(scene, edit)
  const speed = speedOf(scene, edit)
  const out = !t.clips.length
  const takes = [...takesOf(scene)].sort((a, b) => a.start - b.start)
  const first = t.shots[0]?.start ?? t.start
  const last = t.shots.at(-1)?.end ?? t.end
  const frame = (at_: number) => <img src={at(slug, `frame?at=${at_.toFixed(1)}`)} alt="" loading="lazy" onError={noFrame} />
  return (
    <Accordion.Item value={scene.id} id={scene.id} className={`${here ? 'here ' : ''}${out ? 'out' : ''}`}>
      <Accordion.Control
        icon={(
          <span className="still">
            {frame(first + 0.3)}
            <b>{n}</b>
          </span>
        )}
      >
        <span className="said">{out ? scene.script_text : t.words.map(w => w.text).join(' ')}</span>
        <Text span size="sm" c="dimmed">{out ? 'Left out' : minutes(seconds)}</Text>
      </Accordion.Control>
      <Accordion.Panel keepMounted={false}>
        <Stack gap="md" align="start">
          {!out && (
            <div className="ends">
              {([['start', 'Starts', first + 0.1], ['end', 'Ends', last - 0.1]] as const).map(([side, name, when]) => (
                <Group key={side} gap="sm" wrap="nowrap">
                  {frame(when)}
                  <Stack gap={6}>
                    <b>{name}</b>
                    <Button variant="light" color="gray" size="xs" onClick={() => onStep(side, -0.25)}>Earlier</Button>
                    <Button variant="light" color="gray" size="xs" onClick={() => onStep(side, 0.25)}>Later</Button>
                  </Stack>
                </Group>
              ))}
            </div>
          )}
          {takes.length > 1 && (
            <>
              <Title order={3}>{`${takes.length} takes of this scene`}</Title>
              <ul className="takes">
                {takes.map((x, i) => {
                  const mine = !out && x.take === t.take
                  const long = length(clipsOf(S, scene, edit, x))
                  return (
                    <li key={x.take} className={mine ? 'mine' : ''}>
                      <UnstyledButton className="see" aria-label={`Watch take ${i + 1}`} onClick={() => onTake(x)}>
                        {frame(x.start + 0.6)}
                        <IconPlayerPlayFilled size={14} />
                      </UnstyledButton>
                      {mine
                        ? (
                            <span className="good">
                              <IconCheck size={16} />
                              In use
                            </span>
                          )
                        : (
                            <Button
                              variant="light"
                              size="xs"
                              aria-label={`Use this, take ${i + 1}`}
                              onClick={() => onChange(x.take === t.take
                                ? leave(scene, edit)
                                : { do: 'take', scene: scene.id, take: x.take })}
                            >
                              Use this
                            </Button>
                          )}
                      <Text span size="sm" c="dimmed">{why(x) ?? (long > 0 && minutes(long))}</Text>
                    </li>
                  )
                })}
              </ul>
            </>
          )}
          {!out && (
            <Slider
              name="Speed"
              says={`${speed}×${speed === t.speed ? ' automatic' : ''}`}
              from="1×"
              to={`${S.max_speed}×`}
              min={1}
              max={S.max_speed}
              step={0.01}
              value={speed}
              onChange={onSpeed}
              onLetGo={onHear}
            />
          )}
          <Group gap="xs">
            <Button variant="light" color="gray" size="xs" onClick={() => onChange(leave(scene, edit))}>
              {out ? 'Put this scene back' : 'Leave this scene out'}
            </Button>
            {!out && speed !== t.speed && (
              <Button
                variant="light"
                color="gray"
                size="xs"
                onClick={() => onChange({ do: 'speed', scene: scene.id, speed: t.speed })}
              >
                Automatic speed
              </Button>
            )}
          </Group>
        </Stack>
      </Accordion.Panel>
    </Accordion.Item>
  )
}
