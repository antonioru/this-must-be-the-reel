import type { Ref } from 'react'

const Funcs = () => (
  <>
    <feFuncR type="table" />
    <feFuncG type="table" />
    <feFuncB type="table" />
  </>
)

/** The look as shared/ computes it and the renderer applies it (preview/grade.ts sets it). First the skin smoothing
 *  (shared.skin_tables): the frame's detail over and under its blur, each taken away as the table says where the mask (the blur's
 *  redness) finds skin; every step stays opaque, as feComposite's arithmetic needs. Then the colour correction
 *  (shared.color_tables): a curve per channel, then a matrix. */
export const Grade = ({ ref, id = 'grade' }: { ref: Ref<SVGSVGElement>, id?: string }) => (
  <svg ref={ref} width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true">
    <filter id={id} colorInterpolationFilters="sRGB" x="0" y="0" width="1" height="1">
      <feGaussianBlur in="SourceGraphic" stdDeviation="0" result="blur" />
      {/* opaque again: at the frame's edges the blur takes in the transparency around it, which the arithmetic below would
          spread as a bright fringe, so the frame shows through it. (A matrix that sets the alpha to 1 turns a video black in Chromium.) */}
      <feMerge result="low">
        <feMergeNode in="SourceGraphic" />
        <feMergeNode in="blur" />
      </feMerge>
      <feColorMatrix className="skin" in="low" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1" result="skin" />
      <feComposite in="low" in2="SourceGraphic" operator="arithmetic" k2="1" k3="-1" k4="1" result="over" />
      {/* 1 - detail over the blur */}
      <feComposite in="SourceGraphic" in2="low" operator="arithmetic" k2="1" k3="-1" k4="1" result="under" />
      {/* 1 - detail under it */}
      <feComponentTransfer className="removal" in="over" result="over-t"><Funcs /></feComponentTransfer>
      <feComponentTransfer className="removal" in="under" result="under-t"><Funcs /></feComponentTransfer>
      <feComposite in="skin" in2="over-t" operator="arithmetic" k1="1" k2="-1" k4="1" result="over-m" />
      {/* 1 - skin x removal */}
      <feComposite in="skin" in2="under-t" operator="arithmetic" k1="1" k2="-1" k4="1" result="under-m" />
      <feComposite in="SourceGraphic" in2="over-m" operator="arithmetic" k2="1" k3="1" k4="-1" result="smooth" />
      <feComposite in="smooth" in2="under-m" operator="arithmetic" k2="1" k3="-1" k4="1" />
      <feComponentTransfer className="curves"><Funcs /></feComponentTransfer>
      <feColorMatrix className="matrix" type="matrix" />
    </filter>
  </svg>
)
