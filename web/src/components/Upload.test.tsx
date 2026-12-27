import { cleanup, fireEvent, render, screen } from '@testing-library/react'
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

describe('choosing files', () => {
  const input = (c: HTMLElement) => c.querySelector<HTMLInputElement>('input[type=file]')!
  const setup = () => {
    const setFiles = vi.fn()
    const { container } = render(<Upload {...props} setFiles={setFiles} health={health()} />)
    return { setFiles, container }
  }

  it('keeps the files when the dialog is cancelled', () => {
    const { setFiles, container } = setup()
    fireEvent.change(input(container), { target: { files: [] } })
    expect(setFiles).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('says so when nothing usable was chosen, and clears that once something is', () => {
    const { setFiles, container } = setup()
    fireEvent.change(input(container), { target: { files: [file('DICOMDIR'), file('.DS_Store')] } })
    expect(screen.getByRole('alert').textContent).toMatch(/No usable files/)
    expect(setFiles).not.toHaveBeenCalled()
    fireEvent.change(input(container), { target: { files: [file('img1.dcm')] } })
    expect(setFiles).toHaveBeenCalledOnce()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('explains a drop that cannot be read', async () => {
    const { setFiles } = setup()
    const broken = { isFile: true, name: 'a', file: (_: unknown, fail: (e: Error) => void) => fail(new Error('gone')) }
    fireEvent.drop(screen.getByRole('button', { name: /Drop the folder/ }),
      { dataTransfer: { items: [{ webkitGetAsEntry: () => broken }], files: [] } })
    expect((await screen.findByRole('alert')).textContent).toMatch(/couldn't be read/)
    expect(setFiles).not.toHaveBeenCalled()
  })
})
