import { Button, Card, Stack, Text, Textarea } from '@mantine/core'
import { IconArrowRight } from '@tabler/icons-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type ApiError } from '../../api'
import { busy, coming, failure, found, next, OTHER_LANGUAGE, prepares, useJobsNow } from '../../jobs'
import { useReel } from '../../reel'
import { follow, go, stagePath } from '../../route'
import { called, Download, Languages, remember, useLanguages } from './Language'
import { about, plain, remarksIn } from './start'
import { Fold } from '../../components/Fold'
import { Thumb } from '../../components/Frame'
import { Notice, Wizard } from '../../components/Wizard'
import { Working } from '../../components/Working'

/** Step 1 of a video that is uploaded: the analysis at work, or what it found. */
export const Analysis = () => {
  const { slug, detail, reload } = useReel()
  const { jobs, running, job: now, refresh } = useJobsNow()
  const { summary } = detail
  const [error, setError] = useState<string | null>(null)
  const asked = useRef<string | boolean>(false)
  const before = useRef<string | null>(undefined)
  const job = jobs?.analyze ?? null
  const on = job?.state === 'running'
  const tools = running?.kind === 'models'
  const { kind, wrong: failed, auto } = jobs
    ? next(jobs.analyze, jobs.models, summary?.analysed_at, detail.language, detail.language_sure)
    : { wrong: null }
  const starting = () => coming(asked.current, jobs?.analyze, jobs?.models)

  const start = useCallback(async () => {
    if (starting()) return // clicked twice
    asked.current = true
    setError(null)
    try {
      asked.current = (await (kind === 'models' ? api.startModels(detail.language) : api.start(slug, 'analyze'))).started!
    }
    catch (e) {
      asked.current = false
      setError((e as ApiError).message)
    }
    refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `starting` is made anew each time, from `jobs`
  }, [slug, refresh, kind, jobs, detail.language])

  // a new video starts by itself, as soon as nothing else runs. So does one that was done when this page was opened, but its scenes
  // were deleted
  useEffect(() => {
    const goes = auto || (job?.state === 'done' && !summary && job.started === before.current)
    if (!running) {
      if (goes && !error) start()
    }
    else if (on || goes) setError(null) // refused, because this runs already, or another video: then it goes on by itself
  }, [running, on, auto, job, summary, error, start])

  useEffect(() => { // and goes on by itself, unless it was over when this page was opened
    if (!job) return
    if (before.current === undefined) before.current = on ? null : job.started
    else if (job.state === 'done' && job.started !== before.current) { // over before it was seen at work
      if (summary) go(stagePath(slug, 'scenes'))
      else reload()
    }
  }, [on, job, summary, slug, reload])

  const stop = async () => {
    try {
      await (tools ? api.stopModels() : api.stop(slug, 'analyze'))
    }
    catch (e) {
      setError((e as ApiError).message)
    }
    refresh()
  }

  const free = !busy(running, slug) // what the user presses here can start
  // eslint-disable-next-line react-hooks/refs -- after each start the jobs are read again, and that draws
  const ended = free && !starting() ? failed : null
  if (ended?.error?.startsWith(OTHER_LANGUAGE)) return <Which error={error} onError={setError} />
  const wrong = error ?? (ended && (ended.state === 'stopped' ? 'You stopped it.' : failure(ended, !summary)))
  const preview = <Thumb slug={slug} />
  const other = <Button component="a" variant="default" href="/" onClick={follow}>Use another video</Button>
  if (wrong !== null && !summary) return (
    <Wizard
      stage="analysis"
      detail={detail}
      title="That did not work"
      about={wrong}
      preview={preview}
      back={other}
      next={<Button size="md" onClick={start}>Try again</Button>}
    />
  )
  if (on || auto || !summary) {
    if (tools) return (
      <Wizard
        stage="analysis"
        detail={detail}
        title="Getting ready"
        about={'The tools for listening and seeing are fetched. This happens once, and goes on by itself. '
          + 'You can do something else meanwhile.'}
        preview={preview}
      >
        <Working job={now} label="Getting ready" usually="This takes some minutes" onStop={stop} />
      </Wizard>
    )
    const waits = running && !on ? `Waiting for “${running.name}” to be done` : null
    const usually = prepares(job)
      ? 'A video from a phone takes longer: it is prepared first'
      : `Usually ${about(detail.duration_s)}`
    return (
      <Wizard
        stage="analysis"
        detail={detail}
        title="Finding your best takes"
        about="You can do something else meanwhile. It goes on by itself, and then your scenes open."
        preview={preview}
      >
        <Working job={job} label="Finding your best takes" usually={waits ?? usually} onStop={stop} />
      </Wizard>
    )
  }
  return (
    <Wizard
      stage="analysis"
      detail={detail}
      title={found(summary.scenes, summary.takes + summary.left_out).join(' ')}
      preview={preview}
      about="Your scenes are ready: look through them next. If a name or a word is spelled wrong in the captions, correct it here first."
      notice={(wrong || detail.problem) && (
        <Notice text={wrong ?? detail.problem!} onClose={error ? () => setError(null) : undefined}>
          <Button variant="default" size="xs" disabled={!free} onClick={start}>Try again</Button>
        </Notice>
      )}
      back={<Button component="a" variant="default" href="/" onClick={follow}>New video</Button>}
      next={(
        <Button component="a" size="md" href={stagePath(slug, 'scenes')} onClick={follow} rightSection={<IconArrowRight size={18} />}>
          Next: scenes
        </Button>
      )}
    >
      <Captions
        slug={slug}
        onAgain={async () => {
          await start()
          reload()
        }}
        waits={!free}
      />
    </Wizard>
  )
}

