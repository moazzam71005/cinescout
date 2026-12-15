import type { ImageRow } from '../api/client'

export const fmtHz = (hz: number | null | undefined) =>
  hz == null ? '—' : `${hz > 0 ? '+' : hz < 0 ? '−' : ''}${Math.abs(hz)} Hz`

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

export const MAX_FILES = 40
export const MAX_BYTES = 60 * 1024 * 1024
