import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import fixture from '../../e2e/fixture-result.json'
import type { AnalysisResult } from '../api/client'
import { Curve } from './Curve'
import { Evidence } from './Evidence'
import { Filmstrip } from './Filmstrip'

const result = (fixture as unknown as { result: AnalysisResult }).result

describe('keyboard', () => {
  it('Home and End reach the first and last image of the strip', () => {
    render(<Filmstrip rows={result.images} result={result} highlight={[]} picking={false} picked={null} onOpen={vi.fn()} onPick={vi.fn()} />)
    const thumbs = screen.getAllByRole('button')
    thumbs[2].focus()
    fireEvent.keyDown(thumbs[2], { key: 'End' })
    expect(thumbs[thumbs.length - 1]).toHaveFocus()
    fireEvent.keyDown(thumbs[thumbs.length - 1], { key: 'Home' })
    expect(thumbs[0]).toHaveFocus()
  })
  it('Home, End and the arrows move between the evidence tabs', () => {
    render(<Evidence result={result} highlight={[]} />)
    const press = (key: string) => fireEvent.keyDown(screen.getByRole('tab', { selected: true }), { key })
    const now = () => screen.getByRole('tab', { selected: true }).textContent
    press('End')
    expect(now()).toBe('Versions')
    press('ArrowRight')
    expect(now()).toBe('Measurements')
    press('ArrowLeft')
    expect(now()).toBe('Versions')
    press('Home')
    expect(now()).toBe('Measurements')
  })
})

describe('a scout numbered from 0', () => {
  const images = result.images.map((r) => ({ ...r, image_no: r.image_no - 1 }))
  const first = images[0].image_no
  const shifted = { ...result, images: images.map((r) => ({ ...r, image_no: r.image_no - first })), selection: { ...result.selection, image_no: 0, window: [0, 1] } }
  it('shows image 0 in the strip', () => {
    render(<Filmstrip rows={shifted.images} result={shifted} highlight={[]} picking={false} picked={null} onOpen={vi.fn()} onPick={vi.fn()} />)
    expect(screen.getAllByRole('button')).toHaveLength(shifted.images.length)
    expect(screen.getByRole('button', { name: /^Image 0,.*recommended/ })).toBeTruthy()
  })
  it('keeps image 0 inside the curve', () => {
    const { container } = render(<Curve result={shifted} highlight={[]} />)
    const x = [...container.querySelectorAll('circle')].map((c) => Number(c.getAttribute('cx')))
    expect(Math.min(...x)).toBeGreaterThanOrEqual(0)
    expect(container.querySelector('text')!.textContent).toBe('0')
  })
})
