import type { AnalysisResult, ImageRow } from '../api/client'
import { tidyHz } from './format'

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

/** Warnings that can change how far the result is trusted. */
export const cautions = (issues: AnalysisResult['issues']) =>
  issues.filter((i) => i.severity === 'warn' && i.code !== 'SKIPPED_FILES' && i.code !== 'NEURAL_UNAVAILABLE')

/** A report sentence as shown to the reader: no fact codes, and a real minus before Hz values. */
export const stripCitations = (s: string) => tidyHz(s.replace(/\s*\[F\d+(?:\s*,\s*F\d+)*\]/g, ''))

const STATUS: Record<string, string> = {
  consensus: 'Clear choice', plateau: 'The leading images are neighbours', borderline: 'Borderline banding',
  divergent: 'Close call', single: 'One measure only', none: 'Not applicable',
}
const ROUTE: Record<string, string> = {
  llm: 'settled by the LLM and audited', llm_unavailable: 'no arbitration available', llm_error: 'no arbitration available',
  llm_rejected: 'arbitration failed its audit',
}
/** One line on how the image was chosen, for the printed report. */
export const howChosen = (d: NonNullable<AnalysisResult['decision']>) =>
  ROUTE[d.route] ? `${STATUS[d.status]}, ${ROUTE[d.route]}` : STATUS[d.status]
