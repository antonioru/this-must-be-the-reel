import { Button, Card, Stack, Text, Timeline } from '@mantine/core'
import { IconCheck } from '@tabler/icons-react'
import type { ReactNode } from 'react'
import { left, STEPS, stepsOf, where } from '../jobs'
import type { Job, Kind } from '../types'
import { HowFar } from './Wizard'

/** Something that takes minutes, told step by step. `job` null: it has not been seen at work yet. `now`: what it is at,
 *  or waits for. */
export const Working = ({ kind = 'analyze', job, label, usually, now, onStop }: {
  kind?: Kind
  job: Job | null
  label: string
  usually: string
  now?: ReactNode
  onStop: () => void
}) => {
  const steps = job ? stepsOf(job) : STEPS[kind] ?? []
  const on = job?.state === 'running'
  const { step, share } = on ? where(job) : { step: 0, share: 0 }
  return (
    <Card>
      <Stack gap="md" align="start">
        <HowFar share={share} label={label} />
        {/* how long Claude takes, no count tells */}
        <Text c="dimmed">{(on && kind !== 'creative' && left(job.started!, share)) || usually}</Text>
        <Timeline active={step} bulletSize={22} lineWidth={2}>
          {steps.map((s, i) => (
            <Timeline.Item
              key={s.text}
              title={s.text}
              bullet={i < step && <IconCheck size={13} />}
              aria-current={i === step ? 'step' : undefined}
            />
          ))}
        </Timeline>
        {now}
        {on && <Button variant="light" color="gray" size="xs" onClick={onStop}>Stop</Button>}
      </Stack>
    </Card>
  )
}
