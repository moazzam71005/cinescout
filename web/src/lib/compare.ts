import type { AnalysisResult, ImageRow } from '../api/client'
import { VOTER, toolsOf } from './markers'
import { limitOf } from './report'

/** Names of the tools that favour an image, in the order the server lists them. */
export function favouredBy(r: AnalysisResult, imageNo: number): string[] {
  if (!r.decision) return []
  return toolsOf(r.decision).filter((t) => t.enabled && t.image_no === imageNo).map((t) => VOTER[t.key]?.name ?? t.label)
}

/** The same as one phrase; "every tool" when all of them agree. Empty when none favours the image. */
export function favourText(r: AnalysisResult, imageNo: number): string {
  const by = favouredBy(r, imageNo)
  const on = r.decision ? toolsOf(r.decision).filter((t) => t.enabled).length : 0
  return by.length > 1 && by.length === on ? 'every tool' : by.join(', ')
}

const round3 = (x: number) => Math.round(x * 1000) / 1000
const CLOSE = { homogeneity: 0.02, banding: 0.01 } // wording only: below this a difference is called "slightly"

function difference(d: number, close: number, more: string, less: string, same: string) {
  if (d === 0) return same
  return `${Math.abs(d) < close ? 'slightly ' : ''}${d > 0 ? more : less}`
}

/** One line on how an image compares with the recommended one, from the values shown on screen. */
export function verdict(row: ImageRow, best: ImageRow | null, r: AnalysisResult): string {
  if (row.homogeneity == null || row.banded_fraction == null) return 'Not measured'
  const limit = limitOf(r)
  const over = limit != null && row.banded_fraction > limit ? `over the ${+(limit * 100).toFixed(1)}% banding limit` : null
  let text: string
  if (best?.homogeneity == null || best.banded_fraction == null) {
    text = over ?? (limit == null ? '' : 'within the banding limit')
  } else if (row.image_no === best.image_no) {
    const rows = r.images.filter((x) => x.homogeneity != null && x.banded_fraction != null)
    const even = rows.every((x) => x.homogeneity! <= row.homogeneity!)
    const clean = rows.every((x) => x.banded_fraction! >= row.banded_fraction!)
    text = over ?? (even && clean ? 'most even and least banding of all images'
      : clean ? 'least banding of all images' : even ? 'most even of all images' : 'chosen on both measures together')
  } else {
    const dh = round3(round3(row.homogeneity) - round3(best.homogeneity))
    const db = round3(round3(row.banded_fraction) - round3(best.banded_fraction))
    const even = difference(dh, CLOSE.homogeneity, 'more even', 'less even', 'equally even')
    if (over) text = dh > 0 ? `${even}, but ${over}` : over
    else {
      const band = difference(db, CLOSE.banding, 'more banding', 'less banding', 'the same banding')
      const mixed = (dh > 0 && db > 0) || (dh < 0 && db < 0)
      text = `${even}, ${mixed ? 'but ' : ''}${band}`
    }
  }
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** The images worth seeing side by side: the pick, the other tools' favourites, then its neighbours. */
export function comparison(r: AnalysisResult, max = 4): ImageRow[] {
  const by = new Map(r.images.map((x) => [x.image_no, x]))
  const best = r.selection.abstain ? null : r.selection.image_no
  const nos: number[] = best == null ? [] : [best]
  const tools = r.decision ? toolsOf(r.decision) : []
  for (const t of tools) if (t.enabled && t.image_no != null) nos.push(t.image_no)
  if (best != null) {
    nos.push(...r.images.filter((x) => Math.abs(x.image_no - best) === 1)
      .sort((a, b) => (b.homogeneity ?? 0) - (a.homogeneity ?? 0)).map((x) => x.image_no))
  }
  return [...new Set(nos)].slice(0, max).map((n) => by.get(n)).filter((x): x is ImageRow => x != null)
}
