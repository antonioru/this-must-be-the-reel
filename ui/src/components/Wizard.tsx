import { Alert, Button, Card, Group, Loader, Progress, Stepper, Text, Title } from '@mantine/core'
import { IconAlertCircle, IconCheck, IconDownload, IconMovie, IconUpload, IconWand, type Icon } from '@tabler/icons-react'
import type { ComponentProps, ReactNode } from 'react'
import logo from '../art/logo.svg'
import { follow, go, opens, stagePath, STAGES } from '../route'
import type { Detail, Stage } from '../types'

/** What each step is called, and its sign. */
const STEPS: Record<Stage, [name: string, sign: Icon]> = {
  analysis: ['Upload', IconUpload],
  scenes: ['Scenes', IconMovie],
  creative: ['Creative', IconWand],
  export: ['Export', IconDownload]
}

/** The frame around every step, the same for each: the steps on top, the preview on the left, and beside it what there is to do (`title`, `about`)
 *  and its controls. `below` has the whole width. `back` and `next` are the footer's, a phone's bottom bar, with the `status` between them; a step
 *  without both has none. */
export const Wizard = ({ stage, detail, title, about, preview, below, notice, back, status, next, busy, children, ...rest }: {
  stage: Stage
  detail?: Detail
  title?: ReactNode
  about?: ReactNode
  preview?: ReactNode
  below?: ReactNode
  notice?: ReactNode
  back?: ReactNode
  status?: ReactNode
  next?: ReactNode
  busy?: boolean
  children?: ReactNode
} & Omit<ComponentProps<'div'>, 'title'>) => {
  const here = STAGES.indexOf(stage)
  return (
    <div className="wizard" {...rest}>
      <header>
        <div className="wide">
          <Card className="bar" padding="sm">
            <a className="brand" href="/" onClick={follow}><img src={logo} alt="This must be the reel" /></a>
            <nav aria-label="Steps">
              <Stepper
                className="steps"
                active={here}
                onStepClick={i => go(stagePath(detail!.slug, STAGES[i]))}
                wrap={false}
              >
                {STAGES.map((s, i) => {
                  const [name, Sign] = STEPS[s]
                  const now = s === stage
                  const can = !now && !!detail && opens(detail, s)
                  const done = can && detail.stages[s] === 'done' // those before it are done all the same
                  return (
                    <Stepper.Step
                      key={s}
                      className={done ? 'done' : ''}
                      label={(
                        <>
                          {now && <small>{`Step ${i + 1} of ${STAGES.length}`}</small>}
                          {name}
                        </>
                      )}
                      icon={done ? <IconCheck /> : <Sign />}
                      progressIcon={<Sign />}
                      completedIcon={<IconCheck />}
                      loading={detail?.stages[s] === 'running'}
                      allowStepSelect={can}
                      disabled={!can && !now}
                      aria-current={now ? 'step' : undefined}
                      aria-label={now ? undefined : name /* in one hand only its sign shows */}
                    />
                  )
                })}
              </Stepper>
            </nav>
          </Card>
        </div>
      </header>
      {notice && <div className="notices wide">{notice}</div>}
      <main className="wide" inert={busy}>
        {title && (
          <div className="head">
            <Title order={1}>{title}</Title>
            {about && <Text c="dimmed">{about}</Text>}
          </div>
        )}
        {preview}
        <div className="controls">{children}</div>
        {below && <section className="below">{below}</section>}
      </main>
      {(back || next) && (
        <footer>
          <div className="wide">
            {back ?? <span />}
            <Text role="status" size="sm" c="dimmed">{status}</Text>
            {next}
          </div>
        </footer>
      )}
    </div>
  )
}

/** Something that went wrong, with what to do about it. */
export const Notice = ({ text, onClose, children }: { text: string, onClose?: () => void, children?: ReactNode }) => (
  <Alert color="red" icon={<IconAlertCircle />} withCloseButton={!!onClose} closeButtonLabel="Close" onClose={onClose}>
    <Group justify="space-between" gap="xs">
      <span>{text}</span>
      {children}
    </Group>
  </Alert>
)

/** What a step says went wrong. That the video's file is gone comes first, and stays. */
export const wrongIn = ({ problem }: Detail, error: string | null, onClose: () => void) =>
  problem ? <Notice text={problem} /> : error && <Notice text={error} onClose={onClose} />

/** A step that is not open yet. What went wrong stays there until it is tried again: nothing else would say why the step does not open. */
export const Opening = ({ error, onAgain, children = 'Opening…', ...step }: {
  stage: Stage
  detail?: Detail
  back?: ReactNode
  error: string | null
  onAgain: () => void
  children?: string
}) => (
  <Wizard
    {...step}
    notice={error && (
      <Notice text={error}>
        <Button variant="default" size="xs" onClick={onAgain}>Try again</Button>
      </Notice>
    )}
  >
    {!error && (
      <Text className="opening" c="dimmed">
        <Loader size="xs" />
        {children}
      </Text>
    )}
  </Wizard>
)

/** How far something is that takes a while: `share` 0 to 1. */
export const HowFar = ({ share, label }: { share: number, label: string }) => (
  <Progress w="100%" value={Math.max(3, Math.round(share * 100))} aria-label={label} transitionDuration={800} />
)
