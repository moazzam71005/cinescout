import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { DecisionCard } from './DecisionCard'
import type { Decision } from '../api/client'

const base: Decision = {
  status: 'divergent', route: 'llm', candidates: [4, 5, 6, 7, 8], stage_a_image: 8, final_image: 5, llm_image: 5,
  confidence: 'medium', model: 'qwen/qwen3.8-27b', audit_notes: [], tools: [],
  rationale: ['Image 5 has homogeneity 0.84 with 0.0% of the heart muscle banded [F9].'],
  votes: [
    { key: 'homogeneity', label: 'Signal homogeneity (1 − CoV)', image_no: 8, enabled: true, note: '' },
    { key: 'banding', label: 'Banding detector', image_no: 5, enabled: true, note: '' },
    { key: 'neural', label: 'ViT + BiLSTM sequence ranker (Exp 17)', image_no: null, enabled: false, note: 'Not enabled in this deployment.' },
  ],
}

describe('DecisionCard', () => {
  it('draws the arbitration path with the verified rationale and the disabled neural slot', () => {
    render(<DecisionCard d={base} finalImage={5} />)
    expect(screen.getByText('Close call')).toBeTruthy()
    expect(screen.getByText('LLM arbitrated')).toBeTruthy()
    expect(screen.getByText('Image 5')).toBeTruthy()
    expect(screen.getByText('ViT + BiLSTM sequence ranker (Exp 17)')).toBeTruthy()
    expect(screen.getByText(/heart muscle banded\.$/)).toBeTruthy() // citation stripped
  })

  it('says arbitration was not needed when tools agree', () => {
    render(<DecisionCard d={{ ...base, status: 'consensus', route: 'deterministic', llm_image: null, final_image: 8, rationale: [] }} finalImage={8} />)
    expect(screen.getByText('Clear choice')).toBeTruthy()
    expect(screen.getByText('Not needed')).toBeTruthy()
  })
})
