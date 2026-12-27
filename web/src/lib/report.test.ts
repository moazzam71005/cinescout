import { describe, expect, it } from 'vitest'
import type { AnalysisResult, Decision, ImageRow } from '../api/client'
import { toolsOf, voteMarkers } from './markers'
import { howChosen, limitOf, standing, stripCitations } from './report'

const row = (image_no: number, banded_fraction: number | null) => ({ image_no, banded_fraction }) as ImageRow
const result = (selection: object, limit: number | null = 0.08) => ({
  facts: limit == null ? [] : [{ id: 'F9', kind: 'rule', label: '', value: limit, unit: '', images: [] }],
  selection: { image_no: 7, window: [6, 7, 8], abstain: false, ...selection },
}) as unknown as AnalysisResult

describe('standing of an image', () => {
  it('rules an image out only above the limit, not at it', () => {
    expect(standing(row(6, 0.08), result({}))).toBe('Acceptable')
    expect(standing(row(6, 0.0801), result({}))).toBe('Ruled out')
  })
  it('names the recommended image, and nothing for the rest', () => {
    expect(standing(row(7, 0.01), result({}))).toBe('Recommended')
    expect(standing(row(2, 0.01), result({}))).toBe('')
    expect(standing(row(2, null), result({}))).toBe('')
  })
  it('recommends and accepts nothing when a manual review is asked for', () => {
    const manual = result({ abstain: true })
    expect([standing(row(7, 0.01), manual), standing(row(6, 0.01), manual), standing(row(5, 0.2), manual)]).toEqual(['', '', 'Ruled out'])
  })
  it('rules nothing out without a limit', () => {
    expect(limitOf(result({}, null))).toBeNull()
    expect(standing(row(2, 0.9), result({}, null))).toBe('')
  })
})

describe('report text', () => {
  it('drops the fact codes and writes a real minus', () => {
    expect(stripCitations('Use image 5 at -50 Hz [F4, F6].')).toBe('Use image 5 at −50 Hz.')
  })
  it('says how the image was chosen', () => {
    const d = (status: string, route: string) => howChosen({ status, route } as Decision)
    expect(d('consensus', 'deterministic')).toBe('Clear choice')
    expect(d('divergent', 'llm')).toBe('Close call, settled by the LLM and audited')
    expect(d('divergent', 'llm_rejected')).toBe('Close call, arbitration failed its audit')
  })
})

describe('tool markers', () => {
  const vote = (key: string, image_no: number | null, enabled = true) => ({ key, label: '', image_no, enabled, note: '' })
  it('joins tools that favour the same image and leaves out the ones that did not run', () => {
    const marks = voteMarkers([vote('homogeneity', 8), vote('banding', 8), vote('nullmap', 7), vote('neural', 6, false), vote('banddepth', null)])
    expect(marks.map((m) => [m.image_no, m.label])).toEqual([[8, 'H+B'], [7, 'D']])
  })
  it('uses the votes of older results that have no tool list', () => {
    const votes = [vote('homogeneity', 8)]
    expect(toolsOf({ votes, tools: [] } as unknown as Decision)).toBe(votes)
  })
})
