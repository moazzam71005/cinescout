import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Report } from './Report'

const facts = [
  { id: 'F4', kind: 'pick', label: 'recommended image', value: 8, unit: '', images: [8] },
  { id: 'F6', kind: 'window', label: 'acceptable images', value: [7, 8, 9], unit: '', images: [7, 8, 9] },
]
const report = {
  source: 'template' as const, verifier_passed: true, failed_claims: [], llm_attempted: false, llm_error: null, llm_rounds: 0, model: null,
  sections: [{ key: 'recommendation' as const, source: 'template' as const, title: 'Recommendation', sentences: ['Use image 8 [F4].', 'Images 7 to 9 are also acceptable [F6].'] }],
}

describe('Report', () => {
  it('labels the template source and gives every sentence its sources', () => {
    render(<Report report={report} facts={facts} onHighlight={() => {}} />)
    expect(screen.getByText('Standard report')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Source facts/ })).toHaveLength(2)
  })
  it('highlights the images a sentence cites', () => {
    const hl = vi.fn()
    render(<Report report={report} facts={facts} onHighlight={hl} />)
    fireEvent.focus(screen.getAllByRole('button', { name: /Source facts/ })[1])
    expect(hl).toHaveBeenLastCalledWith([7, 8, 9])
  })
  it('shows the facts in plain words, without codes', () => {
    render(<Report report={report} facts={facts} onHighlight={() => {}} />)
    expect(document.body.textContent).not.toMatch(/F\d/)
    fireEvent.click(screen.getAllByRole('button', { name: /Source facts/ })[1])
    expect(screen.getByText('Acceptable: images 7 to 9.')).toBeInTheDocument()
  })
})
