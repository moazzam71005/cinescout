import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { AnalysisResult } from '../api/client'
import { Curve } from './Curve'

const make = (hs: (number | null)[], selection: object) =>
  ({ images: hs.map((h, i) => ({ image_no: i + 1, homogeneity: h })), selection }) as unknown as AnalysisResult

describe('Curve', () => {
  it('names the most even image and the pick separately, because they can differ', () => {
    render(<Curve result={make([0.6, 0.8, 0.82], { image_no: 2, window: [2], abstain: false })} highlight={[]} />)
    expect(screen.getByRole('img')).toHaveAccessibleName(/highest at image 3\. Recommended: image 2\./)
  })
  it('recommends nothing when CineScout asks for a review', () => {
    render(<Curve result={make([0.3, 0.4], { image_no: 2, window: [2], abstain: true })} highlight={[]} />)
    expect(screen.getByRole('img')).toHaveAccessibleName(/highest at image 2\. Exact/)
  })
  it('draws nothing from a single measured image', () => {
    const { container } = render(<Curve result={make([null, 0.8, null], { image_no: 2, window: [2], abstain: false })} highlight={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
