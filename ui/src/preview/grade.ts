import type { ColorTables } from "../types";

/** Sets the SVG filter (components/Grade.tsx) to what the server computes for a look (shared.skin_tables,
 *  color_tables). */
export function setGrade(svg: SVGSVGElement, t: ColorTables): void {
  const removal = t.removal.map(v => 1 - v).reverse().join(" "); // from 1 - a detail to 1 - what goes of it
  svg.querySelectorAll(".removal > *").forEach(f => f.setAttribute("tableValues", removal));
  const row = `${t.mask.slice(0, 3).join(" ")} 0 ${t.mask[3]}`; // the skin mask, the same in R, G and B
  svg.querySelector(".skin")!.setAttribute("values", `${row} ${row} ${row} 0 0 0 0 1`); // opaque, as the arithmetic needs
  svg.querySelectorAll(".curves > *").forEach((f, i) => f.setAttribute("tableValues", t.curves[i].join(" ")));
  svg.querySelector(".matrix")!.setAttribute("values", `${t.matrix.map(r => `${r.join(" ")} 0 0`).join(" ")} 0 0 0 1 0`);
}

/** The skin smoothing's blur, `share` of the picture's width. The filter works on the video before its crop is applied, so this
 *  blur zooms with the picture, as the render's does. */
export const setBlur = (svg: SVGSVGElement, share: number, width: number) =>
  svg.querySelector("feGaussianBlur")!.setAttribute("stdDeviation", String(share * width));
