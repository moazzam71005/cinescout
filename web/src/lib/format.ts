import type { ImageRow } from '../api/client'

export const fmtHz = (hz: number | null | undefined) =>
  hz == null ? '—' : `${hz > 0 ? '+' : hz < 0 ? '−' : ''}${Math.abs(hz)} Hz`

/** Report sentences come with a plain hyphen: "-50 Hz" becomes "−50 Hz", "-0 Hz" becomes "0 Hz". */
export const tidyHz = (s: string) => s.replace(/-(\d+(?:\.\d+)?)(?= Hz)/g, (_, n: string) => (Number(n) === 0 ? n : `−${n}`))

/** "image 8", "images 7 and 8", "images 1, 2, 5 and 9 to 13" */
export function listImages(ns: number[]): string {
  const runs: number[][] = []
  for (const n of [...ns].sort((a, b) => a - b)) {
    const last = runs[runs.length - 1]
    if (last && n === last[last.length - 1] + 1) last.push(n)
    else runs.push([n])
  }
  const parts = runs.flatMap((r) => (r.length > 2 ? [`${r[0]} to ${r[r.length - 1]}`] : r.map(String)))
  const text = parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts.join('')
  return `${ns.length === 1 ? 'image' : 'images'} ${text}`
}

/** The acceptable images by name. An image missing from the upload leaves a gap instead of being counted in. */
export const acceptableText = (window: number[]) => {
  const text = listImages(window)
  return window.length === 1 ? `Only ${text}` : text.charAt(0).toUpperCase() + text.slice(1)
}

export const pct = (x: number | null | undefined) => (x == null ? '—' : `${(x * 100).toFixed(1)}%`)

export const num3 = (x: number | null | undefined) => (x == null ? '—' : x.toFixed(3))

/** Alt text of one scout image: number, offset and banding over the heart. */
export function altFor(r: ImageRow, rec?: boolean) {
  return `Image ${r.image_no}, ${fmtHz(r.offset_hz)}` +
    (r.banded_fraction != null ? `, banding over heart ${pct(r.banded_fraction)}` : '') + (rec ? ', recommended' : '')
}

export const fmtBytes = (n: number) =>
  n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`

/** Split a report sentence into text and fact-citation parts: "Use image 8 [F4,F6]." */
export type Part = { text: string } | { facts: string[] }
export function splitCitations(sentence: string): Part[] {
  const out: Part[] = []
  const re = /\[(F\d+(?:\s*,\s*F\d+)*)\]/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(sentence))) {
    if (m.index > last) out.push({ text: sentence.slice(last, m.index) })
    out.push({ facts: m[1].split(',').map((s) => s.trim()) })
    last = m.index + m[0].length
  }
  if (last < sentence.length) out.push({ text: sentence.slice(last) })
  return out
}

/** Upload limits until the server has stated its own (the server's defaults). */
export const DEFAULT_LIMITS = { files: 40, mb: 60 }
