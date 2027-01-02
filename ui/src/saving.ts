// What the user changes in a step: as it is now, what can be taken back, and whether it is saved. It saves by itself.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { setGuard } from './route'

/** One save at a time, `wait` ms after the last change, or at once with `flush`. `send` sends what there is then:
 *  true when it is saved. */
export class Queue {
  private timer: ReturnType<typeof setTimeout> | undefined
  private at: Promise<boolean> | null = null
  waiting = false // something is not sent yet
  private send: () => Promise<boolean>
  private wait: number
  constructor(send: () => Promise<boolean>, wait: number) {
    this.send = send
    this.wait = wait
  }

  get busy() { return this.at !== null }
  put(): void {
    this.waiting = true
    clearTimeout(this.timer)
    this.timer = setTimeout(() => this.flush(), this.wait)
  }

  /** True: nothing is left to save. */
  async flush(): Promise<boolean> {
    clearTimeout(this.timer)
    while (this.at) await this.at
    if (!this.waiting) return true
    this.waiting = false
    this.at = this.send().finally(() => {
      this.at = null
    })
    if (!await this.at) this.waiting = true
    return !this.waiting
  }

  /** When nothing is on its way. */
  async idle(): Promise<void> { while (this.at) await this.at }
  stop(): void { clearTimeout(this.timer) }
}

/** What a step draws of its edits. `steps`: how many can be taken back. `saving`: null when it could not be saved. */
export type Look<T> = { now: T, steps: number, saving: boolean | null, error: string | null }

/** What the bar below says of them. */
export const statusOf = ({ steps, saving, error }: Look<unknown>): string => {
  if (saving) return 'Saving…'
  return steps && !error && saving !== null ? 'Saved' : ''
}

/** `save` saves what there is then. It throws why it cannot be saved: then the changes stay on the page, and go with
 *  the next one. */
export class Edits<T> {
  before: T[] = [] // what undo goes back through
  readonly queue: Queue
  private look: Look<T>
  private draw: (look: Look<T>) => void
  private step: string | undefined // of the last change
  private refused: string | null = null // why what Claude changed was not taken

  constructor(first: Look<T>, save: () => Promise<unknown>, wait: number, draw: (look: Look<T>) => void) {
    this.look = first
    this.draw = draw
    this.queue = new Queue(async () => {
      try {
        await save()
        this.show({ saving: this.queue.waiting }) // true: something has changed meanwhile
        return true
      }
      catch (e) {
        this.refuse((e as Error).message)
        this.show({ saving: null })
        return false
      }
    }, wait)
  }

  get now(): T { return this.look.now }
  show(what: Partial<Look<T>>): void {
    this.look = { ...this.look, ...what, steps: this.before.length }
    this.draw(this.look)
  }

  refuse(why: string): void {
    this.refused = why
    this.show({ error: why })
  }

  /** Changes with the same `step` are taken back together (a slider's way). */
  change(next: T, step?: string): void {
    if (!step || step !== this.step) this.before.push(this.now)
    this.step = step
    this.put(next)
  }

  /** `back`: what it goes back to, by how it is and how it was. */
  undo(back: (now: T, was: T) => T = (_, was) => was): void {
    const was = this.before.pop()
    if (was === undefined) return
    this.step = undefined
    this.put(back(this.now, was))
  }

  /** What the server made of it. `before`: what can still be taken back. */
  restart(now: T, before: T[] = []): void {
    this.before = before
    this.step = undefined
    this.show({ now })
  }

  private put(next: T): void {
    this.show({ now: next, saving: true, error: null })
    this.queue.put()
  }

  /** What Claude changes with `make`. It hears when that is saved: null, or why it was not taken. */
  async told(make: () => void): Promise<string | null> {
    this.refused = null
    make()
    await this.queue.flush()
    return this.refused
  }

  /** From here on nobody leaves with something unsaved. What this gives ends that, when the step closes. */
  guard(): () => void {
    const { queue } = this
    let tried = false
    const warn = (e: BeforeUnloadEvent) => {
      if (!queue.waiting && !queue.busy) return
      e.preventDefault()
      e.returnValue = ''
    }
    setGuard(async (leave) => {
      if (await queue.flush() || tried) {
        setGuard(null)
        leave()
      }
      else tried = true // what cannot be saved is said once
    })
    addEventListener('beforeunload', warn)
    return () => {
      queue.stop()
      setGuard(null)
      removeEventListener('beforeunload', warn)
    }
  }
}

/** The edits of a step for as long as it is open: what it draws, and what changes them. `error`: what it says at
 *  first. */
export const useEdits = <T>(
  first: T,
  save: () => Promise<unknown>,
  wait: number,
  error: string | null = null
): [Look<T>, Edits<T>] => {
  const [look, draw] = useState<Look<T>>({ now: first, steps: 0, saving: false, error })
  const newest = useRef(save)
  // eslint-disable-next-line react-hooks/refs -- read when something is saved, not while the step is drawn
  const [edits] = useState(() => new Edits(look, () => newest.current(), wait, draw))

  useLayoutEffect(() => {
    newest.current = save
  })

  useEffect(() => edits.guard(), [edits])
  return [look, edits]
}
