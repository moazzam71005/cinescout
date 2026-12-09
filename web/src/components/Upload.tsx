import { useEffect, useRef, useState } from 'react'
import { ArrowLineUp, LockSimple, Warning, WarningOctagon } from '@phosphor-icons/react'
import { accessCode, api, type Issue } from '../api/client'
import { filesFromDrop, isJunk } from '../lib/files'
import { fmtBytes, MAX_BYTES, MAX_FILES } from '../lib/format'

type Props = {
  files: File[]
  setFiles: (f: File[]) => void
  onAnalyse: () => void
  submitting: boolean
  problem?: { issues?: Issue[]; message?: string; retry?: boolean }
}

export function Upload({ files, setFiles, onAnalyse, submitting, problem }: Props) {
  const [over, setOver] = useState(false)
  const [code, setCode] = useState(accessCode.get())
  const [needCode, setNeedCode] = useState(true)
  const input = useRef<HTMLInputElement>(null)
  const folder = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.health().then((h) => setNeedCode(h.access_code_required)).catch(() => {})
  }, [])

  const kept = files.filter((f) => !isJunk(f))
  const bytes = kept.reduce((s, f) => s + f.size, 0)
  const tooMany = kept.length > MAX_FILES
  const tooBig = bytes > MAX_BYTES
  const codeBad = problem?.message?.includes('access code')
  const why = !kept.length ? '' : tooMany || tooBig ? 'Too much data for one series.' : needCode && !code ? 'Add the access code to analyse.' : ''
  const canGo = kept.length > 0 && !tooMany && !tooBig && (!needCode || !!code) && !submitting

  const take = (list: File[]) => setFiles(list)
  const go = () => {
    accessCode.set(code.trim())
    onAnalyse()
  }

  return (
    <section className="screen" aria-labelledby="h-up">
      <h1 className="display" id="h-up">Choose the best frequency offset.</h1>
      <p className="lede muted">
        Drop a bSSFP frequency-scout series. CineScout finds the image with the most even signal over the heart and explains why.
      </p>

      <button
        type="button"
        className={`drop${over ? ' over' : ''}${kept.length ? ' has' : ''}`}
        onClick={() => input.current?.click()}
        onDragEnter={(e) => { e.preventDefault(); setOver(true) }}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={async (e) => { e.preventDefault(); setOver(false); take(await filesFromDrop(e.dataTransfer)) }}
        aria-describedby="drop-hint"
      >
        <div>
          <ArrowLineUp size={32} className="icon" aria-hidden="true" />
          <div className="title" style={{ margin: '.5rem 0 .3rem' }}>Drop the folder or .zip</div>
          <div className="muted" id="drop-hint">or click to choose files</div>
        </div>
      </button>
      <input ref={input} type="file" multiple hidden onChange={(e) => take(Array.from(e.target.files ?? []))} />
      <input ref={folder} type="file" hidden {...({ webkitdirectory: '' } as object)}
             onChange={(e) => take(Array.from(e.target.files ?? []))} />
      <div className="row" style={{ marginTop: '.5rem' }}>
        <button className="link" type="button" onClick={() => folder.current?.click()}>Choose a folder instead</button>
      </div>

      {kept.length > 0 && (
        <div className="summary">
          <div>
            <div className="callout num">{kept.length} file{kept.length > 1 ? 's' : ''} · {fmtBytes(bytes)}</div>
            {why && <div className="caption" role="status">{why}</div>}
            {(tooMany || tooBig) && (
              <div className="caption">Limit {MAX_FILES} files and 60 MB. Upload only the scout folder, or zip just that folder.</div>
            )}
          </div>
          <button className="btn btn-primary" disabled={!canGo} onClick={go}>
            {submitting ? 'Uploading…' : problem?.retry ? 'Try again' : 'Analyse'}
          </button>
        </div>
      )}

      {problem?.issues?.filter((i) => i.severity === 'block').map((i) => (
        <div className="alert" role="alert" key={i.code}>
          <WarningOctagon size={20} weight="fill" aria-hidden="true" />
          <div><b>{i.message}</b><span className="callout muted">{i.fix} Your files are kept.</span></div>
        </div>
      ))}
      {problem?.message && !codeBad && (
        <div className="alert" role="alert">
          <WarningOctagon size={20} weight="fill" aria-hidden="true" />
          <div><b>{problem.message}</b>{problem.retry && <span className="callout muted">Your files are kept.</span>}</div>
        </div>
      )}

      {needCode && (
        <div className="field">
          <label className="callout" htmlFor="code">Access code</label>
          <input id="code" type="password" autoComplete="off" value={code} aria-invalid={codeBad}
                 aria-describedby="code-help" onChange={(e) => setCode(e.target.value)} />
          <span className="caption" id="code-help" style={codeBad ? { color: 'var(--block)' } : undefined}>
            {codeBad ? "That access code didn't work." : 'Remembered on this device'}
          </span>
        </div>
      )}

      <details className="protocol">
        <summary>Protocol</summary>
        <p className="callout num">
          Image 1 = −150 Hz · 25 Hz steps · sign convention{' '}
          <span className="pill warn"><LockSimple size={12} aria-hidden="true" /> unconfirmed</span>
          <br />
          <span className="caption">Set on the server until the scanner's sign convention is confirmed. Use image numbers.</span>
        </p>
      </details>

      <p className="note callout">
        <Warning size={18} weight="fill" aria-hidden="true" />
        <span>Research prototype. Not for clinical decisions. Upload only series that were anonymised before upload.</span>
      </p>
    </section>
  )
}
