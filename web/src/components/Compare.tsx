import { useState } from 'react'
import type { AnalysisResult } from '../api/client'
import { comparison, favourText, verdict } from '../lib/compare'
import { fmtHz, num3, pct } from '../lib/format'
import { standing } from '../lib/report'
import { Viewer } from './Viewer'

const VIEWS = [
  { key: 'muscle', label: 'Muscle & banding' }, { key: 'regions', label: 'Three regions' }, { key: 'plain', label: 'Image only' },
] as const
type View = (typeof VIEWS)[number]['key']

const TONE = { Recommended: 'accent', Acceptable: 'ok', 'Ruled out': 'warn' } as const

/** The hearts a reader would want to compare, at the same crop: the pick next to the images it was weighed against. */
export function Compare({ result, onOpen }: { result: AnalysisResult; onOpen: (n: number) => void }) {
  const [view, setView] = useState<View>('muscle')
  const rows = comparison(result)
  if (rows.length < 2) return null
  const sel = result.selection
  const labels = result.segmentation?.labels_png ?? null
  const best = sel.abstain ? null : result.images.find((r) => r.image_no === sel.image_no) ?? null
  return (
    <section className="card section-card" aria-labelledby="h-compare">
      <div className="row spread">
        <h2 className="title" id="h-compare">{best ? 'The choice, side by side' : 'The leading images, side by side'}</h2>
        <div className="seg cmp-views" role="group" aria-label="What to show on the images">
          {VIEWS.filter((v) => v.key !== 'regions' || labels).map((v) => (
            <button key={v.key} aria-pressed={view === v.key} onClick={() => setView(v.key)}>{v.label}</button>
          ))}
        </div>
      </div>
      <ul className="cmp" style={{ '--n': rows.length } as React.CSSProperties}>
        {rows.map((r) => {
          const st = standing(r, result)
          const by = favourText(result, r.image_no)
          return (
            <li key={r.image_no}>
              <button className={`cmp-card${st === 'Recommended' ? ' rec' : ''}`} onClick={() => onOpen(r.image_no)}
                      aria-label={`Compare image ${r.image_no}, ${fmtHz(r.offset_hz)}: ${verdict(r, best, result)}. Open it larger.`}>
                <Viewer row={r} box={result.segmentation?.heart_box ?? null} layer={view === 'muscle' ? r.overlay_png : view === 'regions' ? labels : null} alt="" />
                <span className="cmp-head">
                  <b>Image {r.image_no}</b><span className="mono">{fmtHz(r.offset_hz)}</span>
                  {st && <span className={`pill ${TONE[st]}`}>{st}</span>}
                </span>
                <span className="cmp-verdict">{verdict(r, best, result)}</span>
                <span className="cmp-nums">
                  <span>Homogeneity<b>{num3(r.homogeneity)}</b></span>
                  <span>In a dark band<b>{pct(r.banded_fraction)}</b></span>
                </span>
                <span className="caption">{by ? `Favoured by ${by}` : 'Neighbouring offset'}</span>
              </button>
            </li>
          )
        })}
      </ul>
      {view === 'regions' && (
        <div className="legend caption">
          <span><i className="sw sw-lv" aria-hidden="true" /> LV blood pool</span>
          <span><i className="sw sw-myo" aria-hidden="true" /> LV heart muscle</span>
          <span><i className="sw sw-rv" aria-hidden="true" /> RV blood pool</span>
          <span>One outline is shared by all images. Only the heart muscle is scored.</span>
        </div>
      )}
    </section>
  )
}
