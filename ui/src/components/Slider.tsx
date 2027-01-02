import { useEventListener } from '@mantine/hooks'
import { useLayoutEffect, useRef, useState } from 'react'

/** What a slider's events come to. In Chrome it jumps to a finger as soon as that touches it, also when the finger only wants to push the page. So
 *  the first change of a touch waits: the next one takes its place, letting go makes it count, and a page that moves instead drops it. */
export const grip = (set: (value: number) => void, letGo: () => void) => {
  let first = false
  let waits: number | null = null
  let moved = false

  const go = (value: number) => {
    waits = null
    moved = true
    set(value)
  }

  return {
    down: (mouse: boolean) => {
      first = !mouse
      waits = null
    },
    input: (value: number) => {
      if (!first) return go(value)
      first = false
      waits = value
    },
    cancel: () => { waits = null },
    // when it goes up, and when the browser says "change": the keys have only that
    done: () => {
      if (waits !== null) go(waits)
      if (moved) letGo()
      moved = false
    }
  }
}

/** The browser's own slider, with its name and words for its two ends. `says`: its value in words, where that is shown. `onLetGo`: it was moved,
 *  and is not held any more. */
export const Slider = ({ name, says, from, to, value, onChange, onLetGo, ...range }: {
  name: string
  says?: string
  from: string
  to: string
  min: number
  max: number
  step: number
  value: number
  onChange: (value: number) => void
  onLetGo?: () => void
}) => {
  const now = useRef({ onChange, onLetGo })

  useLayoutEffect(() => {
    now.current = { onChange, onLetGo }
  })

  // eslint-disable-next-line react-hooks/refs -- read when somebody moves it, not while it is drawn
  const [hand] = useState(() => grip(v => now.current.onChange(v), () => now.current.onLetGo?.()))
  const input = useEventListener('change', hand.done) // the browser's: React's onChange is every move
  return (
    <label className="slider">
      <b>
        {name}
        {' '}
        {says && <small aria-hidden="true">{says}</small>}
      </b>
      <input
        ref={input}
        type="range"
        {...range}
        value={value}
        aria-valuetext={says}
        onChange={e => hand.input(Number(e.target.value))}
        onPointerDown={e => hand.down(e.pointerType === 'mouse')}
        onPointerUp={hand.done}
        onPointerCancel={hand.cancel}
      />
      <span aria-hidden="true">{from}</span>
      <span aria-hidden="true">{to}</span>
    </label>
  )
}
