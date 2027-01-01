import type { KeyboardEvent } from 'react'
import type { AnalysisResult, ImageRow } from '../api/client'
import { altFor, fmtHz, pct } from '../lib/format'
import { limitOf } from '../lib/report'

type Props = {
  rows: ImageRow[]
  result: AnalysisResult
  highlight: number[]
  picking: boolean
  picked: number | null
  onOpen: (imageNo: number) => void
  onPick: (imageNo: number) => void
}

export function Filmstrip({ rows, result, highlight, picking, picked, onOpen, onPick }: Props) {
  const sel = result.selection
  const maxNo = Math.max(...rows.map((r) => r.image_no))
  const byNo = new Map(rows.map((r) => [r.image_no, r]))
  const firstNo = Math.min(1, ...rows.map((r) => r.image_no)) // some exports number from 0
  const slots = Array.from({ length: maxNo - firstNo + 1 }, (_, i) => firstNo + i)
  const limit = limitOf(result)
  const maxBand = Math.max(0.01, limit ?? 0, ...rows.map((r) => r.banded_fraction ?? 0))
  const BAR = 44
  const sign = result.protocol.sign_convention === 'inverted' ? -1 : 1
  const hzOf = (n: number) => sign * (result.protocol.min_hz + (n - 1) * result.protocol.step_hz)

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('button.thumb'))
    const i = items.indexOf(document.activeElement as HTMLButtonElement)
    if (e.key === 'ArrowRight' && i < items.length - 1) { items[i + 1].focus(); e.preventDefault() }
    if (e.key === 'ArrowLeft' && i > 0) { items[i - 1].focus(); e.preventDefault() }
    if (e.key === 'Home' || e.key === 'End') { items[e.key === 'Home' ? 0 : items.length - 1]?.focus(); e.preventDefault() }
  }

  return (
    <div className="strip-wrap">
      <div className="row spread">
        <h2 className="headline">All offsets</h2>
        <span className="caption" role={picking ? 'status' : undefined}>
          {picking ? 'Pick the image you would choose' : 'Select an image to enlarge · ← → to move'}
        </span>
      </div>
      <div className="strip-scroll">
      <div className={`strip${picking ? ' pick' : ''}`} role="group" aria-label="Frequency offsets" onKeyDown={onKey}>
        {slots.map((n) => {
          const r = byNo.get(n)
          if (!r) {
            return (
              <div key={n} className="thumb missing" aria-label={`Image ${n} missing`}>
                <div className="frame" /><span className="lbl">{n}</span><span className="hz-lbl">missing</span>
              </div>
            )
          }
          const rec = !sel.abstain && n === sel.image_no
          const win = !sel.abstain && sel.window.includes(n)
          const cls = ['thumb', rec && 'rec', win && 'win', highlight.includes(n) && 'hl', picked === n && 'picked'].filter(Boolean).join(' ')
          return (
            <button key={n} className={cls} aria-pressed={picking ? picked === n : undefined}
                    aria-label={altFor(r, rec) + (win && !rec ? ', acceptable' : '')}
                    onClick={() => (picking ? onPick(n) : onOpen(n))}>
              <span className="frame" style={{ backgroundImage: `url(${r.image_png})` }} />
              <span className="lbl">{n}</span>
              <span className="hz-lbl">{fmtHz(hzOf(n))}</span>
            </button>
          )
        })}
      </div>
      <div className="bars" aria-hidden="true">
        {limit != null && <span className="bars-limit" style={{ bottom: `calc(1.25rem + ${(BAR * limit) / maxBand}px)` }} />}
        {slots.map((n) => {
          const b = byNo.get(n)?.banded_fraction
          return (
            <div key={n} className={b != null && limit != null && b > limit ? 'over' : ''}>
              <i style={{ height: b == null ? 0 : `${Math.max(2, (BAR * b) / maxBand)}px` }} />
              <span>{b == null ? '' : pct(b)}</span>
            </div>
          )
        })}
      </div>
      </div>
      <div className="legend caption">
        <span><i className="sw" style={{ background: 'var(--accent)' }} /> Recommended</span>
        <span><i className="sw" style={{ background: 'var(--ok)' }} /> Acceptable</span>
        <span><i className="sw" style={{ background: 'var(--band)' }} /> Heart muscle in a dark band{limit != null && `, solid when over the ${Math.round(limit * 100)}% limit`}</span>
        {limit != null && <span><i className="sw-limit" /> Banding limit</span>}
      </div>
    </div>
  )
}
