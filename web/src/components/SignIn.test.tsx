import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { accessCode } from '../api/client'
import { SignIn } from './SignIn'

let status: number | 'down'
let sent: string[]
beforeEach(() => {
  status = 204
  sent = []
  vi.stubGlobal('fetch', vi.fn(async (_: string, init: RequestInit) => {
    sent.push(new Headers(init.headers).get('x-access-code')!) // throws on characters a header cannot hold, as in the browser
    if (status === 'down') throw new TypeError('network')
    return new Response(status === 204 ? null : '{}', { status })
  }))
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); accessCode.clear() })

const enter = (code: string) => {
  fireEvent.change(screen.getByLabelText('Access code'), { target: { value: code } })
  fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
}

describe('signing in', () => {
  it('sends the code without the spaces around it, and keeps it', async () => {
    const done = vi.fn()
    render(<SignIn onDone={done} onBack={vi.fn()} />)
    enter('  cine ')
    await vi.waitFor(() => expect(done).toHaveBeenCalledOnce())
    expect(sent).toEqual(['cine'])
    expect(accessCode.get()).toBe('cine')
  })

  it('asks for a code before asking the server', () => {
    render(<SignIn onDone={vi.fn()} onBack={vi.fn()} />)
    enter('   ')
    expect(screen.getByRole('alert').textContent).toMatch(/Enter the access code/)
    expect(sent).toEqual([])
  })

  it('tells a wrong code from a server that does not answer, and stores neither', async () => {
    const done = vi.fn()
    render(<SignIn onDone={done} onBack={vi.fn()} />)
    status = 401
    enter('nope')
    expect((await screen.findByRole('alert')).textContent).toMatch(/didn't work/)
    expect(screen.getByLabelText('Access code')).toBeInvalid()
    expect(accessCode.get()).toBe('')
    status = 'down'
    enter('cine')
    await vi.waitFor(() => expect(screen.getByRole('alert').textContent).toMatch(/Can't reach CineScout/))
    expect(accessCode.get()).toBe('')
    expect(done).not.toHaveBeenCalled()
  })

  it('does not blame the connection for a code pasted with curly quotes', async () => {
    render(<SignIn onDone={vi.fn()} onBack={vi.fn()} />)
    enter('“cine”')
    expect((await screen.findByRole('alert')).textContent).toMatch(/can't be part of an access code/)
    expect(sent).toEqual([])
  })

  it('shows why you were signed out until you type', () => {
    render(<SignIn onDone={vi.fn()} onBack={vi.fn()} notice="Sign in again." />)
    expect(screen.getByRole('alert').textContent).toMatch(/Sign in again/)
    fireEvent.change(screen.getByLabelText('Access code'), { target: { value: 'c' } })
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('can show the code', () => {
    render(<SignIn onDone={vi.fn()} onBack={vi.fn()} />)
    const field = screen.getByLabelText('Access code')
    expect(field).toHaveAttribute('type', 'password')
    fireEvent.click(screen.getByRole('button', { name: 'Show code' }))
    expect(field).toHaveAttribute('type', 'text')
  })
})
