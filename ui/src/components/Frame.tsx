import { Button } from '@mantine/core'
import { IconLayoutGrid } from '@tabler/icons-react'
import { useContext, type ReactNode } from 'react'
import { at } from '../api'
import { ReelContext } from '../reel'
import { follow } from '../route'

/** For an <img> that is not there: nothing, not the browser's broken picture. */
export const noFrame = (e: { currentTarget: HTMLImageElement }) => {
  e.currentTarget.src = 'data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAA='
}

/** The preview's place while nothing plays yet: the same card, with a picture of the video in it, or the field to drop it on. `children` stand under it. */
export const Frame = ({ picture, children }: { picture: ReactNode, children?: ReactNode }) => (
  <section className="viewer still" aria-label="Your video">
    <div className="screen">
      <div className="phone">{picture}</div>
      <Under />
    </div>
    {children}
  </section>
)

/** The video as it was filmed. */
export const Thumb = ({ slug }: { slug: string }) => <Frame picture={<img src={at(slug, 'thumb.jpg')} alt="" onError={noFrame} />} />

/** The line right under the video, at the same place in every step: the way to the other videos, and `children`, the player's time. */
export const Under = ({ children }: { children?: ReactNode }) => {
  const detail = useContext(ReelContext)?.detail // none: the page that has them all
  return (detail || children) && (
    <p className="time">
      {detail && (
        <Button
          className="mine"
          component="a"
          href="/"
          onClick={follow}
          title={detail.name}
          variant="subtle"
          size="compact-sm"
          leftSection={<IconLayoutGrid size={16} />}
        >
          Your videos
        </Button>
      )}
      {children}
    </p>
  )
}
