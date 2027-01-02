import type { Crop, PlannedShot } from '../types'

/** The crop of a shot at `t` seconds of the recording, as shared.zoom_at: a static crop, or an ease-in zoom from crop to crop_end. */
export const cropAt = (p: Pick<PlannedShot, 'start' | 'end' | 'crop' | 'crop_end' | 'zoom_from'>, t: number): Crop => {
  if (!p.crop_end) return p.crop
  const t0 = p.zoom_from ?? p.start
  const u = Math.min(1, Math.max(0, (t - t0) / Math.max(1e-6, p.end - t0))) ** 2
  const a = p.crop
  const b = p.crop_end
  return { zoom: 1 / (1 / a.zoom + (1 / b.zoom - 1 / a.zoom) * u), x: a.x + (b.x - a.x) * u, y: a.y + (b.y - a.y) * u }
}
