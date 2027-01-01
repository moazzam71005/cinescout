import { useState } from 'react'
import { CheckCircle } from '@phosphor-icons/react'
import { api } from '../api/client'

type Props = {
  id: string
  recommended: number | null
  picking: boolean
  picked: number | null
  onPickMode: () => void
  onCancel: () => void
  onDone: () => void
}

export function Feedback({ id, recommended, picking, picked, onPickMode, onCancel, onDone }: Props) {
  const [state, setState] = useState<'idle' | 'sending' | 'done' | 'error'>('idle')
  const [comment, setComment] = useState('')
  const [err, setErr] = useState('')

  const send = async (agree: boolean) => {
    setState('sending')
    try {
      await api.feedback({ analysis_id: id, agree, chosen_image_no: agree ? recommended : picked, comment: comment || null })
      setState('done')
      onDone()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not save feedback.')
      setState('error')
    }
  }

  if (state === 'done') return <p className="fb-done" role="status"><CheckCircle size={18} weight="fill" aria-hidden="true" /> Thanks — saved</p>

  if (picking) {
    return (
      <div className="no-print">
        <p className="callout" role="status">
          {picked != null ? (picked === recommended ? `Image ${picked} is the recommended one, so this counts as agreeing.` : `You'd choose image ${picked}.`) : 'Pick an image in the strip below.'}
        </p>
        {picked != null && (
          <>
            <label className="caption" htmlFor="fb-comment">Comment (optional; no patient details)</label>
            <textarea id="fb-comment" className="textarea" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />
            <button className="btn btn-primary" disabled={state === 'sending'} onClick={() => send(picked === recommended)}>Send</button>
          </>
        )}
        <button className="btn btn-plain" disabled={state === 'sending'} onClick={() => { setState('idle'); onCancel() }}>Cancel</button>
        {state === 'error' && <p className="caption" role="alert" style={{ color: 'var(--block)' }}>{err}</p>}
      </div>
    )
  }

  return (
    <div className="fb no-print">
      {recommended != null && (
        <button className="btn btn-primary" disabled={state === 'sending'} onClick={() => send(true)}>Agree</button>
      )}
      <button className="btn btn-plain" disabled={state === 'sending'} onClick={() => { setState('idle'); onPickMode() }}>{recommended != null ? 'Choose another' : 'Choose an image'}</button>
      {state === 'error' && <p className="caption" role="alert" style={{ color: 'var(--block)' }}>{err}</p>}
    </div>
  )
}
