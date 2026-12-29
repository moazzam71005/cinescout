import { useState } from 'react'
import { Warning, WarningOctagon } from '@phosphor-icons/react'
import type { AnalysisResult } from '../api/client'
import { favourText } from '../lib/compare'
import { fmtHz, num3, pct } from '../lib/format'
import { limitOf, standing } from '../lib/report'

const TABS = ['metrics', 'nullmap', 'checks', 'versions'] as const
type Tab = (typeof TABS)[number]

const TONE = { Recommended: 'accent', Acceptable: 'ok', 'Ruled out': 'warn' } as const

/** A value with a bar behind it, so a column can be scanned without reading every number. */
function Meter({ value, max, text, limit, over }: { value: number | null | undefined; max: number; text: string; limit?: number | null; over?: boolean }) {
  const w = (v: number) => `${Math.min(100, (v / max) * 100)}%`
  return (
    <div className={`meter${over ? ' over' : ''}`}>
      <span>{text}</span>
      <div className="meter-bar" aria-hidden="true">
        {value != null && <i style={{ width: w(value) }} />}
        {limit != null && <b style={{ left: w(limit) }} />}
      </div>
    </div>
  )
}

export function Evidence({ result, highlight, onOpen }: { result: AnalysisResult; highlight: number[]; onOpen?: (n: number) => void }) {
  const [tab, setTab] = useState<Tab>('metrics')
  const sel = result.selection
  const nullTool = result.decision?.tools?.find((v) => v.key === 'nullmap' && v.enabled)
  const limit = limitOf(result)
  const maxBand = Math.max(0.01, (limit ?? 0) * 1.25, ...result.images.map((r) => r.banded_fraction ?? 0))
  const best = sel.abstain ? null : result.images.find((r) => r.image_no === sel.image_no) ?? null
  const labels: Record<Tab, string> = {
    metrics: 'Measurements', nullmap: 'Band-null map', checks: `Checks (${result.issues.length})`, versions: 'Versions',
  }

  return (
    <section aria-label="Evidence">
      <div className="seg" role="tablist" aria-label="Evidence">
        {TABS.map((t) => (
          <button key={t} role="tab" id={`tab-${t}`} aria-selected={tab === t} aria-controls={`panel-${t}`}
                  tabIndex={tab === t ? 0 : -1} onClick={() => setTab(t)}
                  onKeyDown={(e) => {
                    const i = TABS.indexOf(t)
                    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: -1 }[e.key]
                    if (to == null) return
                    e.preventDefault() // Home and End would scroll the page
                    const n = TABS[(to + TABS.length) % TABS.length]
                    setTab(n)
                    document.getElementById(`tab-${n}`)?.focus()
                  }}>
            {labels[t]}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'metrics' && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th scope="col">Image</th><th scope="col">Offset</th><th scope="col">Homogeneity ↑</th>
                  <th scope="col">In a dark band ↓</th><th scope="col">Band depth ↓</th><th scope="col">Distance to band null ↑</th>
                  <th scope="col" className="txt">Favoured by</th><th scope="col" className="txt">Result</th></tr>
              </thead>
              <tbody>
                {result.images.map((r) => {
                  const st = standing(r, result)
                  return (
                    <tr key={r.image_no}
                        className={[st === 'Recommended' && 'best', st === 'Ruled out' && 'out', highlight.includes(r.image_no) && 'hl'].filter(Boolean).join(' ')}>
                      <th scope="row">
                        {onOpen
                          ? <button className="linkish" aria-label={`Open image ${r.image_no}`} onClick={() => onOpen(r.image_no)}>{r.image_no}</button>
                          : r.image_no}
                      </th>
                      <td>{fmtHz(r.offset_hz)}</td>
                      <td><Meter value={r.homogeneity} max={1} text={num3(r.homogeneity)} /></td>
                      <td><Meter value={r.banded_fraction} max={maxBand} text={pct(r.banded_fraction)} limit={limit}
                                 over={limit != null && r.banded_fraction != null && r.banded_fraction > limit} /></td>
                      <td>{pct(r.trough_depth)}</td>
                      <td>{r.null_distance_hz == null ? '—' : `${r.null_distance_hz.toFixed(0)} Hz`}</td>
                      <td className="txt">{favourText(result, r.image_no).replace('every', 'Every')}</td>
                      <td className="txt">{st && <span className={`pill ${TONE[st]}`}>{st}</span>}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <p className="caption">
              Homogeneity = 1 − coefficient of variation over the heart muscle.{' '}
              {limit != null && `The dashed mark is the ${+(limit * 100).toFixed(1)}% banding limit; images over it are ruled out. `}
              {result.protocol.sign_confirmed
                ? 'Offsets are scanner values.'
                : 'Offsets follow the image order; the scanner values are unconfirmed.'}
            </p>
          </div>
        )}

        {tab === 'nullmap' && (
          result.null_map_png ? (
            <div className="map-row">
              <div className="map">
                <div className="card hero"><img src={result.null_map_png} alt="Band-null map: offset at which each pixel is darkest"
                                                style={{ width: '100%', display: 'block' }} /></div>
                <div className="scale" aria-hidden="true">
                  {best && Math.abs(best.offset_hz) <= 150 && <i style={{ left: `${((best.offset_hz + 150) / 300) * 100}%` }} />}
                </div>
                <div className="axis caption num"><span>−150 Hz</span><span>0</span><span>+150 Hz</span></div>
              </div>
              <div className="map-text">
                <h3 className="headline">Where the dark bands fall</h3>
                <p>For every pixel, the colour is the offset at which it is darkest, because a dark band passes through it there.</p>
                {best && <p>The mark on the scale is image {best.image_no}, {fmtHz(best.offset_hz)}. Heart muscle in that colour would be banded at this
                  offset{!!best.null_distance_hz && `; about 95% of it is at least ${Math.round(best.null_distance_hz)} Hz away`}.</p>}
                <p className="caption">
                  {nullTool ? `The band-null distance tool reads this map and favours image ${nullTool.image_no}.` : 'The band-null distance tool reads this map.'}
                </p>
              </div>
            </div>
          ) : <p className="muted">Not available: the heart muscle wasn't found.</p>
        )}

        {tab === 'checks' && (
          result.issues.length ? (
            <ul className="issues">
              {result.issues.map((i, k) => (
                <li key={k}>
                  {i.severity === 'block'
                    ? <WarningOctagon size={20} className="sev-block" weight="fill" aria-label="Blocking" />
                    : <Warning size={20} className="sev-warn" weight="fill" aria-label="Warning" />}
                  <div><b>{i.message}</b><div className="caption">{i.fix}</div></div>
                </li>
              ))}
            </ul>
          ) : <p className="muted">All checks passed.</p>
        )}

        {tab === 'versions' && (
          <dl className="kv" style={{ maxWidth: '30rem' }}>
            <dt>App</dt><dd>{result.versions.app}</dd>
            <dt>Selector</dt><dd>{result.versions.selector} · {result.versions.selector_hash}</dd>
            <dt>Segmentation</dt><dd>{result.versions.model}</dd>
            <dt>Report</dt><dd>{result.versions.report}</dd>
            <dt>Processing time</dt><dd>{Object.values(result.timings_s).reduce((a, b) => a + b, 0).toFixed(1)} s</dd>
          </dl>
        )}
      </div>
    </section>
  )
}
