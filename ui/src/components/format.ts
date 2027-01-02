/** A length as 12:05 */
export const minutes = (s: number) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`
/** 1.5 GB, 820 MB, 2 KB, as the Finder counts */
export const bytes = (n: number) => {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`
  return n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.ceil(n / 1e3)} KB`
}
