import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Walkthrough } from './Walkthrough'
import { voteMarkers } from '../lib/markers'
import type { AnalysisResult } from '../api/client'

const png = 'data:image/png;base64,iVBORw0KGgo='
const rows = Array.from({ length: 5 }, (_, i) => ({
  image_no: i + 1, offset_hz: -50 + 25 * i, homogeneity: [0.7, 0.8, 0.86, 0.84, 0.75][i],
  banded_fraction: [0.2, 0.05, 0.0, 0.03, 0.15][i], trough_depth: 0.1, null_distance_hz: 60, image_png: png, overlay_png: png,
}))

const result = {
  series_label: 'Phantom', n_images: 5, issues: [],
  protocol: { min_hz: -50, step_hz: 25, sign_convention: 'inverted', sign_confirmed: true },
  selection: { image_no: 2, offset_hz: -25, window: [2, 3], abstain: false, abstain_reason: null, margin_to_next: 0.02 },
  images: rows, null_map_png: null,
  facts: [{ id: 'F1', kind: 'rule', label: 'limit', value: 0.08, unit: '', images: [] }],
  report: { source: 'template', sections: [{ title: 'Why', sentences: ['Use image 2 [F1].'] }], verifier_passed: true, failed_claims: [], llm_attempted: false },
  versions: { app: 'x', selector: 'x', selector_hash: 'x', model: 'x', report: 'template-v1' },
  timings_s: { reading: 0.2, segmenting: 1.4 },
  segmentation: { labels_png: png, lv_pixels: 400, rv_pixels: 500, agreement_png: png, heart_box: [0.2, 0.2, 0.8, 0.8], dice: [0.8, 0.95, 1, 0.97, 0.85], myo_pixels: 900 },
  decision: {
    status: 'divergent', route: 'llm', candidates: [2, 3, 4], stage_a_image: 3, final_image: 2, llm_image: 2,
    confidence: 'medium', model: 'qwen/qwen3.8-27b', audit_notes: [],
    rationale: ['Image 2 sits inside the limit [F1].'],
    votes: [
      { key: 'homogeneity', label: 'Signal homogeneity (1 − CoV)', image_no: 3, enabled: true, note: '' },
      { key: 'banding', label: 'Banding detector', image_no: 3, enabled: true, note: '' },
      { key: 'neural', label: 'ViT + BiLSTM sequence ranker (Exp 17)', image_no: null, enabled: false, note: 'off' },
    ],
  },
} as unknown as AnalysisResult

describe('Walkthrough', () => {
  it('replays each step from the stored result, with the arbitration and audit', () => {
    render(<Walkthrough result={result} />)
    expect(screen.getByRole('heading', { name: 'Read and order the scout' })).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Segment the LV/ }))
    expect(screen.getByText('LV myocardium')).toBeTruthy()
    expect(screen.getByText('900 px')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Check & arbitrate/ }))
    expect(screen.getByText('Tools disagree')).toBeTruthy()
    expect(screen.getByText('LLM arbitrated')).toBeTruthy()
    expect(screen.getByText('Image 2 sits inside the limit.')).toBeTruthy() // citation stripped
    expect(screen.getAllByRole('button', { name: '4' }).length).toBe(1)        // candidate chip
    fireEvent.click(screen.getByRole('tab', { name: /Verified report/ }))
    expect(screen.getByText('Passed')).toBeTruthy()
  })

  it('scrubs the shared image with the slider', () => {
    render(<Walkthrough result={result} />)
    fireEvent.click(screen.getByRole('tab', { name: /Measure/ }))
    expect(screen.getByAltText(/Image 2,/)).toBeTruthy()
    fireEvent.change(screen.getByRole('slider', { name: 'Image' }), { target: { value: '3' } })
    expect(screen.getByAltText(/Image 4,/)).toBeTruthy()
  })

  it('steps one image per press when the user prefers reduced motion', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }))
    render(<Walkthrough result={result} />)
    fireEvent.click(screen.getByRole('tab', { name: /Measure/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Play sweep through offsets' }))
    expect(screen.getByAltText(/Image 3,/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Pause sweep' })).toBeNull()
    vi.unstubAllGlobals()
  })

  it('merges the markers of tools that chose the same image and skips tools that are off', () => {
    const votes = result.decision!.votes
    expect(voteMarkers(votes).map((m) => [m.image_no, m.label])).toEqual([[3, 'H+B']])
    const on = votes.map((v) => (v.key === 'neural' ? { ...v, enabled: true, image_no: 5 } : v))
    expect(voteMarkers(on).map((m) => [m.image_no, m.label])).toEqual([[3, 'H+B'], [5, 'N']])
  })
})
