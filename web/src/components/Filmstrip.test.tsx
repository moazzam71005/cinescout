import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import fixture from '../../e2e/fixture-result.json'
import type { AnalysisResult } from '../api/client'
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
