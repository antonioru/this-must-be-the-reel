import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api, type ApiError } from './api'
import type { Job, Jobs, Kind, Running } from './types'

// ---------- the words for them ----------

const DOING: Record<Kind, string> = {
  models: 'Getting the tools ready',
  analyze: 'Finding the best takes',
  creative: 'Looking for ideas',
  check: 'Refreshing the pictures',
  export: 'Making the final video'
}

/** What the user sees of a job: its steps, each made of some of the log's, and the share of the time that each usually takes. */
export const STEPS: Partial<Record<Kind, { text: string, of: string[], takes: number }[]>> = {
  models: [
    { text: 'Getting the one that listens', of: ['speech'], takes: 0.94 },
    { text: 'Getting the ones that see', of: ['face', 'person'], takes: 0.06 }
  ],
  analyze: [
    { text: 'Listening to your voice', of: ['probe', 'audio', 'sound'], takes: 0.04 },
    { text: 'Writing down what you say', of: ['asr'], takes: 0.26 },
    { text: 'Watching your face', of: ['visual'], takes: 0.68 },
    // `report` was the last step of version 0.1.2
    { text: 'Picking your best takes', of: ['detect', 'report'], takes: 0.02 }
  ],
  creative: [
    { text: 'Watching your video', of: ['brief'], takes: 0.03 },
    { text: 'Coming up with ideas', of: ['claude'], takes: 0.94 },
    { text: 'Trying them out', of: ['check', 'finish'], takes: 0.03 }
  ],
  export: [
    { text: 'Drawing every frame', of: ['draw'], takes: 0.9 },
    { text: 'Mixing the sound', of: ['sound'], takes: 0.03 },
    { text: 'Checking the captions', of: ['captions'], takes: 0.07 }
  ]
}

/** A phone's video is first made into an ordinary one, which takes longer than all the rest. Its log counts that as a step before the others. */
export const prepares = (job: Job | null): boolean =>
  job?.kind === 'analyze' && !!job.step && job.step.i > STEPS.analyze!.flatMap(s => s.of).indexOf(job.step.name) + 1

const COPY = { text: 'Preparing your video', of: ['copy'], takes: 0.8 }

export const stepsOf = (job: Job) => {
  const steps = STEPS[job.kind] ?? []
  return prepares(job) ? [COPY, ...steps.map(s => ({ ...s, takes: s.takes * (1 - COPY.takes) }))] : steps
}

/** Which of its steps a job is at, and how far it is in all, 0 to 1. */
export const where = (job: Job, now = Date.now()): { step: number, share: number } => {
  const steps = stepsOf(job)
  const name = job.step?.name ?? ''
  const step = steps.findIndex(s => s.of.includes(name))
  if (step < 0) return { step: 0, share: 0 }
  const { of, takes } = steps[step]
  const before = steps.slice(0, step).reduce((a, s) => a + s.takes, 0)
  // Claude's work has no count: it goes by the clock, and never quite arrives
  const share = name === 'claude'
    ? 1 - Math.exp((Date.parse(job.started!) - now) / 300e3)
    : (of.indexOf(name) + (job.progress ?? 0)) / of.length
  return { step, share: before + takes * Math.min(1, Math.max(0, share)) }
}

/** How long something still takes, by how long it took so far; null: too early to tell. */
export const left = (started: string, share: number, now = Date.now()): string | null => {
  const gone = (now - Date.parse(started)) / 1000
  const s = share > 0 ? (gone * (1 - share)) / share : 0
  if (share < 0.08 || gone < 10) return null
  const min = Math.round(s / 60) || 1
  return s < 50 ? 'less than a minute left' : `about ${min} minute${min > 1 ? 's' : ''} left`
}

/** Why a job did not do it, for people: without folders, and without what kind of an error Python calls it. `titled`: a title
 *  above it says already that it did not work, so only the reason comes, or nothing where there is none. */
