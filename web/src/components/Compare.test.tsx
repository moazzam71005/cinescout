import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Compare } from './Compare'
import type { AnalysisResult } from '../api/client'

const img = (n: number, homogeneity: number, banded_fraction: number) =>
  ({ image_no: n, offset_hz: 25 * (n - 7), homogeneity, banded_fraction, image_png: `img${n}`, overlay_png: `muscle${n}` })
const make = (over: object = {}) => ({
  images: [img(6, 0.7, 0.05), img(7, 0.8, 0.01), img(8, 0.82, 0.12)],
  facts: [{ id: 'F1', kind: 'rule', label: '', value: 0.08, unit: '', images: [] }],
  selection: { image_no: 7, window: [6, 7], abstain: false }, segmentation: { labels_png: 'regions', heart_box: [0.2, 0.2, 0.8, 0.8] },
  decision: { votes: [], tools: [{ key: 'homogeneity', label: '', image_no: 8, enabled: true }] }, ...over,
}) as unknown as AnalysisResult
const layers = (c: HTMLElement) => [...c.querySelectorAll('.viewer img')].map((i) => i.getAttribute('src')).filter((s) => !s!.startsWith('img'))

describe('Compare', () => {
  it('puts the pick first, with a reason for every image, and opens the one selected', () => {
    const open = vi.fn()
    render(<Compare result={make()} onOpen={open} />)
    const cards = screen.getAllByRole('button', { name: /^Compare image/ })
    expect(cards.map((c) => c.getAttribute('aria-label')!.split(',')[0])).toEqual(['Compare image 7', 'Compare image 8', 'Compare image 6'])
    expect(cards[1]).toHaveTextContent('More even, but over the 8% banding limit')
    fireEvent.click(cards[1])
    expect(open).toHaveBeenCalledWith(8)
  })

  it('switches between the muscle, the three regions and the plain image', () => {
    const { container } = render(<Compare result={make()} onOpen={() => {}} />)
    expect(layers(container)).toEqual(['muscle7', 'muscle8', 'muscle6'])
    fireEvent.click(screen.getByRole('button', { name: 'Three regions' }))
    expect(layers(container)).toEqual(['regions', 'regions', 'regions'])
    expect(screen.getByText('RV blood pool')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Image only' }))
    expect(layers(container)).toEqual([])
  })

  it('offers no region view without a segmentation, and nothing at all for a single image', () => {
    const { container, rerender } = render(<Compare result={make({ segmentation: null })} onOpen={() => {}} />)
    expect(screen.queryByRole('button', { name: 'Three regions' })).toBeNull()
    rerender(<Compare result={make({ images: [img(7, 0.8, 0.01)], decision: null })} onOpen={() => {}} />)
    expect(container).toBeEmptyDOMElement()
  })
})
