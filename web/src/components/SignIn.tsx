import { useState, type FormEvent } from 'react'
import { ArrowLeft, Eye, EyeSlash, LockKey, WarningOctagon } from '@phosphor-icons/react'
import { accessCode, api, ApiError } from '../api/client'
import { Wordmark } from './Wordmark'

type Props = { onDone: () => void; onBack: () => void; notice?: string }

export function SignIn({ onDone, onBack, notice }: Props) {
  const [code, setCode] = useState(accessCode.get())
  const [show, setShow] = useState(false)
  const [state, setState] = useState<'idle' | 'checking' | 'error'>(notice ? 'error' : 'idle')
  const [msg, setMsg] = useState(notice ?? '')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!code.trim()) { setState('error'); setMsg('Enter the access code.'); return }
    if (/[^\x20-\xff]/.test(code.trim())) { // the browser refuses to send these, which would look like a lost connection
      setState('error')
      setMsg("The code holds a character that can't be part of an access code, such as a curly quotation mark.")
      return
    }
    setState('checking')
    accessCode.set(code.trim())
    try {
      await api.session()
      onDone()
    } catch (err) {
      accessCode.clear()
      setState('error')
      setMsg(err instanceof ApiError && err.status === 401 ? "That access code didn't work." : err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <div className="auth">
      <button className="link back row" onClick={onBack}><ArrowLeft size={16} aria-hidden="true" /> Back</button>
      <form className="auth-card" onSubmit={submit} noValidate aria-labelledby="h-sign">
        <Wordmark size={34} />
        <div>
          <h1 className="title" id="h-sign">Sign in</h1>
          <p className="callout muted">Enter the access code from your project lead. It stays on this device.</p>
        </div>
        <div className="input-group">
          <label className="callout" htmlFor="code">Access code</label>
          <div className={`input-wrap${state === 'error' ? ' bad' : ''}`}>
            <LockKey size={18} aria-hidden="true" />
            <input id="code" name="password" type={show ? 'text' : 'password'} autoComplete="current-password"
                   autoFocus value={code} aria-invalid={state === 'error'} aria-describedby="code-msg"
                   onChange={(e) => { setCode(e.target.value); if (state === 'error') setState('idle') }} />
            <button type="button" className="icon-btn" onClick={() => setShow(!show)}
                    aria-label={show ? 'Hide code' : 'Show code'} aria-pressed={show}>
              {show ? <EyeSlash size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
            </button>
          </div>
          <span id="code-msg" className={`caption${state === 'error' ? ' err' : ''}`} role={state === 'error' ? 'alert' : undefined}>
            {state === 'error' ? <><WarningOctagon size={14} weight="fill" aria-hidden="true" /> {msg}</> : 'Paste works, and password managers can fill it.'}
          </span>
        </div>
        <button className="btn btn-primary btn-block" type="submit" disabled={state === 'checking'}>
          {state === 'checking' ? <><span className="spinner" aria-hidden="true" /> Checking…</> : 'Continue'}
        </button>
        <p className="caption center">Research prototype · not for clinical decisions</p>
      </form>
    </div>
  )
}
