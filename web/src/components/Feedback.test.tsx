import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { Feedback } from './Feedback'

const save = vi.spyOn(api, 'feedback')
beforeEach(() => { save.mockReset().mockResolvedValue(undefined) })
afterEach(cleanup)
const props = { id: 'j', recommended: 8, picking: false, picked: null, onPickMode: vi.fn(), onCancel: vi.fn(), onDone: vi.fn() }
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

describe('feedback', () => {
  it('agrees with one click', async () => {
    render(<Feedback {...props} />)
    click('Agree')
    expect(await screen.findByText(/saved/)).toBeTruthy()
    expect(save).toHaveBeenCalledWith({ analysis_id: 'j', agree: true, chosen_image_no: 8, comment: null })
  })

  it('sends another image as a disagreement, with the comment', async () => {
    render(<Feedback {...props} picking picked={9} />)
    fireEvent.change(screen.getByLabelText(/Comment/), { target: { value: 'cleaner wall' } })
    click('Send')
    await screen.findByText(/saved/)
    expect(save).toHaveBeenCalledWith({ analysis_id: 'j', agree: false, chosen_image_no: 9, comment: 'cleaner wall' })
  })

  it('counts picking the recommended image as agreeing', async () => {
    render(<Feedback {...props} picking picked={8} />)
    expect(screen.getByText(/counts as agreeing/)).toBeTruthy()
    click('Send')
    await screen.findByText(/saved/)
    expect(save.mock.calls[0][0].agree).toBe(true)
  })

  it('can be cancelled without sending anything', () => {
    render(<Feedback {...props} picking />)
    expect(screen.queryByRole('button', { name: 'Send' })).toBeNull()
    click('Cancel')
    expect(props.onCancel).toHaveBeenCalledOnce()
    expect(save).not.toHaveBeenCalled()
  })

  it('shows why it was not saved and lets the reader try again', async () => {
    save.mockRejectedValueOnce(new Error('This analysis is no longer available.'))
    render(<Feedback {...props} />)
    click('Agree')
    expect((await screen.findByRole('alert')).textContent).toMatch(/no longer available/)
    click('Agree')
    expect(await screen.findByText(/saved/)).toBeTruthy()
  })

  it('does not carry an old error over to choosing another image', async () => {
    save.mockRejectedValueOnce(new Error('No connection.'))
    const { rerender } = render(<Feedback {...props} />)
    click('Agree')
    await screen.findByRole('alert')
    click('Choose another')
    rerender(<Feedback {...props} picking />)
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('cannot switch to another image while the agreement is being saved', () => {
    save.mockReturnValueOnce(new Promise(() => {}))
    render(<Feedback {...props} />)
    click('Agree')
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Choose another' }).disabled).toBe(true)
  })
})
