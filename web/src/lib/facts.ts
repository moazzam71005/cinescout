import type { Fact } from '../api/client'
import { fmtHz, listImages, num3, pct } from './format'

const nums = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is number => typeof x === 'number') : [])
const ROUTE: Record<string, string> = {
  deterministic: 'by the fixed rules', llm: 'by the AI among the close candidates, then checked against the rules',
  llm_unavailable: 'by the fixed rules; the AI was not available', llm_error: 'by the fixed rules; the AI did not answer',
  llm_rejected: 'by the fixed rules; the AI choice failed its check',
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** One measured fact as a sentence for a reader who has never seen the fact sheet. */
export function plainFact(f: Fact): string {
  const v = f.value
  const n = typeof v === 'number' ? v : null
  const list = nums(v)
  const img = f.images[0]
  switch (f.kind) {
    case 'count': return `${v} images were analysed.`
    case 'missing': return `Missing from the series: ${listImages(list)}.`
    case 'sign': return v ? 'The Hz values of this series are confirmed scanner values.' : 'The Hz values of this series are not confirmed.'
    case 'rank_homogeneity': return `Most even heart muscle, best first: images ${list.join(', ')}.`
    case 'rank_candidates_homogeneity': return `Candidates by evenness, best first: images ${list.join(', ')}.`
    case 'rank_banding': return `Least banding, best first: images ${list.join(', ')}.`
    case 'rank_candidates_banding': return `Candidates by banding, least first: images ${list.join(', ')}.`
    case 'worst_banding': return `Most banding: ${listImages(list)}.`
    case 'rule': return `Banding limit: at most ${n == null ? '—' : `${+(n * 100).toFixed(1)}%`} of the heart muscle in a dark band.`
    case 'ruled_out': return list.length ? `Over the banding limit: ${listImages(list)}.` : 'No image is over the banding limit.'
    case 'candidate': case 'neighbour': case 'voted':
      if (list.length === 2) return `Image ${img}: homogeneity ${num3(list[0])}, ${pct(list[1])} of the heart muscle in a dark band.`
      break
    case 'homogeneity': return `Image ${img}: homogeneity ${num3(n)}.`
    case 'banded_fraction': return `Image ${img}: ${pct(n)} of the heart muscle in a dark band.`
    case 'lowest_banding': return `Least banding in the series: image ${img}, ${pct(n)}.`
    case 'band_depth': return `Image ${img}: band depth ${pct(n)}.`
    case 'null_distance': return `Image ${img}: about 95% of the heart muscle is at least ${n == null ? '—' : Math.round(n)} Hz from its dark band.`
    case 'pick': return `Recommended: image ${v}.`
    case 'offset': return `Offset of image ${img}: ${fmtHz(n)}.`
    case 'window': return `Acceptable: ${listImages(list)}.`
    case 'decision': if (typeof v === 'string' && ROUTE[v]) return `The image was chosen ${ROUTE[v]}.`; break
    case 'abstain': return String(v)
    case 'vote': case 'tool': return `${cap(f.label)} ${v}.`
  }
  return `${cap(f.label)}: ${Array.isArray(v) ? v.join(', ') : String(v)}${f.unit ? ` ${f.unit}` : ''}`
}
