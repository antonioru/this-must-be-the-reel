import { expect, test, vi } from 'vitest'
import { Player, type Clip } from './player'

/** As much of a <video> as the player uses. A seek takes a moment, as in the browser. */
class Video {
  style = {}
  classList = { toggle() {} }
  readyState = 4
  seeking = false
  playbackRate = 1
  private at = 0
  private heard: (() => void)[] = []
  get currentTime() { return this.at }
  set currentTime(t) {
    this.at = t
    setTimeout(() => this.heard.splice(0).forEach(f => f()))
  }

  addEventListener(_: string, f: () => void) { this.heard.push(f) }
  async play() {}
  pause() {}
}

test('a speed that is set while the video is still on its way to the spot is the one it starts with', async () => {
  vi.stubGlobal('requestAnimationFrame', () => 0)
  vi.stubGlobal('cancelAnimationFrame', () => {})
  const clips = (speed: number): Clip[] => [{
    scene: 'a',
    take: '1',
    start: 3,
    end: 9,
    speed,
    words: [],
    shots: [{ start: 3, end: 9, crop: { zoom: 1, x: 0.5, y: 0.5 } }]
  } as unknown as Clip]
  const front = new Video()
  const player = new Player([front, new Video()] as unknown as ConstructorParameters<typeof Player>[0], [1, 1], {
    paint() {},
    prime: async () => {},
    fail: (text) => {
      throw new Error(text)
    }
  })
  const starts = player.start(clips(1.2), 0, 'edit')
  player.update(clips(1.05))
  await starts
  expect(front.currentTime).toBe(3)
  expect(front.playbackRate).toBe(1.05)
})
