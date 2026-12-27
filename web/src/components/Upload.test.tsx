import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Health } from '../api/client'
import { Upload } from './Upload'

afterEach(cleanup)

const health = (over: Partial<Health> = {}): Health => ({
  ok: true, version: '0.1.0', selector: 's', model_loaded: true, llm_report_enabled: false, access_code_required: false,
  jobs_in_progress: 0, neural_available: false, neural_default: false, max_files: 40, max_upload_mb: 60,
  protocol: { min_hz: -150, step_hz: 25, sign_convention: 'inverted', sign_confirmed: true }, ...over,
})
const file = (name: string, size = 10) => new File([new Uint8Array(size)], name)
const props = { files: [] as File[], setFiles: vi.fn(), onAnalyse: vi.fn(), submitting: false, setNeural: vi.fn() }

describe('what the server states', () => {
  it('shows and applies its limits', () => {
    const files = [1, 2, 3].map((i) => file(`${i}.dcm`))
    const { rerender } = render(<Upload {...props} health={health({ max_files: 2, max_upload_mb: 5 })} />)
    expect(screen.getByText(/up to 2 files, 5 MB/)).toBeTruthy()
    rerender(<Upload {...props} files={files} health={health({ max_files: 2 })} />)
    expect(screen.getByText(/Limit 2 files/)).toBeTruthy()
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Analyse' }).disabled).toBe(true)
    rerender(<Upload {...props} files={files} health={health()} />)
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Analyse' }).disabled).toBe(false)
  })

  it('shows the configured sweep as entered on the scanner', () => {
    const { rerender } = render(<Upload {...props} health={health()} />)
    expect(screen.getByText('+150 Hz')).toBeTruthy()
    expect(screen.getByText('25 Hz')).toBeTruthy()
    rerender(<Upload {...props} health={health({ protocol: { min_hz: -100, step_hz: 20, sign_convention: 'scanner', sign_confirmed: true } })} />)
    expect(screen.getByText('−100 Hz')).toBeTruthy()
    expect(screen.getByText('20 Hz')).toBeTruthy()
  })
})
