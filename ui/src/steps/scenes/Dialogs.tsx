import { Button, Drawer, Group, Switch } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconPlayerPauseFilled, IconPlayerPlayFilled } from '@tabler/icons-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../../api'
import { setBlur, setGrade } from '../../preview/grade'
import type { Color, Smoothness } from '../../types'
import { Fold } from '../../components/Fold'
import { Grade } from '../../components/Grade'
import { OneOf } from '../../components/OneOf'
import { Slider } from '../../components/Slider'

type Bar<K> = { key: K, name: string, from: string, to: string, min: number, max: number }

const Sliders = <K extends string>({ bars, value, onChange }: {
  bars: Bar<K>[]
  value: Record<K, number>
  onChange: (key: K, v: number) => void
}) => (
  <>
    {bars.map(({ key, min, max, ...words }) => (
      <Slider
        key={key}
        {...words}
        min={Math.min(min, value[key])}
        max={Math.max(max, value[key])}
        step={(max - min) / 100}
        value={value[key]}
        onChange={v => onChange(key, Math.round(v * 1000) / 1000)}
      />
    ))}
  </>
)

type Common = { opened: boolean, playing: boolean, onPlay: () => void, onClose: () => void }

/** A dialog beside the video, which stays in sight and can be played: what is set here shows there. In one hand it is a sheet under it. */
const Beside = ({ title, opened, playing, onPlay, onClose, children }: Common & { title: string, children: ReactNode }) => {
  const wide = useMediaQuery('(min-width: 720px)', true, { getInitialValueInEffect: false })

  useEffect(() => { // the video goes to the top, the sheet lies under it
    if (opened && !wide) document.querySelector('.viewer')?.scrollIntoView({ block: 'start' })
  }, [opened, wide])

  return (
    <Drawer
      className="beside"
      title={title}
      opened={opened}
      onClose={onClose}
      lockScroll={false}
      {...(wide
        ? { position: 'right', size: 'calc(min(420px, 60vw - 100px))', offset: 'var(--gap)', radius: 'lg' }
        : { position: 'bottom', size: 'calc(100svh - var(--view) - 40px)' })}
    >
      {children}
      <Group justify="space-between" className="foot">
        <Button
          variant="default"
          onClick={onPlay}
          leftSection={playing ? <IconPlayerPauseFilled size={16} /> : <IconPlayerPlayFilled size={16} />}
        >
          {playing ? 'Pause' : 'Play'}
        </Button>
        <Button data-autofocus onClick={onClose}>Done</Button>
      </Group>
    </Drawer>
  )
}

// ---------- colour ----------

const COLOR: Bar<keyof Color>[] = [
  { key: 'exposure', name: 'Brightness', from: 'Darker', to: 'Brighter', min: -1, max: 1 },
  { key: 'contrast', name: 'Contrast', from: 'Softer', to: 'Stronger', min: -0.5, max: 0.5 },
  { key: 'temperature', name: 'Warmth', from: 'Cooler', to: 'Warmer', min: -0.8, max: 0.8 },
  { key: 'saturation', name: 'Colors', from: 'Paler', to: 'Richer', min: 0, max: 2 },
  { key: 'smoothing', name: 'Skin', from: 'Natural', to: 'Smooth', min: 0, max: 1 }
]

const FINE: Bar<keyof Color>[] = [
  { key: 'highlights', name: 'Bright parts', from: 'Darker', to: 'Brighter', min: -1, max: 1 },
  { key: 'shadows', name: 'Dark parts', from: 'Darker', to: 'Brighter', min: -1, max: 1 },
  { key: 'tint', name: 'Tint', from: 'Greener', to: 'Pinker', min: -1, max: 1 }
]

const FILMED: Color = { exposure: 0, contrast: 0, highlights: 0, shadows: 0, temperature: 0, tint: 0, saturation: 1, smoothing: 0 }

