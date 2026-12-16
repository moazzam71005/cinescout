// One anonymised series, measured by the normal pipeline (evals/make_demo_scan.py).
import data from './demoScan.json'

export type DemoImage = { no: number; hz: number; homogeneity: number; banded: number; dark: string }
export const demo = data as {
  width: number; height: number; pick: number; window: number[]; votes: { homogeneity: number; banding: number }
  epi: string; endo: string; images: DemoImage[]
}
export const LAST = demo.images.length - 1
export const PICK = demo.images.findIndex((d) => d.no === demo.pick)
export const srcOf = (no: number) => `/demo/${String(no).padStart(2, '0')}.webp`

const LIMIT = 0.08 // the selector never proposes an image with more banding than this
export type Verdict = { text: string; tone: 'pick' | 'ok' | 'mid' | 'bad' }
export function verdict(d: DemoImage): Verdict {
  if (d.no === demo.pick) return { text: 'Proposed', tone: 'pick' }
  if (demo.window.includes(d.no)) return { text: 'Acceptable', tone: 'ok' }
  if (d.banded > LIMIT) return { text: 'Too much banding', tone: 'bad' }
  return { text: 'Less even', tone: 'mid' }
}

const ease = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
const ROUTE = [PICK, LAST, 0, PICK]
const LEG_MS = 2600
export const SWEEP_MS = LEG_MS * (ROUTE.length - 1)
/** Slider position `ms` into the sweep: from the proposed image to both ends and back. */
export function sweepAt(ms: number): number {
  const leg = Math.min(Math.floor(ms / LEG_MS), ROUTE.length - 2)
  const t = ease(Math.min(1, ms / LEG_MS - leg))
  return ROUTE[leg] + (ROUTE[leg + 1] - ROUTE[leg]) * t
}
