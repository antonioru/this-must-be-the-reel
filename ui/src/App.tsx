import { Alert } from '@mantine/core'
import { useCallback, useEffect, useState, type ComponentType } from 'react'
import { api, type ApiError } from './api'
import { JobsContext, useJobs, useJobsNow } from './jobs'
import { ReelContext } from './reel'
import { firstStage, go, opens, stagePath, useRoute } from './route'
import { Creative } from './steps/creative/Creative'
import { Export } from './steps/export/Export'
import { Scenes } from './steps/scenes/Scenes'
import { Analysis } from './steps/upload/Analysis'
import { Upload } from './steps/upload/Upload'
import type { Detail, Stage } from './types'
import { Opening } from './components/Wizard'

const SCREENS: Record<Stage, ComponentType> = { analysis: Analysis, scenes: Scenes, creative: Creative, export: Export }

export const App = () => {
  const route = useRoute()
  return (
    <JobsContext value={useJobs(route.at === 'reel' ? route.slug : null)}>
      {route.at === 'reel' ? <Open key={route.slug} slug={route.slug} stage={route.stage} /> : <Upload />}
    </JobsContext>
  )
}

/** One video: what every step needs of it, then the step. One that is not open yet leads to the one that is. */
const Open = ({ slug, stage }: { slug: string, stage: Stage | null }) => {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const { running, error: offline } = useJobsNow()

  const reload = useCallback(async () => {
    try {
      setDetail(await api.project(slug))
      setError(null)
    }
    catch (e) {
      setError((e as ApiError).message)
    }
  }, [slug])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- only once the server has answered
    reload()
  }, [reload, running?.kind, running?.started]) // a job's start and its end move the steps

  const at = detail && (stage && opens(detail, stage) ? stage : firstStage(detail))

  useEffect(() => {
    if (at && at !== stage) go(stagePath(slug, at), { replace: true })
  }, [slug, stage, at])

  if (!detail || !at) return <Opening stage={stage ?? 'analysis'} error={error} onAgain={reload} />
  const Screen = SCREENS[at]
  return (
    <ReelContext value={{ slug, detail, reload }}>
      <Screen key={at} />
      {offline && <Alert className="offline" variant="filled" color="gray.9">{offline}</Alert>}
    </ReelContext>
  )
}
