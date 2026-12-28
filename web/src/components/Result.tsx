import { useMemo, useState } from 'react'
import { CircleHalf, Question, Warning, WarningCircle } from '@phosphor-icons/react'
import type { AnalysisResult } from '../api/client'
import { altFor, fmtHz, num3, pct } from '../lib/format'
import { cautions } from '../lib/report'
import { Filmstrip } from './Filmstrip'
import { Layered } from './Layered'
import { Sheet } from './Sheet'
import { PrintReport } from './PrintReport'
import { Report } from './Report'
import { Evidence } from './Evidence'
import { ScannerAdvice } from './ScannerAdvice'
import { Feedback } from './Feedback'
import { Compare } from './Compare'
import { Curve } from './Curve'
import { Walkthrough } from './Walkthrough'

/** Upload warnings, where they are seen before the answer is used. Skipped files need no action, so they stay under Checks. */
function Cautions({ issues }: { issues: AnalysisResult['issues'] }) {
  const list = cautions(issues)
  if (!list.length) return null
  return (
    <div className="alert warn" role="note" aria-label="Check before you use this result">
      <Warning size={20} weight="fill" aria-hidden="true" />
      <div>
        {list.map((i) => <div key={i.code}><b>{i.message}</b><span className="callout muted">{i.fix}</span></div>)}
      </div>
    </div>
  )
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
                      <Question size={12} aria-hidden="true" /> Hz unconfirmed
                    </span>
                    <span role="tooltip" id="sign-tip">
                      The Hz values of this series aren't confirmed. Use the image number, not the Hz value.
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
                {sel.margin_to_next != null && (<><dt>Margin to next best</dt><dd>{sel.margin_to_next.toFixed(3)}</dd></>)}
              </dl>
              <Curve result={result} highlight={highlight} />
            </>
          )}
          <Feedback id={id} recommended={recommended} picking={picking} picked={picked}
                    onPickMode={() => { setPicking(true); setPicked(null) }}
                    onCancel={() => { setPicking(false); setPicked(null) }}
                    onDone={() => { setPicking(false) }} />
        </div>
      </div>

      <Cautions issues={result.issues} />

      {result.advice && result.advice.level !== 'none' && <ScannerAdvice advice={result.advice} />}

      <div className="card section-card">
      <Filmstrip rows={rows} result={result} highlight={highlight} picking={picking} picked={picked}
                 onOpen={(n) => setOpen(n)} onPick={(n) => setPicked(n)} />
      </div>

      <Compare result={result} onOpen={setOpen} />

      <div className="card section-card"><Report report={result.report} facts={result.facts} onHighlight={setHighlight} abstained={sel.abstain} /></div>
      <div className="card section-card"><Evidence result={result} highlight={highlight} onOpen={setOpen} /></div>

      <Walkthrough result={result} />

      {result.advice?.level === 'none' && <ScannerAdvice advice={result.advice} />}

      <PrintReport result={result} />
      <Sheet rows={rows} index={open} recommended={recommended} onIndex={setOpen} />
    </section>
  )
}
