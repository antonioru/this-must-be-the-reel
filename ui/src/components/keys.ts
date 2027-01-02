import { useEffect, useEffectEvent } from 'react'

// Whether the focus went where it is by the mouse. A control the mouse has just used does not take the Space key, so that it still
// plays the video after moving a slider; one reached with the keyboard has it for itself.
let mouse = true

addEventListener('pointerdown', () => {
  mouse = true
}, true)

addEventListener('keydown', (e) => {
  if (e.key === 'Tab') mouse = false
}, true)

/** Keys by name (`KeyboardEvent.key`; "mod+z": with ⌘ or Ctrl). They do nothing while typing in a field. */
export const useKeys = (keys: Record<string, () => void>): void => {
  const down = useEffectEvent((e: KeyboardEvent) => {
    const mod = e.metaKey || e.ctrlKey
    const run = keys[mod ? `mod+${e.key.toLowerCase()}` : e.key]
    const el = e.target as Element
    if (!run || e.altKey || e.shiftKey || el.closest('textarea, input:not([type=range])')) return
    if (!mod && !mouse && el.closest('button, a, summary, input')) return
    e.preventDefault()
    if (!e.repeat) run()
  })

  useEffect(() => {
    document.addEventListener('keydown', down)
    return () => document.removeEventListener('keydown', down)
  }, [])
}
