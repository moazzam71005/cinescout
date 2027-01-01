import { act, cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import fixture from '../../e2e/fixture-result.json'
import type { AnalysisResult } from '../api/client'
import { Result } from './Result'

afterEach(cleanup)
const base = (fixture as unknown as { result: AnalysisResult }).result
const issue = (code: string, message: string) => ({ code, severity: 'warn' as const, message, fix: `Fix for ${code}.` })
const show = (issues: AnalysisResult['issues']) => render(<Result id="j" result={{ ...base, issues }} />)

describe('warnings on the result', () => {
  it('shows a repeated picture next to the answer, with what to do', () => {
    show([issue('REPEATED_IMAGE', 'The same picture is stored more than once: images 4 and 5.')])
    const note = screen.getByRole('note', { name: 'Check before you use this result' })
    expect(within(note).getByText(/images 4 and 5/)).toBeTruthy()
    expect(within(note).getByText('Fix for REPEATED_IMAGE.')).toBeTruthy()
  })
  it('stays quiet when there is nothing to act on', () => {
    show([issue('SKIPPED_FILES', '1 file that is not an image was skipped.')])
    expect(screen.queryByRole('note', { name: 'Check before you use this result' })).toBeNull()
  })
  it('prints them too', () => {
    show([issue('MISSING_IMAGES', 'Image 1 is missing from the series.')])
    act(() => { window.dispatchEvent(new Event('beforeprint')) })
    const doc = document.querySelector('article.pr') as HTMLElement
    expect(within(doc).getByRole('heading', { name: 'Check before you use this result' })).toBeTruthy()
    expect(within(doc).getByText('Image 1 is missing from the series.')).toBeTruthy()
    act(() => { window.dispatchEvent(new Event('afterprint')) })
  })
})

describe('the acceptable range', () => {
  const withWindow = (window: number[]) => ({ ...base, selection: { ...base.selection, window } })
  const printed = () => {
    act(() => { window.dispatchEvent(new Event('beforeprint')) })
    const text = document.querySelector('article.pr .pr-answer')!.textContent
    act(() => { window.dispatchEvent(new Event('afterprint')) })
    return text
  }
  it.each([[[7, 8, 9], 'Images 7 to 9'], [[7, 8], 'Images 7 and 8'], [[6, 8, 9], 'Images 6, 8 and 9'], [[8], 'Only image 8']])(
    '%j is shown as "%s", on screen and on paper', (range, text) => {
      render(<Result id="j" result={withWindow(range)} />)
      expect(screen.getByText(text)).toBeTruthy()
      expect(printed()).toContain(text)
    })
})
