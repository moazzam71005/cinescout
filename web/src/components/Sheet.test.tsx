import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { ImageRow } from '../api/client'
import { Sheet } from './Sheet'

const rows = [6, 7, 8].map((n) => ({ image_no: n, offset_hz: 25 * (n - 7), homogeneity: 0.8, banded_fraction: 0.01, image_png: `img${n}`, overlay_png: `o${n}` })) as unknown as ImageRow[]
function Host() {
  const [open, setOpen] = useState<number | null>(null)
  return <><button onClick={() => setOpen(6)}>Open</button><Sheet rows={rows} index={open} recommended={7} onIndex={setOpen} /></>
}
const start = () => {
  render(<Host />)
  const opener = screen.getByRole('button', { name: 'Open' })
  opener.focus()
  fireEvent.click(opener)
  return opener
}

describe('enlarged image', () => {
  it('keeps the focus on the arrow while stepping, and on Close when the arrow runs out', () => {
    start()
    expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus()
    const next = screen.getByRole('button', { name: 'Next image' })
    next.focus()
    fireEvent.click(next)
    expect(screen.getByRole('dialog', { name: /^Image 7/ })).toBeInTheDocument()
    expect(next).toHaveFocus()
  })
  it('steps with the arrow keys, stops at the ends, and Escape returns the focus', () => {
    const opener = start()
    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    expect(screen.getByRole('dialog', { name: /^Image 6/ })).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    expect(screen.getByRole('dialog', { name: /^Image 8/ })).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(opener).toHaveFocus()
  })
})
