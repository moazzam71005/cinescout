import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Evidence } from './Evidence'
import type { AnalysisResult } from '../api/client'

const make = (signConfirmed: boolean, mapVotes: boolean) => ({
  issues: [], images: [], null_map_png: 'data:image/png;base64,iVBORw0KGgo=', timings_s: {}, versions: {},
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
})
