import { expect, test, vi } from 'vitest'
import file from '../../tests/server/fixtures/api/jobs.json'
import rules from '../../engine/language.py?raw'
import tools from '../../engine/download_models.py?raw'
import { api, ApiError } from './api'
import {
  atWork, busy, coming, ended, failure, found, left, next, NO_MODELS, OTHER_LANGUAGE, prepares, STEPS, stepsOf, where
} from './jobs'
import type { Job, Jobs, Kind } from './types'

const { jobs, running } = file as unknown as Jobs

test('why a job failed: no folders, and none of Python\'s own words', () => {
  const say = (error: string | null, kind: Kind = 'export') => failure({ ...jobs[kind], state: 'failed', error })
  expect(say('FileNotFoundError: [Errno 2] No such file or directory: \'/Users/a b/My films/one.mov\''))
    .toBe('That did not work. No such file or directory: \'one.mov\'')
  expect(say('/Users/a/My films/one.mov is not /private/tmp/x/two.mov, 3/4 done'))
    .toBe('That did not work. one.mov is not two.mov, 3/4 done')
  expect(say('PermissionError: [WinError 32] The process cannot access the file: \'C:\\\\Users\\\\José B\\\\Reels\\\\one.mov\''))
    .toBe('That did not work. The process cannot access the file: \'one.mov\'')
  expect(say('C:\\Users\\a b\\My films\\one.mov is not D:\\two.mov, 3/4 done'))
    .toBe('That did not work. one.mov is not two.mov, 3/4 done')
  expect(say('[Errno 13] Permission denied: \'/Users/a b/one.mov\''))
    .toBe('That did not work. Permission denied: \'one.mov\'')
  // a name with an apostrophe or a comma, as Python says it and as ffmpeg does, and a folder on a company's server
  for (const folder of ['/Volumes/José\'s reels/', 'C:\\\\Users\\\\Zoë O\'Brien\\\\']) {
    expect(say(`[Errno 13] Permission denied: "${folder}one.mov"`)).toBe('That did not work. Permission denied: "one.mov"')
  }
  expect(say('C:\\Users\\O\'Brien, Zoë\\one.mov: Invalid data')).toBe('That did not work. one.mov: Invalid data')
  expect(say('[WinError 5] Access is denied: \'\\\\\\\\server\\\\users\\\\one.mov\''))
    .toBe('That did not work. Access is denied: \'one.mov\'')
  expect(say('ffmpeg could not read https://a.b/c/d')).toBe('That did not work. Ffmpeg could not read https://a.b/c/d')
  expect(say(null, 'creative')).toBe('That did not work.')
  expect(failure({ ...jobs.export, state: 'interrupted', error: 'It was cut off.' })).toBe('It was cut off.')
  // below a title that says it already
  expect(['ffmpeg could not read \'/a/one.mov\'', null].map(error => failure({ ...jobs.analyze, state: 'failed', error }, true)))
    .toEqual(['Ffmpeg could not read \'one.mov\'', ''])
})

test('one is not many', () => {
  expect([found(1, 1), found(1, 3), found(4, 10)])
    .toEqual([['One scene', 'from one take'], ['One scene', 'from 3 takes'], ['4 scenes', 'from 10 takes']])
})

