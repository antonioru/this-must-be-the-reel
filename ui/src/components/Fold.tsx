import { Accordion, Text } from '@mantine/core'
import { useEffect, useState, type ReactNode } from 'react'

/** What few need, behind its name. `open`: it opens by itself once there is something in it that matters. */
export const Fold = ({ title, note, open = false, children }: { title: ReactNode, note?: string, open?: boolean, children: ReactNode }) => {
  const [value, setValue] = useState<string | null>(null)

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- once: after that, the user opens and closes it
    if (open) setValue('it')
  }, [open])

  return (
    <Accordion value={value} onChange={setValue}>
      <Accordion.Item value="it">
        <Accordion.Control>
          <b>{title}</b>
          {note && <Text span display="block" size="sm" c="dimmed">{note}</Text>}
        </Accordion.Control>
        <Accordion.Panel>{children}</Accordion.Panel>
      </Accordion.Item>
    </Accordion>
  )
}
