import { describe, expect, it } from 'vitest'
import { demo, LAST, PICK, SWEEP_MS, sweepAt, verdict } from './demo'

describe('demo scan', () => {
  it('proposes the most even image and says which others are acceptable', () => {
    const best = demo.images.reduce((a, b) => (b.homogeneity > a.homogeneity ? b : a))
    expect(best.no).toBe(demo.pick)
    expect(verdict(best).text).toBe('Proposed')
    expect(demo.images.filter((d) => verdict(d).tone === 'ok').map((d) => d.no)).toEqual(demo.window.filter((n) => n !== demo.pick))
    expect(verdict(demo.images[10]).tone).toBe('bad')
  })

  it('sweeps to both ends and comes back to the proposed image', () => {
    const at = Array.from({ length: 100 }, (_, i) => sweepAt((i / 99) * SWEEP_MS))
    expect(at[0]).toBeCloseTo(PICK)
    expect(at[99]).toBeCloseTo(PICK)
    expect(Math.max(...at)).toBeGreaterThan(LAST - 0.1)
    expect(Math.min(...at)).toBeLessThan(0.1)
    expect(at.every((p) => p >= 0 && p <= LAST)).toBe(true)
  })
})
