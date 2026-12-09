import { useMemo, useState } from 'react'
import { CircleHalf, Printer, Question, WarningCircle } from '@phosphor-icons/react'
import type { AnalysisResult, ImageRow } from '../api/client'
import { fmtHz, num3, pct } from '../lib/format'
import { Filmstrip } from './Filmstrip'
import { Sheet } from './Sheet'
import { Report } from './Report'
import { Evidence } from './Evidence'
import { Feedback } from './Feedback'
import { Curve } from './Curve'
import { DecisionCard } from './DecisionCard'

export function Layered({ row, overlay, alt }: { row: ImageRow; overlay: boolean; alt: string }) {
  return (
    <div className="layered">
      <img src={row.image_png} alt={alt} />
      {overlay && <img src={row.overlay_png} alt="" aria-hidden="true" />}
    </div>
  )
}

export function altFor(r: ImageRow, rec?: boolean) {
  return `Image ${r.image_no}, ${fmtHz(r.offset_hz)}` +
    (r.banded_fraction != null ? `, banding over heart ${pct(r.banded_fraction)}` : '') + (rec ? ', recommended' : '')
}

export function Result({ id, result }: { id: string; result: AnalysisResult }) {
  const sel = result.selection
  const rows = result.images
  const byNo = useMemo(() => new Map(rows.map((r) => [r.image_no, r])), [rows])
  const heroRow = (sel.image_no != null && byNo.get(sel.image_no)) || rows[Math.floor(rows.length / 2)]
  const [overlay, setOverlay] = useState(true)
  const [open, setOpen] = useState<number | null>(null)
  const [highlight, setHighlight] = useState<number[]>([])
  const [picking, setPicking] = useState(false)
  const [picked, setPicked] = useState<number | null>(null)
  const recommended = sel.abstain ? null : sel.image_no
  const neighbours = useMemo(() => {
    if (recommended == null) return []
    return rows.filter((r) => Math.abs(r.image_no - recommended) === 1 && r.banded_fraction != null)
      .sort((a, b) => (b.homogeneity ?? 0) - (a.homogeneity ?? 0))
  }, [rows, recommended])
  const pick = byNo.get(recommended ?? -1)

  return (
    <section className="screen" aria-labelledby="h-res">
      <div className="grid">
        <div className="card hero">
          <Layered row={heroRow} overlay={overlay} alt={altFor(heroRow, !sel.abstain)} />
          <div className="hud" aria-hidden="true">
            <span className="mono">IMG {String(heroRow.image_no).padStart(2, '0')} · {fmtHz(heroRow.offset_hz)}</span>
            {!sel.abstain && <span className="pill accent mono">recommended</span>}
          </div>
          <div className="toggles">
            <button className="toggle" aria-pressed={overlay} onClick={() => setOverlay(!overlay)}>
              <CircleHalf size={14} aria-hidden="true" /> Heart outline &amp; banding
            </button>
          </div>
        </div>

        <div className="card">
          {sel.abstain ? (
            <>
              <WarningCircle size={28} className="abstain-icon" weight="fill" aria-hidden="true" />
              <h1 className="display" id="h-res" style={{ fontSize: '2rem', marginTop: '.5rem' }}>Review manually</h1>
              <p className="muted">CineScout isn't confident enough to recommend an image.</p>
              <p><b>Reason:</b> {sel.abstain_reason}</p>
              <p className="caption">The images, report and measurements below are still shown for your review.</p>
            </>
          ) : (
            <>
              <span className="eyebrow">Recommended</span>
              <h1 className="display num" id="h-res">Image {sel.image_no}</h1>
              <div className="hz">
                {result.protocol.sign_confirmed && <span className="caption">Enter on scanner</span>}
                <span className="v num">{fmtHz(sel.offset_hz)}</span>
                {!result.protocol.sign_confirmed && (
                  <span className="tip">
                    <span className="pill warn" tabIndex={0} aria-describedby="sign-tip">
                      <Question size={12} aria-hidden="true" /> sign unconfirmed
                    </span>
                    <span role="tooltip" id="sign-tip">
                      The scanner's sign convention hasn't been confirmed. Use the image number, not the Hz value.
                    </span>
                  </span>
                )}
              </div>
              <div className="callout row" style={{ gap: '.4rem' }}>
                <span className="pill ok">Acceptable</span>
                {sel.window.length > 1 ? `Images ${sel.window[0]}–${sel.window[sel.window.length - 1]}` : `Only image ${sel.image_no}`}
              </div>
              <dl className="kv">
                <dt>Homogeneity over heart</dt><dd>{num3(pick?.homogeneity)}</dd>
                <dt>Heart muscle in a dark band</dt><dd>{pct(pick?.banded_fraction)}</dd>
                {neighbours[0] && (<><dt>Best neighbour (image {neighbours[0].image_no})</dt><dd>{num3(neighbours[0].homogeneity)}</dd></>)}
                <dt>Margin to next best</dt><dd>{sel.margin_to_next == null ? '—' : sel.margin_to_next.toFixed(3)}</dd>
              </dl>
              <Curve result={result} highlight={highlight} />
            </>
          )}
          <Feedback id={id} recommended={recommended} picking={picking} picked={picked}
                    onPickMode={() => { setPicking(true); setPicked(null) }}
                    onDone={() => { setPicking(false) }} />
        </div>
      </div>

      {result.decision && <DecisionCard d={result.decision} finalImage={recommended} />}

      <div className="card section-card">
      <Filmstrip rows={rows} result={result} highlight={highlight} picking={picking} picked={picked}
                 onOpen={(n) => setOpen(n)} onPick={(n) => setPicked(n)} />
      </div>

      <div className="grid-2">
        <div className="card section-card"><Report report={result.report} facts={result.facts} onHighlight={setHighlight} /></div>
        <div className="card section-card"><Evidence result={result} highlight={highlight} /></div>
      </div>

      <div className="row no-print" style={{ justifyContent: 'flex-end', marginTop: '1.5rem' }}>
        <button className="btn btn-plain" onClick={() => window.print()}>
          <Printer size={18} aria-hidden="true" /> Print report
        </button>
      </div>

      <Sheet rows={rows} index={open} recommended={recommended} onIndex={setOpen} />
    </section>
  )
}
