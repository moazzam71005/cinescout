import type { AnalysisResult, ImageRow } from '../api/client'

export type Section = AnalysisResult['report']['sections'][number]
export const REASONING: Section['key'][] = ['evidence', 'weighing', 'alternatives']

/** Banding limit the selector used, as a fraction; null for the v0.1 selector, which has none. */
export const limitOf = (r: AnalysisResult) => {
  const v = r.facts.find((f) => f.kind === 'rule')?.value
  return typeof v === 'number' ? v : null
}

export type Standing = 'Recommended' | 'Ruled out' | 'Acceptable' | ''
export function standing(row: ImageRow, r: AnalysisResult): Standing {
  const sel = r.selection
  const limit = limitOf(r)
  if (!sel.abstain && row.image_no === sel.image_no) return 'Recommended'
  if (limit != null && row.banded_fraction != null && row.banded_fraction > limit) return 'Ruled out'
  return !sel.abstain && sel.window.includes(row.image_no) ? 'Acceptable' : ''
}

export const stripCitations = (s: string) => s.replace(/\s*\[F\d+(?:\s*,\s*F\d+)*\]/g, '')

const STATUS: Record<string, string> = {
  consensus: 'The tools agreed', plateau: 'The tools named neighbouring images', borderline: 'Borderline banding',
  divergent: 'The tools disagreed', single: 'One tool only', none: 'Not applicable',
}
const ROUTE: Record<string, string> = {
  llm: 'settled by the LLM and audited', llm_unavailable: 'no arbitration available', llm_error: 'no arbitration available',
  llm_rejected: 'arbitration failed its audit',
}
/** One line on how the image was chosen, for the printed report. */
export const howChosen = (d: NonNullable<AnalysisResult['decision']>) =>
  ROUTE[d.route] ? `${STATUS[d.status]}, ${ROUTE[d.route]}` : STATUS[d.status]
