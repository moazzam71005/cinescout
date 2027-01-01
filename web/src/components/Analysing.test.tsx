import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobStatus } from '../api/client'
import { Analysing } from './Analysing'

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers() })

const stages = [['reading', 'Reading files'], ['checking', 'Checking series'], ['segmenting', 'Segmenting the left ventricle'],
  ['selecting', 'Weighing the evidence']].map(([key, label]) => ({ key, label }))
const at = (stage: string, over: Partial<JobStatus> = {}): JobStatus =>
  ({ id: 'j', stage, stage_label: stage, stages, queue_position: 0, issues: [], result: null, ...over }) as JobStatus
const current = () => screen.getAllByRole('listitem').find((li) => li.getAttribute('aria-current') === 'step')?.textContent
const filled = (c: HTMLElement) => Number(/scaleX\((.+)\)/.exec(c.querySelector<HTMLElement>('.progress i')!.style.transform)![1])

describe('while an analysis runs', () => {
  it('shows the place in the queue until it starts', () => {
    const { rerender, container } = render(<Analysing status={at('queued', { queue_position: 2 })} onCancel={vi.fn()} />)
    expect(screen.getByRole('status').textContent).toMatch(/Waiting in line \(position 2\)/)
    expect(current()).toBeUndefined()
    expect(filled(container)).toBe(0)
    rerender(<Analysing status={at('reading')} onCancel={vi.fn()} />)
    expect(screen.queryByRole('status')).toBeNull()
    expect(current()).toMatch(/Reading files/)
  })

  it('moves the bar forward with every stage', () => {
    const { rerender, container } = render(<Analysing status={at('reading')} onCancel={vi.fn()} />)
    const seen = [filled(container)]
    for (const s of ['checking', 'segmenting', 'selecting']) {
      rerender(<Analysing status={at(s)} onCancel={vi.fn()} />)
      seen.push(filled(container))
    }
    expect([...seen].sort((a, b) => a - b)).toEqual(seen)
    expect(new Set(seen).size).toBe(4)
    expect(seen[3]).toBeLessThan(1)
  })

  it('counts the warnings once the check is over, and says how long the neural ranker takes', () => {
    const issues = [{ code: 'A', severity: 'warn' as const, message: '', fix: '' }, { code: 'B', severity: 'warn' as const, message: '', fix: '' }]
    const { rerender } = render(<Analysing status={at('checking', { issues })} neural onCancel={vi.fn()} />)
    expect(screen.queryByText('2 warnings')).toBeNull()
    rerender(<Analysing status={at('selecting', { issues })} neural onCancel={vi.fn()} />)
    expect(screen.getByText('2 warnings')).toBeTruthy()
    expect(screen.getByText(/neural ranker, about 30 s/)).toBeTruthy()
    rerender(<Analysing status={at('selecting', { issues: issues.slice(1) })} onCancel={vi.fn()} />)
    expect(screen.getByText('1 warning')).toBeTruthy()
    expect(screen.queryByText(/neural ranker/)).toBeNull()
  })

  it('counts the time and can be cancelled', () => {
    const cancel = vi.fn()
    render(<Analysing status={at('segmenting')} onCancel={cancel} />)
    act(() => { vi.advanceTimersByTime(65_000) })
    expect(screen.getByText('01:05')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(cancel).toHaveBeenCalledOnce()
  })
})

describe('when the analysis is lost', () => {
  it('says only that, and does not promise to start by itself', () => {
    const again = vi.fn()
    render(<Analysing lost="The server restarted." onCancel={again} />)
    expect(screen.getByRole('alert').textContent).toBe('The server restarted.')
    expect(screen.queryByText(/Waiting in line/)).toBeNull()
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('The analysis stopped')
    fireEvent.click(screen.getByRole('button', { name: 'Upload again' }))
    expect(again).toHaveBeenCalledOnce()
  })
})
