import { Radio, SimpleGrid, type SimpleGridProps } from '@mantine/core'
import { useId, type ReactNode } from 'react'

/** One of a few, each a card: what it looks like, its name and, where that helps, a word about it. `value` null: none of them. */
export function OneOf<T extends string>({ label, value, of, onChange, cols }: {
  label: string
  value: T | null
  of: {
    id: T
    name: string
    text?: string
    picture?: ReactNode
  }[]
  onChange: (id: T) => void
  cols: SimpleGridProps['cols']
}) {
  return (
    <Radio.Group label={label} labelProps={{ mb: 6 }} value={value} onChange={v => onChange(v as T)} name={useId()}>
      <SimpleGrid className="picks" cols={cols} spacing="xs">
        {of.map(({ id, name, text, picture }) => (
          <Radio.Card key={id} value={id} radius="lg">
            {picture}
            <b>{name}</b>
            {text && <span>{text}</span>}
          </Radio.Card>
        ))}
      </SimpleGrid>
    </Radio.Group>
  )
}
