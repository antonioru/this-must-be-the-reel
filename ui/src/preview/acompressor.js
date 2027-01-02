// ffmpeg's acompressor (libavfilter/af_sidechaincompress.c) sample by sample, as an AudioWorklet of the page:
// RMS detection, knee 2.82843 (9 dB), makeup 1. It mixes the two channels first, (left + right) / 2, as the render does.
class Compressor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.slope = 0
    this.set({ threshold: -30, ratio: 1, attack: 20, release: 250 })
    this.port.onmessage = e => this.set(e.data)
  }

  set(p) {
    const thr = 10 ** (p.threshold / 20)
    const knee = 2.82843
    const start = thr / Math.sqrt(knee)
    const stop = thr * Math.sqrt(knee)
    this.ratio = p.ratio
    this.thres = Math.log(thr)
    this.adjStart = start * start
    this.kneeStart = Math.log(start)
    this.kneeStop = Math.log(stop)
    this.compStop = (this.kneeStop - this.thres) / p.ratio + this.thres
    this.att = Math.min(1, 4000 / (p.attack * sampleRate))
    this.rel = Math.min(1, 4000 / (p.release * sampleRate))
  }

  process([input], [output]) {
    const l = input[0]
    const r = input[1] || l
    if (!l) return true
    for (let i = 0; i < l.length; i++) {
      const x = (l[i] + r[i]) / 2
      const det = x * x
      this.slope += (det - this.slope) * (det > this.slope ? this.att : this.rel)
      let g = 1
      if (this.slope > 0 && this.slope > this.adjStart) {
        const s = Math.log(this.slope) * 0.5
        let y = (s - this.thres) / this.ratio + this.thres
        if (s < this.kneeStop) { // hermite_interpolation(s, kneeStart, kneeStop, kneeStart, compStop, 1, 1 / ratio)
          const w = this.kneeStop - this.kneeStart
          const t = (s - this.kneeStart) / w
          const m0 = w
          const m1 = w / this.ratio
          const p0 = this.kneeStart
          const p1 = this.compStop
          y = (2 * p0 + m0 - 2 * p1 + m1) * t ** 3 + (-3 * p0 - 2 * m0 + 3 * p1 - m1) * t * t + m0 * t + p0
        }
        g = Math.exp(y - s)
      }
      for (const o of output) o[i] = x * g
    }
    return true
  }
}

registerProcessor('acompressor', Compressor)
