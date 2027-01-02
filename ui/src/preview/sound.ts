import type { Sound, SoundLevel } from '../types'

/** The render's filters in the browser, at its 48 kHz: BiquadFilterNodes (the RBJ cookbook filters, as ffmpeg's), the ports of
 *  agate and acompressor, then the gain to the reel's loudness; off: the recording, as loud. */
export class SoundPreview {
  private ac: AudioContext | null = null
  private nodes: ReturnType<typeof wire> | null = null
  private gains: SoundLevel = { on: 0, off: 0 }
  private on = true
  private sound: Sound
  constructor(sound: Sound) { this.sound = sound }

  /** Once, after a click. Throws when the browser can't: the videos then play the recording's own sound. */
  async start(vids: HTMLVideoElement[]): Promise<void> {
    if (this.ac) return
    const ac = this.ac = new AudioContext({ sampleRate: 48000 })
    await Promise.all([
      ac.audioWorklet.addModule(new URL('./agate.js', import.meta.url)),
      ac.audioWorklet.addModule(new URL('./acompressor.js', import.meta.url))
    ])
    this.nodes = wire(ac)
    this.hear()
    vids.forEach((v) => {
      const s = ac.createMediaElementSource(v)
      s.connect(this.nodes!.hp)
      s.connect(this.nodes!.off)
    })
  }

  set(how: { sound?: Sound, gains?: SoundLevel, on?: boolean }): void {
    this.sound = how.sound ?? this.sound
    this.gains = how.gains ?? this.gains
    this.on = how.on ?? this.on
    this.hear()
  }

  private hear(): void { // the graph, set to the sound
    // ponytail: no limiter, unlike the render: at the proposal voice.wav peaks at -2.9 dBFS; a limiter worklet if boosts clip
    const n = this.nodes
    const u = this.sound
    if (!n) return
    n.hp.frequency.value = u.highpass
    n.low.frequency.value = u.low_freq
    n.low.gain.value = u.low_gain
    n.mid.frequency.value = u.mid_freq
    n.mid.gain.value = u.mid_gain
    n.mid.Q.value = u.mid_q
    n.high.frequency.value = u.high_freq
    n.high.gain.value = u.high_gain
    n.gate.port.postMessage({ threshold: u.gate_threshold, range: u.gate_range })
    n.comp.port.postMessage({ threshold: u.threshold, ratio: u.ratio, attack: u.attack, release: u.release })
    n.on.gain.value = this.on ? 10 ** (this.gains.on / 20) : 0
    n.off.gain.value = this.on ? 0 : 10 ** (this.gains.off / 20)
  }

  // ---------- the sound effects, made by the engine as they are heard ----------

  private files = new Map<string, AudioBuffer | null>() // null: on its way
  private sounding = new Map<string, AudioBufferSourceNode>()

  /** Plays a file from `into` seconds on, unless it already plays: call it on every frame. The first call only fetches it. */
  effect(url: string, into: number): void {
    const ac = this.ac
    const file = this.files.get(url)
    if (!ac || this.sounding.has(url)) return
    if (file === undefined) {
      this.files.set(url, null)
      fetch(url)
        .then(r => r.arrayBuffer())
        .then(d => ac.decodeAudioData(d))
        .then((b) => {
          this.files.set(url, b)
        })
        .catch(e => console.error(url, e))
    }
    if (!file || into >= file.duration) return
    const n = new AudioBufferSourceNode(ac, { buffer: file })
    n.connect(ac.destination)
    n.start(0, into)
    this.sounding.set(url, n)
  }

  /** Stops the files that are not in `but`. */
  quiet(but: Set<string> = new Set()): void {
    for (const [url, n] of this.sounding) {
      if (!but.has(url)) {
        n.stop()
        this.sounding.delete(url)
      }
    }
  }

  close(): void { this.ac?.close() }
}

const wire = (ac: AudioContext) => {
  const bq = (type: BiquadFilterType, o: BiquadFilterOptions = {}) => new BiquadFilterNode(ac, { type, ...o })
  const n = {
    hp: bq('highpass', { Q: 20 * Math.log10(0.7071) }), // a high-pass's Q in dB
    low: bq('lowshelf'),
    mid: bq('peaking'),
    high: bq('highshelf'),
    gate: new AudioWorkletNode(ac, 'agate', { outputChannelCount: [2] }),
    comp: new AudioWorkletNode(ac, 'acompressor', { outputChannelCount: [2] }),
    on: new GainNode(ac),
    off: new GainNode(ac)
  }
  n.hp.connect(n.low).connect(n.mid).connect(n.high).connect(n.gate).connect(n.comp).connect(n.on).connect(ac.destination)
  n.off.connect(ac.destination)
  return n
}