/** It does not sound like the language that was chosen. So it asks, and never changes that by itself: a strong accent sounds much the same. The answer starts
 *  the analysis anew (jobs.ts, `next`), which fetches first what it needs. */
const Which = ({ error, onError }: { error: string | null, onError: (text: string | null) => void }) => {
  const { slug, detail, reload } = useReel()
  const all = useLanguages()
  const [language, setLanguage] = useState('en')
  const [asking, setAsking] = useState(false)

  const say = () => {
    setAsking(false)
    onError(null)
    api.setLanguage(slug, language).then(() => {
      remember(language)
      reload()
    }, e => onError(e.message))
  }

  return (
    <Wizard
      stage="analysis"
      detail={detail}
      notice={error && <Notice text={error} onClose={() => onError(null)} />}
      title={`Is this ${called(detail.language)}?`}
      preview={<Thumb slug={slug} />}
      about={detail.language === 'en'
        ? 'I hardly understood it. A strong accent can do that, and so can another language. Say what you speak in it, and I listen again.'
        : 'It sounds like English to me. Say what you speak in it, and I listen again.'}
      back={<Button component="a" variant="default" href="/" onClick={follow}>Use another video</Button>}
      next={(
        <Button size="md" onClick={() => (language === 'en' || all[language] ? say() : setAsking(true))}>
          {`It is ${called(language)}`}
        </Button>
      )}
    >
      <Card><Languages value={language} all={all} onChange={setLanguage} /></Card>
      <Download language={asking ? language : null} onNo={() => setAsking(false)} onYes={say} />
    </Wizard>
  )
}

/** The captions are written as the script has them: a misheard name is mended here, and the scenes are cut again by it. */
const Captions = ({ slug, onAgain, waits }: { slug: string, onAgain: () => Promise<void>, waits: boolean }) => {
  const [text, setText] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [was, setWas] = useState('')

  useEffect(() => {
    api.script(slug).then(plain).then((t) => {
      setText(t)
      setWas(t)
    }, e => setError(e.message))
  }, [slug])

  const save = async () => {
    try {
      await api.saveScript(slug, text!)
      await onAgain()
    }
    catch (e) {
      setError((e as ApiError).message)
    }
  }

  return (
    <Fold title="Is a word in the captions wrong?">
      <Stack gap="sm" align="start">
        <Text c="dimmed">
          {`This is what is said in your video${remarksIn(was).length ? ', and in brackets what I left out of it' : ''}. `
            + 'Correct a name or a word, and the captions follow.'}
        </Text>
        <Textarea
          w="100%"
          rows={10}
          value={text ?? ''}
          disabled={text === null}
          aria-label="What is said"
          onChange={e => setText(e.target.value)}
          error={error}
        />
        <Button disabled={waits || text === null || text === was || !text.trim()} onClick={save}>Save and analyze again</Button>
      </Stack>
    </Fold>
  )
}