const looks = (house: Color): [string, Color][] => [
  ['Automatic', house],
  ['As filmed', FILMED],
  ['Warm', { ...house, exposure: 0.08, temperature: 0.55, tint: -0.1 }],
  ['Fresh', { ...house, exposure: 0.25, temperature: -0.45, shadows: 0.1 }],
  ['Vivid', { ...house, contrast: 0.2, saturation: 1.4 }],
  ['Black & white', { ...house, contrast: 0.2, saturation: 0 }]
]

/** `still`: the picture the looks are shown on. */
export const ColorDialog = ({ value, still, graded, onGraded, onChange, ...common }: Common & {
  value: Color
  still: string
  graded: boolean
  onGraded: (on: boolean) => void
  onChange: (values: Partial<Color>, step: string) => void
}) => {
  const [house, setHouse] = useState<Color | null>(null)
  const same = (a: Color) => JSON.stringify(a) === JSON.stringify(value)
  const all = house ? looks(house) : []

  useEffect(() => {
    api.colorDefault().then(setHouse, () => {})
  }, [])

  const set = (key: keyof Color, v: number) => onChange({ [key]: v }, `color ${key}`)
  return (
    <Beside title="Color" {...common}>
      <OneOf
        label="Look"
        cols={3}
        value={all.find(([, look]) => same({ ...value, ...look }))?.[0] ?? null}
        onChange={name => onChange(all.find(([n]) => n === name)![1], 'look')}
        of={all.map(([name, look], i) => ({ id: name, name, picture: <Look id={`look-${i}`} look={look} still={still} /> }))}
      />
      <Sliders bars={COLOR} value={value} onChange={set} />
      <Fold title="Fine-tune"><Sliders bars={FINE} value={value} onChange={set} /></Fold>
      <Switch label="Compare with how it was filmed" checked={!graded} onChange={e => onGraded(!e.target.checked)} />
    </Beside>
  )
}

const Look = ({ id, look, still }: { id: string, look: Color, still: string }) => {
  const grade = useRef<SVGSVGElement>(null)

  useEffect(() => {
    api.colorTables(look).then((t) => {
      if (grade.current) {
        setGrade(grade.current, t)
        setBlur(grade.current, t.blur, 90)
      }
    }, () => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `look` is a new object each time, with the same values
  }, [look.exposure, look.temperature, look.saturation])

  return (
    <>
      <img src={still} alt="" style={{ filter: `url(#${id})` }} />
      <Grade id={id} ref={grade} />
    </>
  )
}

// ---------- smoothness ----------

const SMOOTH: Bar<keyof Smoothness>[] = [
  { key: 'closeups', name: 'Close-ups', from: 'None', to: 'Strong', min: 0, max: 1.5 },
  { key: 'zooms', name: 'Slow zooms', from: 'None', to: 'Strong', min: 0, max: 2 },
  { key: 'pauses', name: 'Pauses', from: 'Shorter', to: 'Longer', min: -0.1, max: 0.5 }
]

const FEELS: [string, string, Smoothness][] = [
  ['Calm', 'Soft cuts, and the camera hardly moves', { closeups: 0.4, zooms: 0.4, pauses: 0.15 }],
  ['Balanced', 'Close-ups and zooms in moderation', { closeups: 1, zooms: 1, pauses: 0 }],
  ['Lively', 'Bold close-ups and quick pauses', { closeups: 1.4, zooms: 1.6, pauses: -0.06 }]
]

export const SmoothDialog = ({ value, onChange, ...common }: Common & {
  value: Smoothness
  onChange: (values: Partial<Smoothness>, step: string) => void
}) => (
  <Beside title="Smoothness" {...common}>
    <OneOf
      label="Feel"
      cols={3}
      value={FEELS.find(([, , feel]) => SMOOTH.every(({ key }) => feel[key] === value[key]))?.[0] ?? null}
      onChange={name => onChange(FEELS.find(([n]) => n === name)![2], 'feel')}
      of={FEELS.map(([name, text]) => ({ id: name, name, text }))}
    />
    <Sliders bars={SMOOTH} value={value} onChange={(key, v) => onChange({ [key]: v }, `smooth ${key}`)} />
  </Beside>
)
