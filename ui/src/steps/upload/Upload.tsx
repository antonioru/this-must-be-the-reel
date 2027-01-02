import { Button, Card, Group, Stack, Text, Textarea, ThemeIcon, Title, UnstyledButton } from '@mantine/core'
import { IconCheck, IconCloudUpload, IconFileText, IconMovie } from '@tabler/icons-react'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { api, type ApiError, at } from '../../api'
import { follow, go, stagePath } from '../../route'
import { Download, useLanguage } from './Language'
import { decode, isScript, stands } from './start'
import type { Card as Mine, NewProject, RecordingCheck } from '../../types'
import { Choose } from '../../components/Choose'
import { bytes, minutes } from '../../components/format'
import { Frame, noFrame } from '../../components/Frame'
import { HowFar, Notice, Wizard } from '../../components/Wizard'

type Video = { file: File, sent: number, check: RecordingCheck | null, error: string | null, stop: () => void }

/** Step 1, a new video: it is uploaded as soon as it is chosen. */
export const Upload = () => {
  const [video, setVideo] = useState<Video | null>(null)
  const [script, setScript] = useState<NonNullable<NewProject['script']> | null>(null)
  const [pasting, setPasting] = useState(false)
  const [over, setOver] = useState(false)
  const [wanted, setWanted] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [mine, setMine] = useState<Mine[]>([])

  useEffect(() => {
    api.projects().then(p => setMine(p.projects), e => setError(e.message))
  }, [])

  const { language, here, agreed, list } = useLanguage(setError)
  const [asking, setAsking] = useState(false)

  const takeVideo = (file: File) => {
    video?.stop()
    setError(null)
    setWanted(false)
    const { done, stop } = api.upload(file, sent => setVideo(v => (v?.file === file ? { ...v, sent } : v)))
    setVideo({ file, sent: 0, check: null, error: null, stop })
    done.then(
      check => setVideo(v => (v?.file === file
        ? { ...v, sent: 1, check, error: check.ok ? null : check.problems.map(p => p.text).join(' ') }
        : v)),
      (e: ApiError) => setVideo(v => (v?.file === file ? { ...v, error: e.message } : v))
    )
  }

  const takeScript = async (f: File) => {
    if (!isScript(f.name)) return setError(`${f.name} is not a text file. Save it as plain text (.txt), or paste the words.`)
    setError(null)
    setPasting(false)
    setScript({ name: f.name, text: decode(await f.arrayBuffer()) })
  }

  const take = (files: Iterable<File>) => {
    for (const f of files) {
      if (f.type.startsWith('video/') || /\.(mov|mp4|m4v|mkv)$/i.test(f.name)) takeVideo(f)
      else takeScript(f)
    }
  }

  const drop = {
    onDragOver: (e: DragEvent) => {
      e.preventDefault()
      setOver(true)
    },
    onDragLeave: () => setOver(false),
    onDrop: (e: DragEvent) => {
      e.preventDefault()
      setOver(false)
      take(e.dataTransfer.files)
    }
  }

  const ready = video?.check?.ok ? video.check : null
  const starting = useRef(false)

  useEffect(() => { // asked for while it was still on its way
    if (!wanted || !ready || starting.current) return
    const begin = async () => {
      if (!ready.models || !here) {
        await api.startModels(language).catch((e: ApiError) => {
          if (e.code !== 'busy') throw e // else this video waits for its turn
        })
      }
      const name = video!.file.name.replace(/\.\w+$/, '').trim().slice(0, 80)
      const { slug } = await api.newProject({
        video: ready.path,
        ...(name && { name }),
        ...(script?.text.trim() ? { script } : {}),
        language
      })
      go(stagePath(slug, 'analysis'))
    }
    starting.current = true
    begin().catch((e: ApiError) => {
      starting.current = false
      setWanted(false)
      setError(e.message)
    })
  }, [wanted, ready, here, language, video, script])

  /** How far the video is, under its name. */
  const progress = ({ error, sent, file }: Video) => {
    if (error) return <Text c="red.9" role="alert">{error}</Text>
    if (ready) return (
      <span className="good">
        <IconCheck size={18} />
        {`Ready. ${ready.duration_s ? `${minutes(ready.duration_s)} long` : ''}`}
      </span>
    )
    return (
      <>
        <HowFar share={sent} label="Uploading" />
        <Text size="sm" c="dimmed">
          {sent < 1 ? `Uploading, ${Math.round(sent * 100)}% of ${bytes(file.size)}. Keep this page open.` : 'Checking it…'}
        </Text>
      </>
    )
  }

  const waits = ready ? 'Starting…' : 'Starts after the upload…'
  const transcript = script
    ? (
        <span className="good">
          <IconCheck size={18} />
          {script.name}
        </span>
      )
    : <Text c="dimmed">If you read from a text, add it: the captions will spell everything the way it does.</Text>

  return (
    <Wizard
      stage="analysis"
      {...drop}
      data-over={over || undefined}
      notice={error && <Notice text={error} onClose={() => setError(null)} />}
      title="Drop in your talking head video"
      about={'Made for one thing: you, talking to a camera. Stumble, start again, and upload it all: '
        + 'I find the good bits, cut the pauses and write the captions.'}
      preview={video
        ? (
            <Frame picture={<Still key={video.file.name + video.file.size} file={video.file} />}>
              <Stack gap="xs" className="file">
                <Title order={2}>{video.file.name}</Title>
                {progress(video)}
                <Choose text="Choose another" variant="light" color="gray" size="xs" accept={VIDEO} onFile={f => take([f])} />
              </Stack>
            </Frame>
          )
        : (
            <Frame
              picture={(
                <Choose accept={VIDEO} onFile={f => take([f])}>
                  {props => (
                    <UnstyledButton className="dropzone" {...props}>
                      <ThemeIcon variant="light" size={56} radius="xl"><IconCloudUpload size={28} /></ThemeIcon>
                      <b>Drop your video here</b>
                      <Button component="span" tabIndex={-1}>Choose a video</Button>
                      <Text span size="sm" c="dimmed">MOV or MP4, straight from your phone or camera</Text>
                    </UnstyledButton>
                  )}
                </Choose>
              )}
            />
          )}
      next={(
        <Button
          size="md"
          disabled={!video || !!video.error || wanted}
          onClick={() => (agreed ? setWanted(true) : setAsking(true))}
        >
          {wanted ? waits : 'Analyze scenes'}
        </Button>
      )}
      below={mine.length > 0 && (
        <>
          <Title order={2}>Your videos</Title>
          <ul className="reels">
            {mine.map(c => (
              <li key={c.slug}>
                <Card component="a" padding="xs" href={`/p/${c.slug}`} onClick={follow}>
                  <img src={at(c.slug, 'thumb.jpg')} alt="" onError={noFrame} />
                  <b>{c.name}</b>
                  <Text span size="sm" c="dimmed">{stands(c)}</Text>
                </Card>
              </li>
            ))}
          </ul>
        </>
      )}
    >
      <Card>
        <Group wrap="nowrap" align="start">
          <ThemeIcon variant="light" size={40} radius="xl"><IconFileText size={20} /></ThemeIcon>
          <Stack gap="xs" flex={1} align="start">
            <Title order={2}>
              {'Transcript '}
              <small>optional</small>
            </Title>
            {pasting
              ? (
                  <Textarea
                    w="100%"
                    rows={5}
                    autoFocus
                    value={script?.text ?? ''}
                    placeholder="Paste what you say in the video"
                    aria-label="Transcript"
                    onChange={e => setScript({ name: 'pasted.md', text: e.target.value })}
                  />
                )
              : transcript}
            <Group gap="xs">
              <Choose
                text={script && !pasting ? 'Choose another' : 'Choose a file'}
                variant="light"
                size="xs"
                accept=".md,.markdown,.txt,.srt,.vtt"
                onFile={f => take([f])}
              />
              {!pasting
                ? (
                    <Button
                      variant="light"
                      size="xs"
                      onClick={() => {
                        setPasting(true)
                        setScript(null)
                      }}
                    >
                      Paste it
                    </Button>
                  )
                : (
                    <Button
                      variant="light"
                      color="gray"
                      size="xs"
                      onClick={() => {
                        setPasting(false)
                        setScript(null)
                      }}
                    >
                      Without it
                    </Button>
                  )}
            </Group>
          </Stack>
        </Group>
      </Card>
      {list}
      <Download
        language={asking ? language : null}
        onNo={() => setAsking(false)}
        onYes={() => {
          setAsking(false)
          setWanted(true)
        }}
      />
    </Wizard>
  )
}

const VIDEO = 'video/*,.mov,.mkv'

/** The chosen video's own picture; a browser that cannot play it shows a sign. */
const Still = ({ file }: { file: File }) => {
  const [src, setSrc] = useState<string | null>(null)

  useEffect(() => {
    const url = URL.createObjectURL(file)
    // eslint-disable-next-line react-hooks/set-state-in-effect -- made here, as it has to be given back
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  return src
    ? <video src={`${src}#t=1`} muted playsInline preload="metadata" onError={() => setSrc(null)} />
    : <IconMovie size={48} />
}
