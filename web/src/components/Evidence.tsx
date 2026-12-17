import { useState } from 'react'
import { Warning, WarningOctagon } from '@phosphor-icons/react'
import type { AnalysisResult } from '../api/client'
import { fmtHz, num3, pct } from '../lib/format'

const TABS = ['metrics', 'nullmap', 'checks', 'versions'] as const
type Tab = (typeof TABS)[number]

export function Evidence({ result, highlight }: { result: AnalysisResult; highlight: number[] }) {
  const [tab, setTab] = useState<Tab>('metrics')
  const sel = result.selection
  const nullTool = result.decision?.tools?.find((v) => v.key === 'nullmap' && v.enabled)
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
                    if (e.key === 'ArrowRight') { const n = TABS[(i + 1) % TABS.length]; setTab(n); document.getElementById(`tab-${n}`)?.focus() }
                    if (e.key === 'ArrowLeft') { const n = TABS[(i + TABS.length - 1) % TABS.length]; setTab(n); document.getElementById(`tab-${n}`)?.focus() }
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
                  <th scope="col">In a dark band ↓</th><th scope="col">Band depth ↓</th><th scope="col">Distance to band null ↑</th></tr>
              </thead>
              <tbody>
                {result.images.map((r) => (
                  <tr key={r.image_no}
                      className={[!sel.abstain && r.image_no === sel.image_no && 'best', highlight.includes(r.image_no) && 'hl'].filter(Boolean).join(' ')}>
                    <td>{r.image_no}{!sel.abstain && sel.window.includes(r.image_no) ? ' ✓' : ''}</td>
                    <td>{fmtHz(r.offset_hz)}</td>
                    <td>{num3(r.homogeneity)}</td>
                    <td>{pct(r.banded_fraction)}</td>
                    <td>{pct(r.trough_depth)}</td>
                    <td>{r.null_distance_hz == null ? '—' : `${r.null_distance_hz.toFixed(0)} Hz`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="caption">
              ✓ = acceptable window. Homogeneity = 1 − coefficient of variation over the heart muscle.{' '}
              {result.protocol.sign_confirmed
                ? 'Offsets are scanner values.'
                : 'Offsets follow the image order; the scanner values are unconfirmed.'}
            </p>
          </div>
        )}

        {tab === 'nullmap' && (
          result.null_map_png ? (
            <div>
              <div className="card hero map"><img src={result.null_map_png} alt="Band-null map: offset at which each pixel is darkest"
                                                   style={{ width: '100%', display: 'block' }} /></div>
              <div className="scale" aria-hidden="true" />
              <div className="axis caption num map"><span>−150 Hz</span><span>0</span><span>+150 Hz</span></div>
              <p className="caption" style={{ maxWidth: '38rem' }}>
                For every pixel, the offset at which it is darkest (where a dark band passes through it). Pixels near the
                recommended offset's colour would be banded at that offset.{' '}
                {nullTool ? `The band-null distance tool reads this map and favours image ${nullTool.image_no}.` : 'The band-null distance tool reads this map.'}
              </p>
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
