import { afterEach, describe, expect, it, vi } from 'vitest'
import { accessCode } from '../api/client'
import { storage } from './storage'

afterEach(() => { vi.restoreAllMocks(); storage.remove('k'); accessCode.clear() })

const refuse = () => { throw new DOMException('denied', 'SecurityError') }

describe('storage', () => {
  it('keeps values in the browser when it may', () => {
    storage.set('k', 'v')
    expect(localStorage.getItem('k')).toBe('v')
    storage.remove('k')
    expect(storage.get('k')).toBeNull()
  })

  it('signing in still works when the browser refuses storage', () => {
    for (const m of ['getItem', 'setItem', 'removeItem'] as const) vi.spyOn(Storage.prototype, m).mockImplementation(refuse)
    expect(accessCode.get()).toBe('')
    accessCode.set('cine')
    expect(accessCode.get()).toBe('cine')
    accessCode.clear()
    expect(accessCode.get()).toBe('')
  })
})
