import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ScannerAdvice } from './ScannerAdvice'
import type { Advice } from '../api/client'

const reshim: Advice = {
  level: 'reshim', headline: 'No offset is good enough: re-shim and repeat the scout', version: '0.1.0-beta',
  findings: ['Every image is above the banding limit of 8% [F9,F20].'],
  steps: [
    { title: 'Re-shim on the heart', detail: 'Place the shim volume over the heart.', sources: [{ label: 'SCMR 2020', url: 'https://doi.org/x' }] },
    { title: 'Repeat the scout', detail: 'Same breath-hold.', sources: [] },
  ],
  checks: ['Is the shim volume on the heart?'],
}

describe('ScannerAdvice', () => {
  it('shows the measured reason, the ordered steps with sources and what the operator must check', () => {
    render(<ScannerAdvice advice={reshim} />)
    expect(screen.getByText('Every image is above the banding limit of 8%.')).toBeTruthy()
    expect(screen.getAllByRole('listitem').map((l) => l.textContent)[0]).toContain('Re-shim on the heart')
    expect(screen.getByRole('link', { name: 'SCMR 2020' }).getAttribute('href')).toBe('https://doi.org/x')
    expect(screen.getByText('Is the shim volume on the heart?')).toBeTruthy()
    expect(screen.getByText(/Beta/)).toBeTruthy()
  })

  it('stays short when nothing needs changing', () => {
    render(<ScannerAdvice advice={{ ...reshim, level: 'none', headline: 'No scanner change suggested', steps: [], checks: [] }} />)
    expect(screen.getByText('No scanner change suggested')).toBeTruthy()
    expect(screen.queryByText(/in this order/)).toBeNull()
  })
})
