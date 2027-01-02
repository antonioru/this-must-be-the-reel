import { Button, Group, Text } from '@mantine/core'
import { useLocalStorage } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useState } from 'react'
import { api, type ApiError } from '../../api'
import type { Ask, CreativeChange, Wanted } from '../../types'
import { Choose } from '../../components/Choose'
import { Fold } from '../../components/Fold'
import { assetOf, homeOf, putIn, wantedOf, type Doc } from './doc'

/** A list that stays in this browser. */
const KEPT = { defaultValue: [], getInitialValueInEffect: false }

/** The files that only the user has: what Claude asks for now, and what its last run did (`ran`). */
export const useAsks = (slug: string, ran: Ask[] = []) => {
  const [wants, setWants] = useLocalStorage<Wanted[]>({ key: `wants:${slug}`, ...KEPT })
  const [given, setGiven] = useLocalStorage<string[]>({ key: `given:${slug}`, ...KEPT })
  const list = [...wants, ...ran.filter(a => a.kind !== 'clip' && !given.includes(a.name)).map(wantedOf)]

  const add = (more: Wanted[]) => {
    if (more.length) setWants(old => [...old.filter(w => !more.some(m => m.name === w.name)), ...more])
  }

  const settle = (w: Wanted) => { // of the lists as they are then: two files can be on their way at once
    if (wants.includes(w)) setWants(old => old.filter(x => x.name !== w.name))
    else setGiven(old => [...old, w.name])
  }

  return { list, now: wants.length > 0, add, settle }
}

/** Shows them, and puts what the user gives into the edit with `make`. `ideas`: what is in it once the file is there.
 *  `onSay`: what went wrong, or where the file is. */
export const Asks = ({ asks: { list, now, settle }, ideas, make, onSay }: {
  asks: ReturnType<typeof useAsks>
  ideas: () => Doc
  make: (changes: CreativeChange[]) => Promise<string | null>
  onSay: (text: string) => void
}) => {
  const give = async (w: Wanted, f: File) => {
    try {
      const asset = assetOf(await api.addToLibrary(homeOf(w), f, w.name))
      const wrong = w.entry.words || w.entry.at !== undefined
        ? await make(putIn(w, asset, ideas()))
        : `${w.name} is in your library now. Tell Claude in the chat where you want it.`
      if (wrong) onSay(wrong)
      settle(w)
    }
    catch (e) {
      onSay((e as ApiError).message)
    }
  }

  if (!list.length) return null
  const quoted = (words: string) => (words === words.toUpperCase() ? words.toLowerCase() : words)
  return (
    <Fold
      title={`Claude asks you for ${list.length === 1 ? 'one file' : `${list.length} files`}`}
      note="Logos and memes that it could not find by itself"
      open={now}
    >
      <ul className="asks">
        {list.map(w => (
          <li key={w.name}>
            <div>
              <b>{w.name}</b>
              <Text size="sm" c="dimmed">
                {w.entry.words ? `For when you say “${quoted(w.entry.words)}”` : 'To use where it fits'}
              </Text>
            </div>
            <Picture search={w.search} sound={!('type' in w.entry)} onFile={f => give(w, f)} onSkip={() => settle(w)} />
          </li>
        ))}
      </ul>
    </Fold>
  )
}

/** A picture (or a sound) that only the user can give: where to look for it, and a place to drop it. */
const Picture = ({ search, sound, onFile, onSkip }: {
  search: string
  sound: boolean
  onFile: (f: File) => Promise<void>
  onSkip: () => void
}) => {
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)

  const take = async (f: File | undefined) => {
    setOver(false)
    if (!f) return
    setBusy(true)
    await onFile(f)
    setBusy(false)
  }

  const add = sound ? 'Add the sound' : 'Add the picture'
  return (
    <Group
      gap={6}
      className={over ? 'drop over' : 'drop'}
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        take(e.dataTransfer.files[0])
      }}
    >
      {!sound && (
        <Button
          component="a"
          variant="light"
          color="gray"
          size="xs"
          target="_blank"
          rel="noreferrer"
          href={`https://www.google.com/search?tbm=isch&q=${encodeURIComponent(search)}`}
          leftSection={<IconSearch size={15} />}
        >
          Find one
        </Button>
      )}
      <Choose
        size="xs"
        variant="light"
        text={busy ? 'Adding…' : add}
        accept={sound ? 'audio/*' : 'image/*'}
        disabled={busy}
        onFile={take}
      />
      <Button variant="subtle" color="gray" size="xs" onClick={onSkip}>No thanks</Button>
    </Group>
  )
}
