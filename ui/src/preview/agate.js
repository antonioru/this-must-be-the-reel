// ffmpeg's agate (libavfilter/af_agate.c) sample by sample, as an AudioWorklet of the page, with the slope and
// timing shared.sound_filters gives it (shared.GATE: ratio 3, attack 1, release 50): RMS detection, knee 2.82843,
// downward. It mixes the two channels first, (left + right) / 2, as the render does.
class Gate extends AudioWorkletProcessor {
  constructor() {
    super()
    this.slope = 0
    this.set({ threshold: -70, range: 0 })
    this.port.onmessage = e => this.set(e.data)
  }

  set(p) {
    const thr = 10 ** (p.threshold / 10) // RMS: the threshold squared, as the detector
    const knee = Math.sqrt(2.82843)
    this.range = 10 ** (p.range / 20)
    this.ratio = 3
    this.thres = Math.log(thr)
    this.linKneeStop = thr * knee
    this.kneeStart = Math.log(thr / knee)
    this.kneeStop = Math.log(thr * knee)
    this.att = Math.min(1, 4000 / (1 * sampleRate))
    this.rel = Math.min(1, 4000 / (50 * sampleRate))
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
      if (this.slope > 0 && this.slope < this.linKneeStop) {
        const s = Math.log(this.slope)
        let y = (s - this.thres) * this.ratio + this.thres
        if (s > this.kneeStart) { // hermite_interpolation(s, kneeStart, kneeStop, y at kneeStart, kneeStop, ratio, 1)
          const w = this.kneeStop - this.kneeStart
          const t = (s - this.kneeStart) / w
          const m0 = w * this.ratio
          const m1 = w
          const p0 = (this.kneeStart - this.thres) * this.ratio + this.thres
          const p1 = this.kneeStop
          y = (2 * p0 + m0 - 2 * p1 + m1) * t ** 3 + (-3 * p0 - 2 * m0 + 3 * p1 - m1) * t * t + m0 * t + p0
        }
        g = Math.max(this.range, Math.exp(y - s))
      }
      for (const o of output) o[i] = x * g
    }
    return true
  }
}

registerProcessor('agate', Gate)