export const failure = (job: Job, titled = false): string => {
  if (job.state !== 'failed') return job.error ?? ''
  if (job.error?.startsWith(NO_MODELS)) { // seen only when `next` does not fetch them by itself
    return 'The tools for listening and seeing were fetched, but they are gone again. A virus scanner can do that. '
      + 'Ask Claude to help you allow them, then try again.'
  }
  const why = (job.error ?? '')
    .replace(/^([\w.]*(Error|Exception): )?(\[(Errno|WinError) \d+\] )?/, '')
    .replace(/(['"])(?:[A-Za-z]:)?[\\/](?:(?!\1).)*[\\/]((?:(?!\1)[^\\/\n])+)\1/g, '$1$2$1') // in quotes a folder's name can have anything in it
    .replace(/(?<!\w)[A-Za-z]:\\(?:[^\\":\n]*\\)*/g, '') // on Windows
    .replace(/(?<![\w.:/])\/(?:[^/'",:\n]*[^\s/'",:]\/)+([^\s/'",:]+)/g, '$1')
  return `${titled ? '' : 'That did not work. '}${/^[a-z]+ /.test(why) ? why[0].toUpperCase() + why.slice(1) : why}`.trim()
}

/** What an analysis found, as the two tones of its title. */
export const found = (scenes: number, takes: number): [string, string] =>
  [scenes === 1 ? 'One scene' : `${scenes} scenes`, takes === 1 ? 'from one take' : `from ${takes} takes`]

/** The analysis ends with this where a tool for listening or seeing is missing (engine/download_models.py). */
export const NO_MODELS = 'The speech and face models are not on this computer yet.'
/** And with this where it seems to be another language than the one that was chosen: then the user is asked, once (engine/language.py). */
export const OTHER_LANGUAGE = 'This seems to be another language than the one that was chosen.'
/** It ended before it was done. */
export const over = (job: Job): boolean => ['failed', 'stopped', 'interrupted'].includes(job.state)

/** What a video waits for, until it has its scenes, or has them anew. The tools for listening and seeing come first, by a
 *  job of their own: once on a computer, and again where they are gone, as the analysis then says. But not by itself if a
 *  good fetch ended in the hour before that analysis: something here takes them away each time, and a fetch is 0.7 GB.
 *  `scenes`: when those that are there were made. `language`: the video's, as a fetch for English is none for the others,
 *  which have a tool of their own; `sure`: the user has said it, when asked. `wrong`: the job that failed, which the user
 *  starts again; `auto`: it goes on by itself. */
export const next = (analyze: Job, models: Job, scenes: string | null = null, language = 'en', sure = false): {
  kind: 'models' | 'analyze'
  wrong: Job | null
  auto: boolean
} => {
  if ((models.options.language ?? 'en') === 'en' !== (language === 'en')) models = { ...models, state: 'idle' }
  if (sure && analyze.state === 'failed' && analyze.error?.startsWith(OTHER_LANGUAGE)) { // answered
    analyze = { ...analyze, state: 'idle' }
    scenes = null
  }
  if (scenes && !(over(analyze) && Date.parse(scenes) < Date.parse(analyze.ended!))) return { kind: 'analyze', wrong: null, auto: false }
  const gone = analyze.state === 'failed' && !!analyze.error?.startsWith(NO_MODELS)
  // a good fetch: below 0, it came after the analysis
  const since = models.state === 'done' ? Date.parse(analyze.started!) - Date.parse(models.ended!) : Infinity
  let wrong: Job | null = null
  if (over(models)) wrong = models
  else if (over(analyze) && (!gone || (since >= 0 && since < 3600e3))) wrong = analyze
  return {
    kind: wrong === models || (gone && since >= 0) ? 'models' : 'analyze',
    wrong,
    auto: !wrong && (gone || analyze.state === 'idle')
  }
}

/** A start that the page asked for is under way until the page has seen that run: at work, or over already, as one that
 *  ends in its first moment. `asked`: when it began, as the server answered; true until it does. `jobs`: what it can
 *  be; undefined: not known yet. */
export const coming = (asked: string | boolean, ...jobs: (Job | undefined)[]): boolean =>
  typeof asked === 'string' ? !jobs.some(j => j?.started && j.started >= asked) : asked

/** The job when it is over. A question that gets no answer is asked again, as the job goes on all the same. */
export const ended = async (slug: string, job: Job): Promise<Job> => {
  while (job.state === 'running') {
    await new Promise(r => setTimeout(r, 700))
    job = await api.jobs(slug).then(({ jobs }) => jobs[job.kind], (e: ApiError) => {
      if (e.status) throw e
      return job
    })
  }
  return job
}

/** Why no other job of this video can start now; null: one can. A check of it makes room (server/jobs.py, `start`). */
export const busy = (running: Running | null, slug: string): string | null => {
  if (!running || (running.kind === 'check' && running.project === slug)) return null
  const whose = running.kind === 'models' ? '' : ` for “${running.name}”`
  // a job that an earlier version started can be of a kind that is gone
  return `${DOING[running.kind] ?? 'Something is at work'}${whose}. This can start when that is done.`
}

// ---------- how they are going ----------

/** Whether anything in an answer is at work. A job ends a moment before that is written down: then nothing runs, and
 *  its state still says so. */
export const atWork = (running: Running | null, jobs: Jobs['jobs'] | null): boolean =>
  !!running || Object.values(jobs ?? {}).some(j => j.state === 'running')

export type JobsNow = {
  jobs: Jobs['jobs'] | null // the open video's; null without one, or until they are known
  running: Running | null // on the whole computer
  job: Job | null // the running one, in full
  heard: boolean // a conversation hears what the page wants of Claude
  asked: string[] // the news links that the user wants in the video now, and that are not in it yet
  error: string | null // the server does not answer
  refresh: () => void // now: call it after a start or a stop
}

/** Asks once a second while something runs, every 10 s otherwise, and not at all in a hidden tab with nothing running. */
export const useJobs = (slug: string | null): JobsNow => {
  const [now, setNow] = useState<Omit<JobsNow, 'refresh'> & { of?: string | null }>({
    jobs: null,
    running: null,
    job: null,
    heard: true,
    asked: [],
    error: null
  })
  const poll = useRef(() => {})

  useEffect(() => {
    let timer = 0
    let turn = 0
    let gone = false
    let on = false
    const ask = async () => {
      const t = ++turn
      clearTimeout(timer)
      try {
        const mine = slug ? await api.jobs(slug) : null
        const running = mine ? mine.running : (await api.projects()).running
        let job: Job | null = null
        if (running?.kind === 'models') job = await api.models()
        else if (running) job = (mine && running.project === slug ? mine : await api.jobs(running.project)).jobs[running.kind]
        if (gone || t !== turn) return
        on = atWork(running, mine?.jobs ?? null)
        setNow({ of: slug, jobs: mine?.jobs ?? null, running, job, heard: mine?.claude ?? true, asked: mine?.news ?? [], error: null })
      }
      catch (e) {
        if (gone || t !== turn) return
        const { status, message } = e as ApiError
        setNow(n => ({ ...n, error: status ? null : message })) // what the server refuses, the screen says
      }
      if (!document.hidden || on) timer = window.setTimeout(ask, on ? 1000 : 10000)
    }
    const seen = () => {
      if (!document.hidden) ask()
    }
    poll.current = ask
    ask()
    document.addEventListener('visibilitychange', seen)
    return () => {
      gone = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', seen)
    }
  }, [slug])

  const refresh = useCallback(() => poll.current(), [])
  return { ...now, jobs: now.of === slug ? now.jobs : null, refresh } // not the video's that was open before
}

export const JobsContext = createContext<JobsNow | null>(null)
export const useJobsNow = (): JobsNow => useContext(JobsContext)!
