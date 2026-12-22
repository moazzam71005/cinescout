import type { Decision } from '../api/client'

export type Marker = { image_no: number; label: string; tone: 'accent' | 'ok' | 'band' | 'warn' }

export const VOTER: Record<string, { mark: string; name: string; tone: Marker['tone'] }> = {
  homogeneity: { mark: 'H', name: 'Homogeneity', tone: 'accent' },
  banding: { mark: 'B', name: 'Banding detector', tone: 'band' },
  banddepth: { mark: 'T', name: 'Band depth', tone: 'band' }, nullmap: { mark: 'D', name: 'Band-null distance', tone: 'warn' },
  neural: { mark: 'N', name: 'Neural ranker', tone: 'ok' },
}

/** What every tool found (older results carry only the votes). */
export const toolsOf = (d: Decision): Decision['votes'] => (d.tools?.length ? d.tools : d.votes)

/** One marker per image: tools that chose the same image share it ("H+B") instead of overprinting. */
export function voteMarkers(votes: Decision['votes']): Marker[] {
  const out = new Map<number, Marker>()
  for (const v of votes) {
    if (!v.enabled || v.image_no == null) continue
    const { mark, tone } = VOTER[v.key] ?? { mark: v.key[0].toUpperCase(), tone: 'ok' as const }
    const seen = out.get(v.image_no)
    out.set(v.image_no, seen ? { ...seen, label: `${seen.label}+${mark}` } : { image_no: v.image_no, label: mark, tone })
  }
  return [...out.values()]
}
