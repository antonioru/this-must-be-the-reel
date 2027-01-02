import { Button, Card, Group, Modal, NativeSelect, Stack, Text } from '@mantine/core'
import { useEffect, useRef, useState } from 'react'
import { api, type ApiError } from '../../api'
import { failure, useJobsNow, where } from '../../jobs'
import type { Projects } from '../../types'
import { HowFar } from '../../components/Wizard'

const names = new Intl.DisplayNames(['en'], { type: 'language' })
export const called = (language: string) => names.of(language)!
/** Nobody has tried it yet with a real video of somebody who speaks it. */
const beta = (language: string) => language !== 'en'

export const remember = (language: string) => {
  try {
    localStorage.setItem('language', language)
  }
  catch { /* until the page closes */ }
}

const remembered = () => {
  try {
    return localStorage.getItem('language') ?? 'en'
  }
  catch {
    return 'en'
  }
}

/** The languages, and whether the tool that understands each is on this computer. */
export const useLanguages = (): Projects['languages'] => {
  const { running } = useJobsNow()
  const [languages, set] = useState<Projects['languages']>({})

  useEffect(() => {
    api.projects().then(p => set(p.languages), () => {})
  }, [running?.kind]) // a download can have ended

  return languages
}

export const Languages = ({ value, all, onChange }: {
  value: string
  all: Projects['languages']
  onChange: (language: string) => void
}) => (
  <NativeSelect
    label="You speak"
    value={value}
    onChange={e => onChange(e.target.value)}
    data={[...new Set(['en', value, ...Object.keys(all)])]
      .sort((a, b) => +(b === 'en') - +(a === 'en') || called(a).localeCompare(called(b)))
      .map(l => ({ value: l, label: `${called(l)}${beta(l) ? ' (beta)' : ''}` }))}
  />
)

/** `language` null: nothing is asked. */
export const Download = ({ language, onYes, onNo }: { language: string | null, onYes: () => void, onNo: () => void }) => (
  <Modal opened={!!language} onClose={onNo} title={language && `${called(language)} needs a download`}>
    {language && (
      <>
        <Text>
          {`To understand ${called(language)}, the app downloads 0.7 GB, once. `}
          The same download is for all the languages in the list, except English.
        </Text>
        <Group justify="space-between" mt="lg">
          <Button variant="default" data-autofocus onClick={onNo}>Cancel</Button>
          <Button onClick={onYes}>Download</Button>
        </Group>
      </>
    )}
  </Modal>
)

/** What is spoken in the new video: English, or what was chosen last. A language whose tool is not on this computer yet is chosen once
 *  its download is agreed to. */
export const useLanguage = (onError: (text: string) => void) => {
  const { running, job, refresh } = useJobsNow()
  const getting = running?.kind === 'models' && job?.options.language !== 'en' ? job : null
  const was = useRef(false)
  const all = useLanguages()
  const [language, setLanguage] = useState(remembered)
  const [asking, setAsking] = useState<string | null>(null)

  const set = (l: string) => {
    setAsking(null)
    setLanguage(l)
    remember(l)
  }

  useEffect(() => { // a download that failed is told here, while no video is open that needs it
    if (was.current && !running) {
      api.models().then((j) => {
        if (j.state === 'failed') onError(failure(j))
      }, () => {})
    }
    was.current = running?.kind === 'models'
  }, [running, onError])

  return {
    language,
    here: !!all[language],
    agreed: language === 'en' || !!all[language] || !!getting,
    list: (
      <Card>
        <Languages value={language} all={all} onChange={l => (l === 'en' || all[l] || getting ? set(l) : setAsking(l))} />
        {getting
          ? (
              <Stack gap="xs" mt="sm" align="start">
                <HowFar share={where(getting).share} label="Downloading" />
                <Text size="sm" c="dimmed">
                  {`Downloading what understands ${called(language)}, ${Math.round(where(getting).share * 100)}%. You can go on meanwhile.`}
                </Text>
                <Button
                  variant="light"
                  color="gray"
                  size="xs"
                  onClick={() => api.stopModels().then(refresh, e => onError(e.message))}
                >
                  Stop
                </Button>
              </Stack>
            )
          : beta(language) && (
            <Text size="sm" c="dimmed" mt="xs">
              {`Nobody has tried ${called(language)} with a real video yet, so look over the captions before you post.`}
            </Text>
          )}
        <Download
          language={asking}
          onNo={() => setAsking(null)}
          onYes={() => {
            const l = asking!
            set(l)
            api.startModels(l).then(refresh, (e: ApiError) => {
              if (e.code !== 'busy') onError(e.message)
            })
          }}
        />
      </Card>
    )
  }
}