test('how far a job is: the steps people see, by the time that they take', () => {
  const at = (kind: Kind, name: string, progress: number | null = null, now?: number): ReturnType<typeof where> =>
    where({ ...jobs[kind], kind, started: '2026-12-20T10:00:00+00:00', step: { name, i: 1 }, progress } as Job, now)
  for (const steps of Object.values(STEPS)) expect(steps.reduce((a, s) => a + s.takes, 0)).toBeCloseTo(1)
  expect(where({ ...jobs.analyze, step: null })).toEqual({ step: 0, share: 0 })
  expect(at('analyze', 'asr', 0.5).step).toBe(1)
  expect(at('analyze', 'asr', 0.5).share).toBeCloseTo(0.17)
  expect(at('analyze', 'detect').share).toBeCloseTo(0.98)
  const step = (name: string, i: number, progress: number | null = null) => ({ ...jobs.analyze, step: { name, i }, progress }) as Job
  const copy = step('copy', 1, 0.5)
  const probe = step('probe', 2)
  expect(stepsOf(copy).map(s => s.text)[0]).toBe('Preparing your video')
  expect(stepsOf(copy).reduce((a, s) => a + s.takes, 0)).toBeCloseTo(1)
  expect([where(copy).share, where(probe).share, where(probe).step]).toEqual([0.4, 0.8, 1])
  expect([step('asr', 4), step('asr', 5), step('detect', 6), step('detect', 7)].map(prepares)).toEqual([false, true, false, true])
  // what version 0.1.2 left
  expect([step('report', 7), step('report', 8)].map(j => [prepares(j), stepsOf(j)[where(j).step].text]))
    .toEqual([[false, 'Picking your best takes'], [true, 'Picking your best takes']])
  expect([where({ ...jobs.models, step: { name: 'speech', i: 1 }, progress: 0.5 }).share, at('models', 'person').step])
    .toEqual([0.47, 1])
  const start = Date.parse('2026-12-20T10:00:00+00:00')
  const claude = [0, 5, 10, 40].map(min => at('creative', 'claude', null, start + min * 60e3).share)
  expect(claude.every((s, i) => i === 0 || s > claude[i - 1]) && claude[0] < 0.04 && claude[3] < 0.98).toBe(true)
})

test('how long a job still takes', () => {
  const start = '2026-12-20T10:00:00Z'
  const at = (s: number) => Date.parse(start) + s * 1000
  expect([left(start, 0.05, at(60)), left(start, 0.5, at(5))]).toEqual([null, null]) // too early to tell
  expect([left(start, 0.5, at(120)), left(start, 0.9, at(180))])
    .toEqual(['about 2 minutes left', 'less than a minute left'])
})

test('something is at work as long as anything in the answer says so', () => {
  const idle = Object.fromEntries(
    Object.entries(jobs).map(([kind, job]) => [kind, { ...job, state: 'done' }])) as Jobs['jobs']
  expect([atWork(running, idle), atWork(null, idle), atWork(null, null)]).toEqual([true, false, false])
  // it has just ended, and that is not written down yet
  expect(atWork(null, { ...idle, analyze: { ...idle.analyze, state: 'running' } })).toBe(true)
})

test('what a new video waits for: the tools first, and a fetch of them that failed is not started again by itself', () => {
  const job = (state: Job['state'], started: string | null = null, error: string | null = null, ended = started) =>
    ({ ...jobs.models, state, started, ended, error })
  const idle = job('idle')
  const none = job('failed', '2026-12-20T10:05', `${NO_MODELS} Run: reel download-models (looked in /a/b)`)
  expect(next(idle, idle)).toEqual({ kind: 'analyze', wrong: null, auto: true })
  expect(next(idle, job('done', '2026-12-20T10:00'))).toEqual({ kind: 'analyze', wrong: null, auto: true })
  for (const bad of ['failed', 'stopped', 'interrupted'] as const) {
    expect(next(idle, job(bad))).toEqual({ kind: 'models', wrong: job(bad), auto: false })
    expect(next(job(bad), job('done'))).toEqual({ kind: 'analyze', wrong: job(bad), auto: false })
  }
  for (const before of [idle, job('done', '2026-12-20T09:00')]) {
    expect(next(none, before)).toEqual({ kind: 'models', wrong: null, auto: true })
  }
  expect(next(none, job('done', '2026-12-20T10:05', null, '2026-12-20T10:06'))).toEqual({ kind: 'analyze', wrong: null, auto: true })
  // fetched well a moment before, and gone again: something takes them away each time, so the user has to look first
  for (const ended of ['2026-12-20T09:06', '2026-12-20T10:05']) {
    expect(next(none, job('done', '2026-12-20T09:00', null, ended))).toEqual({ kind: 'models', wrong: none, auto: false })
  }
  expect(failure(none)).toMatch(/^The tools for listening and seeing were fetched, but they are gone again\. .* then try again\.$/)
  expect(next(job('done'), job('done')).auto).toBe(false)
  // and one that has its scenes waits for nothing, unless they were to be made anew and that did not end
  const again = (analyze: Job, models = idle, ended = '2026-12-20T10:07') => next({ ...analyze, ended }, models, '2026-12-20T09:00')
  for (const good of [idle, job('done')]) expect(again(good, job('failed'))).toEqual({ kind: 'analyze', wrong: null, auto: false })
  for (const bad of ['failed', 'stopped', 'interrupted'] as const) {
    expect(again(job(bad))).toMatchObject({ kind: 'analyze', wrong: { state: bad }, auto: false })
  }
  expect(again(none)).toEqual({ kind: 'models', wrong: null, auto: true })
  expect(again(job('failed'), idle, '2026-12-20T08:00').wrong).toBe(null) // the scenes were made since, by a command
  expect(tools).toContain(`NO_MODELS = "${NO_MODELS}`)
  // a fetch for English is none for the others, nor theirs for English: one that was stopped holds up no video that does not need it
  const of = (language: string, j: Job) => ({ ...j, options: { language } })
  const good = job('done', '2026-12-20T09:00', null, '2026-12-20T09:06')
  expect(next(idle, of('it', job('stopped')), null, 'en')).toEqual({ kind: 'analyze', wrong: null, auto: true })
  expect(next(idle, of('it', job('stopped')), null, 'fr').kind).toBe('models')
  expect([next(none, of('en', good), null, 'it').auto, next(none, of('it', good), null, 'fr').auto]).toEqual([true, false])
  // a start is under way until the page has seen that run, which can be over already then
  const run = job('failed', '2026-12-20T10:05')
  expect([coming(false, idle, idle), coming(true, run, idle), coming('2026-12-20T10:06', run, idle)]).toEqual([false, true, true])
  expect([coming(false, undefined), coming('2026-12-20T10:05', undefined)]).toEqual([false, true]) // not known yet
  for (const [analyze, models] of [
    [run, idle],
    [idle, job('done', '2026-12-20T10:05')],
    [run, job('running', '2026-12-20T10:07')]
  ]) expect(coming('2026-12-20T10:05', analyze, models)).toBe(false)
})

