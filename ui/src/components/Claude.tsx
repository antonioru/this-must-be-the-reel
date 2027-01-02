import { Alert, Button, Group } from '@mantine/core'
import { IconCheck, IconCopy, IconMessageCircle } from '@tabler/icons-react'
import { useState } from 'react'

/** The page has no field to write to Claude: what its buttons do not do, the user says in the conversation. `like`: an example or two. */
export const Hint = ({ like }: { like: string[] }) => (
  <Alert role="note" icon={<IconMessageCircle />}>
    {`Want it different? Just tell Claude in the chat: ${like.map(x => `“${x}”`).join(' or ')}. `
      + 'It sees what you have open here.'}
  </Alert>
)

/** Copies the .say beside it, without their looks. The pane beside the conversation refuses navigator.clipboard, so this is the old way. It leaves them
    marked: where it is refused too, the user's own keys copy them. */
export const Copy = () => {
  const [copied, setCopied] = useState(false)
  return (
    <Button
      variant="default"
      size="xs"
      leftSection={copied ? <IconCheck size={15} /> : <IconCopy size={15} />}
      onClick={(e) => {
        const words = e.currentTarget.parentElement!.querySelector<HTMLElement>('.say')!
        words.oncopy = (c) => {
          c.clipboardData!.setData('text', words.innerText)
          c.preventDefault()
        }
        getSelection()!.selectAllChildren(words)
        setCopied(document.execCommand('copy'))
      }}
    >
      {copied ? 'Copied' : 'Copy'}
    </Button>
  )
}

/** Nobody in the conversation hears the page now: a sentence that the user writes there. */
export const Write = ({ why, say }: { why: string, say: string }) => (
  <Alert role="note" icon={<IconMessageCircle />}>
    <Group justify="space-between" gap="xs">
      <div>
        {`${why} Write this to Claude in the chat: `}
        <b className="say">{say}</b>
      </div>
      <Copy />
    </Group>
  </Alert>
)
