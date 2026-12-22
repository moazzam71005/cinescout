import { describe, expect, it } from 'vitest'
import { plainFact } from './facts'
import { listImages, tidyHz } from './format'

const f = (kind: string, value: unknown, images: number[] = [], label = 'x', unit = '') =>
  plainFact({ id: 'F1', kind, label, value, unit, images } as Parameters<typeof plainFact>[0])

describe('plainFact', () => {
  it('writes fractions as percentages and names the image', () => {
    expect(f('candidate', [0.73, 0.014], [7])).toBe('Image 7: homogeneity 0.730, 1.4% of the heart muscle in a dark band.')
    expect(f('banded_fraction', 0.312, [10])).toBe('Image 10: 31.2% of the heart muscle in a dark band.')
  })
  it('writes the offset with a real minus and never as -0', () => {
    expect(f('offset', -50, [9])).toBe('Offset of image 9: −50 Hz.')
    expect(f('offset', -0, [7])).toBe('Offset of image 7: 0 Hz.')
  })
  it('falls back to the label for a kind it does not know', () => {
    expect(f('new_kind', 3, [], 'something new', 'Hz')).toBe('Something new: 3 Hz')
  })
})

describe('listImages and tidyHz', () => {
  it('joins runs of images', () => {
    expect(listImages([1, 2, 5, 9, 10, 11, 12, 13])).toBe('images 1, 2, 5 and 9 to 13')
    expect(listImages([8])).toBe('image 8')
    expect(listImages([7, 8])).toBe('images 7 and 8')
  })
  it('fixes the sign in report sentences only before Hz', () => {
    expect(tidyHz('Set the offset to -50 Hz')).toBe('Set the offset to −50 Hz')
    expect(tidyHz('Set the offset to -0 Hz')).toBe('Set the offset to 0 Hz')
    expect(tidyHz('images 7-8')).toBe('images 7-8')
  })
})
