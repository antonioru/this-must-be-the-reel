// The server's routes (docs/contracts.md, C10), one function each. All throw ApiError.
import type {
  ApiFailure, Card, Color, ColorTables, Cover, CoverState, Creative, CreativeSave, Cut, CutSave, Detail, Exports, Job, Jobs, Kind,
  LibraryFile, Links, NewProject, Projects, RecordingCheck, Refused, Said, Scenes, Script, Shots, Sound, SoundLevel, Told
} from './types'

export class ApiError extends Error {
  code: string // one of ux.md's, or "invalid", or "http" when the answer says nothing
  status: number // 0: no answer
  entries?: Refused[]
  constructor(status: number, { error, code, entries }: ApiFailure) {
    super(error)
    this.status = status
    this.code = code
    this.entries = entries
  }
}

const OFFLINE = { code: 'offline', error: 'The app is not answering. Ask Claude to open it again, then try once more.' }
const silent = (status: number) => new ApiError(status, { code: 'http', error: 'Something went wrong. Try once more.' })

const call = async <T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> => {
  let r: Response
  const raw = body instanceof Blob
  try {
    r = await fetch(path, {
      method,
      signal,
      ...(body === undefined
        ? {}
        : {
            body: raw ? body : JSON.stringify(body),
            headers: { 'Content-Type': raw ? 'application/octet-stream' : 'application/json' }
          })
    })
  }
  catch {
    throw new ApiError(0, OFFLINE)
  }
  if (r.status === 204) return undefined as T
  const j = await r.json().catch(() => null)
  if (!r.ok || j === null) throw j?.error ? new ApiError(r.status, j) : silent(r.status)
  return j
}

/** Sends a recording. `sent`: how much of it has gone, 0 to 1, which fetch cannot tell. */
const upload = (file: File, sent: (share: number) => void): { done: Promise<RecordingCheck>, stop: () => void } => {
  const x = new XMLHttpRequest()
  const done = new Promise<RecordingCheck>((ok, no) => {
    x.open('POST', `/api/uploads?${query({ name: file.name })}`)
    x.responseType = 'json'
    x.upload.onprogress = e => sent(e.loaded / e.total)
    x.onload = () => {
      if (x.status < 300 && x.response) ok(x.response)
      else no(x.response?.error ? new ApiError(x.status, x.response) : silent(x.status))
    }
    x.onerror = () => no(new ApiError(0, OFFLINE))
    x.send(file)
  })
  return { done, stop: () => x.abort() }
}

const get = <T>(path: string) => call<T>('GET', path)
const query = (values: object) => new URLSearchParams(Object.entries(values).map(([k, v]) => [k, String(v)]))

/** The address of something of a reel: `at("harbour-walk", "video")`. `made`: when that file was made, so that the
 *  browser does not show an older one of the same name. */
export const at = (slug: string, path: string, made?: string) =>
  `/api/projects/${slug}/${path}${made ? `?made=${encodeURIComponent(made)}` : ''}`

const name = encodeURIComponent

export const api = {
  /** What Claude has the page do, once there is something: held for up to half a minute. */
  page: (asks: { page: string, used: number, said: Said | null }, signal: AbortSignal) =>
    call<Told | object>('POST', '/api/page', asks, signal),

  projects: () => get<Projects>('/api/projects'),
  newProject: (p: NewProject) => call<Card>('POST', '/api/projects', p),
  project: (p: string) => get<Detail>(`/api/projects/${p}`),
  upload,

  models: () => get<Job>('/api/models'),
  setLanguage: (slug: string, language: string) => call<Detail>('PUT', at(slug, 'language'), { language }),
  startModels: (language: string) => call<Job>('POST', '/api/models', { language }),
  stopModels: () => call<Job>('DELETE', '/api/models'),
  jobs: (p: string) => get<Jobs>(at(p, 'jobs')),
  start: (p: string, kind: Kind, options: Job['options'] = {}) => call<Job>('POST', at(p, `jobs/${kind}`), options),
  stop: (p: string, kind: Kind) => call<Job>('DELETE', at(p, `jobs/${kind}`)),

  script: (p: string) => get<Script>(at(p, 'script')),
  saveScript: (p: string, text: string) => call<Script>('PUT', at(p, 'script'), { text }),
  scenes: (p: string) => get<Scenes>(at(p, 'scenes')),
  /** null: nothing picked yet */
  cut: (p: string) => get<Cut>(at(p, 'cut')).catch((e: ApiError) => {
    if (e.status === 404) return null
    throw e
  }),
  saveCut: (p: string, cut: CutSave) => call<Cut>('PUT', at(p, 'cut'), cut),
  shots: (p: string) => get<Shots>(at(p, 'shots')),
  saveShots: (p: string, s: Shots) => call<Shots>('PUT', at(p, 'shots'), s),
  color: (p: string) => get<Color>(at(p, 'color')),
  saveColor: (p: string, c: Color) => call<Color>('PUT', at(p, 'color'), c),
  colorDefault: () => get<Color>('/api/color/default'),
  colorTables: (c: Color) => get<ColorTables>(`/api/color/tables?${query(c)}`),
  sound: (p: string) => get<Sound>(at(p, 'sound')),
  saveSound: (p: string, s: Sound) => call<Sound>('PUT', at(p, 'sound'), s),
  soundLevel: (p: string, s: Partial<Sound>) => get<SoundLevel>(`${at(p, 'sound-level')}?${query(s)}`),

  creative: (p: string) => get<Creative>(at(p, 'creative')),
  saveCreative: (p: string, c: CreativeSave) => call<Creative>('PUT', at(p, 'creative'), c),
  links: (p: string) => get<Links>(at(p, 'links')),
  saveLinks: (p: string, urls: string[]) => call<Links>('PUT', at(p, 'links'), { links: urls.map(url => ({ url })) }),
  showLinks: (p: string) => call<Links>('POST', at(p, 'links/show'), {}),
  /** `called`: what it was asked for as, since a picture from the web is often called "images". */
  addToLibrary: (kind: LibraryFile['kind'], file: File, called: string) =>
    call<LibraryFile>('POST', `/api/library/${kind}?${query({ name: called + (/\.\w+$/.exec(file.name)?.[0] ?? '') })}`, file),

  exports: (p: string) => get<Exports>(at(p, 'exports')),
  cover: (p: string) => get<CoverState>(at(p, 'cover')),
  /** plain: it is not Claude's, as nobody answered. */
  autoCover: (p: string) => call<CoverState & { plain: boolean }>('POST', at(p, 'cover/auto'), {}),
  saveCover: (p: string, c: Cover) => call<CoverState>('PUT', at(p, 'cover'), c),
  revealCover: (p: string) => call<void>('POST', at(p, 'cover/reveal')),
  reveal: (p: string, file: string) => call<void>('POST', at(p, `exports/${name(file)}/reveal`))
}
