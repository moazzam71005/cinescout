import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Evidence } from './Evidence'
import type { AnalysisResult } from '../api/client'

const make = (signConfirmed: boolean, mapVotes: boolean) => ({
  issues: [], images: [], facts: [], null_map_png: 'data:image/png;base64,iVBORw0KGgo=', timings_s: {}, versions: {},
  protocol: { min_hz: -150, step_hz: 25, sign_convention: signConfirmed ? 'inverted' : 'UNCONFIRMED', sign_confirmed: signConfirmed },
  selection: { image_no: 8, window: [8], abstain: false },
  decision: { votes: [], tools: mapVotes ? [{ key: 'nullmap', label: 'Band-null map', image_no: 8, enabled: true, note: '' }] : [] },
}) as unknown as AnalysisResult

describe('Evidence', () => {
  it('says whether the offsets are scanner values', () => {
    const { rerender } = render(<Evidence result={make(true, false)} highlight={[]} />)
    expect(screen.getByText(/Offsets are scanner values/)).toBeTruthy()
    rerender(<Evidence result={make(false, false)} highlight={[]} />)
    expect(screen.getByText(/the scanner values are unconfirmed/)).toBeTruthy()
  })

  it('says which image the band-null distance favours', () => {
    const { rerender } = render(<Evidence result={make(true, false)} highlight={[]} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Band-null map' }))
    expect(screen.getByText(/The band-null distance tool reads this map\./)).toBeTruthy()
    rerender(<Evidence result={make(true, true)} highlight={[]} />)
    expect(screen.getByText(/favours image 8/)).toBeTruthy()
  })

  it('shows which images are ruled out and which tools favour an image', () => {
    const r = { ...make(true, true),
      facts: [{ id: 'F1', kind: 'rule', label: '', value: 0.08, unit: '', images: [] }],
      images: [{ image_no: 8, offset_hz: -25, homogeneity: 0.8, banded_fraction: 0.02 }, { image_no: 9, offset_hz: -50, homogeneity: 0.7, banded_fraction: 0.2 }],
    } as unknown as AnalysisResult
    const open = vi.fn()
    render(<Evidence result={r} highlight={[]} onOpen={open} />)
    expect(screen.getByRole('row', { name: /Band-null distance Recommended/ })).toBeTruthy()
    expect(screen.getByRole('row', { name: /20\.0% .*Ruled out/ })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Open image 9' }))
    expect(open).toHaveBeenCalledWith(9)
  })
})