test('another language than the one chosen: the user is asked, and the answer starts the analysis anew', () => {
  const idle = { ...jobs.models, state: 'idle' } as Job
  const asks = { ...jobs.analyze, state: 'failed', error: OTHER_LANGUAGE, ended: '2026-12-20T10:05' } as Job
  expect(next(asks, idle)).toEqual({ kind: 'analyze', wrong: asks, auto: false })
  for (const scenes of [null, '2026-12-20T09:00']) {
    expect(next(asks, idle, scenes, 'it', true)).toEqual({ kind: 'analyze', wrong: null, auto: true })
  }
  expect(rules).toContain(`OTHER = "${OTHER_LANGUAGE}"`)
})

test('whoever waits for a job asks until it is over, also when nobody answers for a while', async () => {
  vi.useFakeTimers()
  const at = (state: Job['state']): Job => ({ ...jobs.analyze, state })
  const says = (state: Job['state']) => ({ running, jobs: { ...jobs, analyze: at(state) } }) as Jobs
  const wrong = (status: number) => new ApiError(status, { code: '', error: `Wrong: ${status}.` })
  const ask = vi.spyOn(api, 'jobs').mockResolvedValueOnce(says('running'))
    .mockRejectedValueOnce(wrong(0)).mockRejectedValueOnce(wrong(0)) // no answer, twice
    .mockResolvedValueOnce(says('done')).mockRejectedValueOnce(wrong(404))
  const end = ended('tide', at('running'))
  await vi.advanceTimersByTimeAsync(1000)
  expect(ask).toHaveBeenCalledOnce() // with a pause between two
  await vi.advanceTimersByTimeAsync(10e3)
  expect([await end, ask.mock.calls]).toEqual([at('done'), Array(4).fill(['tide'])])
  const gone = expect(ended('tide', at('running'))).rejects.toThrow('Wrong: 404.')
  await vi.advanceTimersByTimeAsync(10e3)
  await gone
  expect([await ended('tide', at('failed')), ask.mock.calls.length]).toEqual([at('failed'), 5]) // nothing to ask
  vi.useRealTimers()
})

test('why nothing else can start', () => {
  const { project } = running!
  const check = { ...running!, kind: 'check' as const }
  expect([busy(null, project), busy(check, project)]).toEqual([null, null]) // its own check makes room
  expect(busy(running, project)).toBe('Making the final video for “Harbour walk”. This can start when that is done.')
  expect(busy(check, 'another')).toBe('Refreshing the pictures for “Harbour walk”. This can start when that is done.')
  expect(busy({ ...check, kind: 'sfx' as Kind }, project))
    .toBe('Something is at work for “Harbour walk”. This can start when that is done.')
})
