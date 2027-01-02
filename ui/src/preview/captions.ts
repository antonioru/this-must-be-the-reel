// The captions, as the render puts them on the reel: the engine's timeline.placed and captions.pages, ported, and
// Painter's look (captions.py). tests/server/test_preview.py runs the port in node as it is
// (so: types only, nothing that needs building) and checks it and these numbers against the engine's.
export const CAPTION = {
  // pages
  words: 3,
  chars: 16,
  gap: 0.35,
  page: 2.2,
  lead: 0.05,
  bridge: 0.6,
  tail: 0.04,
  min: 0.35,
  // Painter
  cap: 29 / 1280,
  baseline: 920 / 1280,
  outline: 5 / 720,
  capEm: 0.705,
  grow: 1.25,
  wide: 0.5,
  anim: 0.15,
  slide: 8 / 1280
}

/** What a page is made from: a clip that plays, with the words of its take. */
export type Spoken = { scene: string, start: number, end: number, speed: number, words: { text: string, start: number, end: number }[] }
export type Page = { text: string, start: number, end: number }

/** the clips that play, in order ({scene, start, end, speed, words}): the pages, in seconds of them */
export const captionPages = (clips: Spoken[]): Page[] => {
  const r3 = (x: number) => Math.round(x * 1000) / 1000
  const spans: Record<string, [number, number, number, number][]> = {}
  const scenes: [string, Spoken['words']][] = []
  let t = 0
  for (const c of clips) { // per scene, each of its clips: [source start, end, when it plays, speed]
    if (!spans[c.scene]) {
      spans[c.scene] = []
      scenes.push([c.scene, c.words])
    }
    const before = spans[c.scene].at(-1)
    if (before && Math.abs(before[1] - c.start) < 1e-3) before[1] = c.end // two that touch are one (timeline.clips)
    else spans[c.scene].push([c.start, c.end, t, c.speed])
    t += (c.end - c.start) / c.speed
  }
  const placed: [string, number, number, string][] = [] // timeline.placed: each word through the clip of its scene that plays its start
  for (const [scene, words] of scenes) {
    for (const w of words) {
      const sp = spans[scene]
      const c = sp.find(([a, b]) => a - 0.02 <= w.start && w.start < b) ?? sp.find(([a]) => 0 < a - w.start && a - w.start <= 0.4)
      if (!c) continue
      const [a, b, o, v] = c
      const [st, en] = [w.start, w.end].map(x => o + (Math.min(Math.max(x, a), b) - a) / v)
      placed.push([w.text, r3(st), r3(Math.max(en, st + 0.05)), scene])
    }
  }
  const groups: (typeof placed)[] = []
  const sentence = /[.!?]["')\]\u201d\u2019\u201c\u00bb\u00ab]*$/
  const clause = /[,;:\u2014\u2013]["')\]\u201d\u2019\u201c\u00bb\u00ab]*$/
  for (const w of placed) { // captions.pages
    const g = groups.at(-1)
    const p = g?.at(-1)
    const full = !g || !p
      || g.length >= CAPTION.words
      || [...g, w].map(x => x[0]).join(' ').length > CAPTION.chars
      || sentence.test(p[0])
      || (clause.test(p[0]) && g.length >= 2)
      || w[1] - p[2] > CAPTION.gap
      || w[2] - g[0][1] > CAPTION.page
      || w[3] !== p[3]
    if (full) groups.push([w])
    else g.push(w)
  }
  const out: Page[] = []
  groups.forEach((g, k) => {
    const start = Math.max(g[0][1] - CAPTION.lead, out.length ? out.at(-1)!.end : 0)
    const last = g.at(-1)![2]
    const next = k + 1 < groups.length ? groups[k + 1][0][1] - CAPTION.lead : null
    const end = next !== null && next - last < CAPTION.bridge ? next : last + CAPTION.tail
    out.push({ text: g.map(x => x[0]).join(' '), start: r3(start), end: r3(Math.max(end, start + CAPTION.min)) })
  })
  return out
}

/** Draws the page on screen `at` seconds into what plays, as captions.Painter draws it on a reel of W by H. */
export const drawCaption = (el: SVGTextElement, pages: Page[], at: number, [W, H]: [number, number]): void => {
  const p = pages.find(p => p.start <= at && at < p.end)
  if ((p?.text ?? '') !== el.textContent) {
    el.textContent = p?.text ?? ''
    const size = (k: number) => { // k times the references' size, the outline with it
      el.setAttribute('font-size', String(k * CAPTION.cap * H / CAPTION.capEm))
      el.setAttribute('stroke-width', String(2 * k * CAPTION.outline * W))
    }
    size(1)
    const w = el.getComputedTextLength() + 2 * CAPTION.outline * W // with its outline
    // a short page larger, up to GROW, until WIDE of the frame; one too wide for the frame smaller
    if (p) size(Math.min(CAPTION.grow, Math.max(1, CAPTION.wide * W / w), 0.9 * W / w))
  }
  if (!p) return
  const u = Math.min(1, Math.max(0, (at - p.start) / CAPTION.anim))
  const e = 1 - (1 - u) ** 3 // fades and slides up in
  el.setAttribute('opacity', String(e))
  el.setAttribute('transform', `translate(0 ${Math.round((1 - e) * CAPTION.slide * H)})`)
}
