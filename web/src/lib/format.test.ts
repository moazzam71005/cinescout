import { describe, expect, it } from 'vitest'
import { fmtHz, pct, splitCitations } from './format'

describe('format', () => {
  it('formats Hz with a true minus sign', () => {
    expect(fmtHz(25)).toBe('+25 Hz')
    expect(fmtHz(-75)).toBe('−75 Hz')
    expect(fmtHz(0)).toBe('0 Hz')
  })
  it('formats percentages', () => expect(pct(0.0134)).toBe('1.3%'))
  it('splits fact citations out of a sentence', () => {
    expect(splitCitations('Use image 8 [F4]. Also [F5, F6]')).toEqual([
      { text: 'Use image 8 ' }, { facts: ['F4'] }, { text: '. Also ' }, { facts: ['F5', 'F6'] },
    ])
  })
})
