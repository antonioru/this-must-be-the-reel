import { Button, FileButton, type ButtonProps } from '@mantine/core'
import { useRef, type ReactNode } from 'react'

/** Has the user choose a file; the same one can be chosen again. `children`: draws another button than the plain one. */
export const Choose = ({ text, accept, onFile, children, ...look }: Omit<ButtonProps, 'children'> & {
  text?: string
  accept: string
  onFile: (f: File) => void
  children?: (props: { onClick: () => void }) => ReactNode
}) => {
  const reset = useRef<() => void>(null)
  return (
    <FileButton
      accept={accept}
      resetRef={reset}
      onChange={(f) => {
        if (f) {
          onFile(f)
          reset.current?.()
        }
      }}
    >
      {children ?? (props => <Button {...look} {...props}>{text}</Button>)}
    </FileButton>
  )
}
