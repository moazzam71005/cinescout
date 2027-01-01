import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import fixture from '../e2e/fixture-result.json'
import App from './App'

const health = {
  ok: true, version: '0.1.0', selector: 's', model_loaded: true, llm_report_enabled: false, access_code_required: false,
  jobs_in_progress: 0, neural_available: false, neural_default: false, max_files: 40, max_upload_mb: 60,
  protocol: { min_hz: -150, step_hz: 25, sign_convention: 'inverted', sign_confirmed: true },
}
type Answer = { status?: number; body?: unknown } | 'down'
let server: Record<string, Answer>
const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  server = { '/api/health': { body: health } }
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    const a = server[path]
    if (!a || a === 'down') throw new TypeError('network')
    return new Response(JSON.stringify(a.body ?? {}), { status: a.status ?? 200 })
  }))
  location.hash = '#/app'
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); location.hash = '' })

const upload = async (container: HTMLElement) => {
  fireEvent.change(container.querySelector('input[type=file]')!, { target: { files: [new File(['x'], 'a.dcm')] } })
  fireEvent.click(screen.getByRole('button', { name: /Analyse|Try again/ }))
  await settle()
}

describe('when the server is away', () => {
  it('says so and recovers by itself', async () => {
    server['/api/health'] = 'down'
    render(<App />)
    await settle()
    expect(screen.getByText('no answer')).toBeTruthy()
    server['/api/health'] = { body: health }
    await settle(5000)
    expect(screen.queryByText('no answer')).toBeNull()
    expect(screen.getByText('ready')).toBeTruthy()
  })

  it('keeps the files and offers another try when the upload fails', async () => {
    const { container } = render(<App />)
    await settle()
    server['/api/analyses'] = { status: 503, body: { detail: 'CineScout is analysing other series. Try again in a minute.' } }
    await upload(container)
    expect(screen.getByRole('alert').textContent).toMatch(/analysing other series.*Your files are kept/)
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Try again' }).disabled).toBe(false)
  })

  it('goes on after a short break during the analysis', async () => {
    server['/api/analyses'] = { status: 202, body: { id: 'j' } }
    const { container } = render(<App />)
    await settle()
    await upload(container)
    const waiting = { id: 'j', stage: 'queued', stage_label: 'Queued', stages: [{ key: 'reading', label: 'Reading files' }], issues: [], result: null }
    server['/api/analyses/j'] = { body: { ...waiting, queue_position: 2 } }
    await settle(2000)
    expect(screen.getByText(/position 2/)).toBeTruthy()
    server['/api/analyses/j'] = 'down'
    await settle(5000)
    server['/api/analyses/j'] = { body: { ...waiting, queue_position: 1 } }
    await settle(2000)
    expect(screen.getByText(/position 1/)).toBeTruthy()
  })
})

describe('browser tab', () => {
  it('says when the analysis is running and when it is done, without naming the image', async () => {
    server['/api/analyses'] = { status: 202, body: { id: 'j' } }
    server['/api/analyses/j'] = { body: { id: 'j', stage: 'queued', stage_label: 'Queued', stages: [], queue_position: 1, issues: [], result: null } }
    const { container } = render(<App />)
    await settle()
    expect(document.title).toBe('CineScout')
    await upload(container)
    expect(document.title).toBe('Analysing… · CineScout')
    server['/api/analyses/j'] = { body: fixture }
    await settle(2000)
    expect(document.title).toBe('Result ready · CineScout')
    fireEvent.click(screen.getByRole('button', { name: /New analysis/ }))
    expect(document.title).toBe('CineScout')
  })
})

const finished = async () => {
  server['/api/analyses'] = { status: 202, body: { id: 'j' } }
  server['/api/analyses/j'] = { body: fixture }
  const view = render(<App />)
  await settle()
  await upload(view.container)
  await settle(2000)
  return view
}

describe('printing', () => {
  it('gives the browser tab its own title back', async () => {
    await finished()
    act(() => { window.dispatchEvent(new Event('beforeprint')) })
    expect(document.title).toMatch(/^CineScout report/)
    act(() => { window.dispatchEvent(new Event('afterprint')) })
    expect(document.title).toBe('Result ready · CineScout')
  })
})

describe('what is uploaded', () => {
  it('leaves out the files the page does not count, so they cannot break the limit', async () => {
    server['/api/analyses'] = { status: 202, body: { id: 'j' } }
    const { container } = render(<App />)
    await settle()
    const files = ['a.dcm', 'DICOMDIR', '.DS_Store', 'b.dcm'].map((n) => new File(['x'], n))
    fireEvent.change(container.querySelector('input[type=file]')!, { target: { files } })
    expect(screen.getByText(/^2 files/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Analyse' }))
    await settle()
    const body = vi.mocked(fetch).mock.calls.find(([p]) => p === '/api/analyses')![1]!.body as FormData
    expect(body.getAll('files').map((f) => (f as File).name)).toEqual(['a.dcm', 'b.dcm'])
  })
})

describe('a file dropped beside the drop area', () => {
  it('does not make the browser leave the page, also not from a result', async () => {
    await finished()
    expect(fireEvent.dragOver(document.body)).toBe(false) // false = the browser's own reaction is stopped
    expect(fireEvent.drop(document.body)).toBe(false)
    expect(screen.getByRole('heading', { name: 'Image 8' })).toBeTruthy()
  })
})
