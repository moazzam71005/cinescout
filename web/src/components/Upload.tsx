import { useRef, useState } from 'react'
import { CheckCircle, FileArchive, FolderOpen, LockSimple, Warning, WarningOctagon, ArrowRight, Cpu } from '@phosphor-icons/react'
import type { Health, Issue } from '../api/client'
import { filesFromDrop, isJunk } from '../lib/files'
import { DEFAULT_LIMITS, fmtBytes, fmtHz } from '../lib/format'

type Props = {
  files: File[]
  setFiles: (f: File[]) => void
  onAnalyse: () => void
  submitting: boolean
  problem?: { issues?: Issue[]; message?: string; retry?: boolean }
  health?: Health
  offline?: boolean // the last health check got no answer
  neural?: boolean // undefined = the ranker is not installed on this server
  setNeural: (on: boolean) => void
}

export function Upload({ files, setFiles, onAnalyse, submitting, problem, health, offline, neural, setNeural }: Props) {
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const folder = useRef<HTMLInputElement>(null)

  const kept = files.filter((f) => !isJunk(f))
  const bytes = kept.reduce((s, f) => s + f.size, 0)
  const maxFiles = health?.max_files ?? DEFAULT_LIMITS.files
  const maxMb = health?.max_upload_mb ?? DEFAULT_LIMITS.mb
  const tooMany = kept.length > maxFiles
  const tooBig = bytes > maxMb * 1024 * 1024
  const sweep = health?.protocol
  const canGo = kept.length > 0 && !tooMany && !tooBig && !submitting
  const [note, setNote] = useState('')
  const take = (list: File[]) => {
    if (!list.some((f) => !isJunk(f))) return setNote('No usable files were found there. Choose the folder that holds the DICOM images, or a .zip of it.')
    setNote('')
    setFiles(list)
  }
  const drop = async (dt: DataTransfer) => {
    try {
      take(await filesFromDrop(dt))
    } catch {
      setNote("Those files couldn't be read. Copy them to this computer first, or upload a .zip.")
    }
  }
  const chosen = (el: HTMLInputElement) => {
    const list = Array.from(el.files ?? [])
    el.value = '' // so that choosing the same files again counts as a change
    if (list.length) take(list) // empty = the dialog was cancelled: keep what was there
  }

  return (
    <section className="screen workspace" aria-labelledby="h-up">
      <div className="ws-main">
        <span className="eyebrow">New analysis</span>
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
          onDrop={(e) => { e.preventDefault(); setOver(false); void drop(e.dataTransfer) }}
          aria-describedby="drop-hint"
        >
          <span className="corner tl" aria-hidden="true" /><span className="corner tr" aria-hidden="true" />
          <span className="corner bl" aria-hidden="true" /><span className="corner br" aria-hidden="true" />
          <div>
            <span className="drop-icon">{kept.length ? <CheckCircle size={30} weight="fill" aria-hidden="true" /> : <FileArchive size={30} aria-hidden="true" />}</span>
            <div className="title" style={{ margin: '1rem 0 .3rem' }}>{kept.length ? 'Series ready' : 'Drop the folder or .zip'}</div>
            <div className="muted callout" id="drop-hint">
              {kept.length ? 'Click to choose different files' : `or click to choose files · DICOM · up to ${maxFiles} files, ${maxMb} MB`}
            </div>
          </div>
        </button>
        <input ref={input} type="file" multiple hidden onChange={(e) => chosen(e.target)} />
        <input ref={folder} type="file" hidden {...({ webkitdirectory: '' } as object)}
               onChange={(e) => chosen(e.target)} />

        <div className="summary">
          <div className="row" style={{ gap: '.75rem' }}>
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => folder.current?.click()}>
              <FolderOpen size={16} aria-hidden="true" /> Choose a folder
            </button>
            {kept.length > 0 && (
              <div>
                <div className="callout mono">{kept.length} file{kept.length > 1 ? 's' : ''} · {fmtBytes(bytes)}</div>
                {(tooMany || tooBig) && (
                  <div className="caption" role="status">Too much data for one series. Limit {maxFiles} files and {maxMb} MB. Upload only the scout folder.</div>
                )}
              </div>
            )}
          </div>
          <button className="btn btn-primary btn-lg" disabled={!canGo} onClick={onAnalyse}>
            {submitting ? <><span className="spinner" aria-hidden="true" /> Uploading…</> : problem?.retry ? 'Try again' : 'Analyse'}
            {!submitting && <ArrowRight size={18} weight="bold" aria-hidden="true" />}
          </button>
        </div>

        {note && (
          <div className="alert" role="alert">
            <WarningOctagon size={20} weight="fill" aria-hidden="true" />
            <div><b>{note}</b></div>
          </div>
        )}
        {problem?.issues?.filter((i) => i.severity === 'block').map((i) => (
          <div className="alert" role="alert" key={i.code}>
            <WarningOctagon size={20} weight="fill" aria-hidden="true" />
            <div><b>{i.message}</b><span className="callout muted">{i.fix} Your files are kept.</span></div>
          </div>
        ))}
        {problem?.message && (
          <div className="alert" role="alert">
            <WarningOctagon size={20} weight="fill" aria-hidden="true" />
            <div><b>{problem.message}</b>{problem.retry && <span className="callout muted">Your files are kept.</span>}</div>
          </div>
        )}
      </div>

      <aside className="ws-side">
        <div className="card side-card">
          <h2 className="headline">Before you upload</h2>
          <ul className="checklist callout">
            <li><CheckCircle size={18} weight="fill" aria-hidden="true" /> One short-axis frequency-scout series</li>
            <li><CheckCircle size={18} weight="fill" aria-hidden="true" /> The full set of frequency offsets, 5 images or more</li>
            <li><CheckCircle size={18} weight="fill" aria-hidden="true" /> Anonymised before upload</li>
          </ul>
        </div>
        <div className="card side-card">
          <h2 className="headline">Configured sweep</h2>
          <dl className="mini-kv callout">
            <dt>Image 1 on the scanner</dt>
            <dd className="mono">{sweep ? fmtHz(sweep.sign_convention === 'inverted' ? -sweep.min_hz : sweep.min_hz) : '—'}</dd>
            <dt>Step</dt><dd className="mono">{sweep ? `${sweep.step_hz} Hz` : '—'}</dd>
            <dt>Sign convention</dt>
            <dd>{health?.protocol?.sign_confirmed
              ? <span className="pill ok">{health.protocol?.sign_convention}</span>
              : <span className="pill warn"><LockSimple size={12} aria-hidden="true" /> unconfirmed</span>}</dd>
          </dl>
          <p className="caption">{health?.protocol?.sign_confirmed
            ? 'From the expert ground-truth sheet. Results show the image number and the value to enter on the scanner. If a scout has a different number of images, only the image number is given as confirmed.'
            : "Set on the server until the scanner's sign convention is confirmed. Use image numbers."}</p>
        </div>
        <div className="card side-card">
          <h2 className="headline">Engine</h2>
          <dl className="mini-kv callout">
            <dt><Cpu size={14} aria-hidden="true" /> Model</dt>
            <dd>{offline ? <span className="pill warn">no answer</span>
              : health ? <span className={`pill ${health.model_loaded ? 'ok' : 'warn'}`}>{health.model_loaded ? 'ready' : 'not installed'}</span>
              : <span className="pill neutral">…</span>}</dd>
            <dt>Selector</dt><dd className="mono">{health?.selector ?? '—'}</dd>
            <dt>In progress</dt><dd className="mono">{health?.jobs_in_progress ?? '—'}</dd>
          </dl>
          {offline && <p className="caption" role="status">The server doesn't answer. CineScout keeps trying; your files are kept.</p>}
          {neural !== undefined && (
            <label className="switch-row in-card">
              <span>
                <b>Neural ranker</b>
                <span className="caption" id="neural-hint">
                  {neural ? 'Adds the neural ranker\'s finding. Switch it off for faster results.' : 'Off, for faster results.'}
                </span>
              </span>
              <input type="checkbox" role="switch" aria-label="Neural ranker" aria-describedby="neural-hint" checked={neural} disabled={submitting}
                     onChange={(e) => setNeural(e.target.checked)} />
            </label>
          )}
        </div>
        <p className="note callout">
          <Warning size={18} weight="fill" aria-hidden="true" />
          <span>Research prototype. Not for clinical decisions.</span>
        </p>
      </aside>
    </section>
  )
}
