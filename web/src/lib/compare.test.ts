import { describe, expect, it } from 'vitest'
import type { AnalysisResult } from '../api/client'
import { comparison, favouredBy, verdict } from './compare'

const img = (image_no: number, homogeneity: number | null, banded_fraction: number | null) => ({ image_no, homogeneity, banded_fraction })
const make = (over: object = {}) => ({
  images: [img(1, 0.748, 0.084), img(4, 0.744, 0.016), img(6, 0.613, 0.061), img(7, 0.73, 0.014), img(8, 0.719, 0.063), img(9, null, null)],
  facts: [{ id: 'F9', kind: 'rule', label: '', value: 0.08, unit: '', images: [] }],
  selection: { image_no: 7, window: [7, 8], abstain: false },
  decision: { votes: [], tools: [
    { key: 'homogeneity', label: '', image_no: 1, enabled: true }, { key: 'banding', label: '', image_no: 7, enabled: true },
    { key: 'banddepth', label: '', image_no: 4, enabled: true }, { key: 'nullmap', label: '', image_no: 7, enabled: true },
    { key: 'neural', label: '', image_no: 6, enabled: false }] },
  ...over,
}) as unknown as AnalysisResult

describe('comparison', () => {
  it('starts with the pick, then the other tools, then neighbours', () => {
    expect(comparison(make()).map((r) => r.image_no)).toEqual([7, 1, 4, 8])
  })
  it('shows the tools\' images when no image is recommended', () => {
    expect(comparison(make({ selection: { image_no: 7, window: [], abstain: true } })).map((r) => r.image_no)).toEqual([1, 7, 4])
  })
  it('ignores tools that were switched off', () => {
    expect(favouredBy(make(), 7)).toEqual(['Banding detector', 'Band-null distance'])
    expect(favouredBy(make(), 6)).toEqual([])
  })
})

describe('verdict', () => {
  const r = make(), by = (n: number) => r.images.find((x) => x.image_no === n)!
  const v = (n: number) => verdict(by(n), by(7), r)
  it('names the banding limit first when it decides', () => expect(v(1)).toBe('Slightly more even, but over the 8% banding limit'))
  it('says how an acceptable image differs', () => {
    expect(v(4)).toBe('Slightly more even, but slightly more banding')
    expect(v(8)).toBe('Slightly less even, more banding')
    expect(v(6)).toBe('Less even, more banding')
  })
  it('describes the pick by its rank, and missing measurements plainly', () => {
    expect(v(7)).toBe('Least banding of all images')
    expect(v(9)).toBe('Not measured')
  })
  it('does not compare with a pick that was not made', () => {
    expect(verdict(by(4), null, r)).toBe('Within the banding limit')
  })
})
