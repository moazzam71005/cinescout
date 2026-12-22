import { useState } from 'react'
import { CircleHalf } from '@phosphor-icons/react'
import type { AnalysisResult } from '../api/client'
import { comparison, favouredBy, verdict } from '../lib/compare'
import { fmtHz, num3, pct } from '../lib/format'
import { toolsOf } from '../lib/markers'
import { standing } from '../lib/report'
import { Viewer } from './Viewer'

const TONE = { Recommended: 'accent', Acceptable: 'ok', 'Ruled out': 'warn' } as const

/** The hearts a reader would want to compare, at the same crop: the pick next to the images it was weighed against. */
export function Compare({ result, onOpen }: { result: AnalysisResult; onOpen: (n: number) => void }) {
  const [overlay, setOverlay] = useState(true)
  const rows = comparison(result)
  if (rows.length < 2) return null
  const sel = result.selection
  const best = sel.abstain ? null : result.images.find((r) => r.image_no === sel.image_no) ?? null
  const tools = result.decision ? toolsOf(result.decision).filter((t) => t.enabled).length : 0
  return (
    <section className="card section-card" aria-labelledby="h-compare">
      <div className="row spread">
        <h2 className="title" id="h-compare">{best ? 'The choice, side by side' : 'The leading images, side by side'}</h2>
        <button className="toggle" aria-pressed={overlay} onClick={() => setOverlay(!overlay)}>
          <CircleHalf size={14} aria-hidden="true" /> Outline &amp; banding
        </button>
      </div>
      <ul className="cmp" style={{ '--n': rows.length } as React.CSSProperties}>
        {rows.map((r) => {
          const st = standing(r, result)
          const by = favouredBy(result, r.image_no)
          return (
            <li key={r.image_no}>
              <button className={`cmp-card${st === 'Recommended' ? ' rec' : ''}`} onClick={() => onOpen(r.image_no)}
                      aria-label={`Compare image ${r.image_no}, ${fmtHz(r.offset_hz)}: ${verdict(r, best, result)}. Open it larger.`}>
                <Viewer row={r} box={result.segmentation?.heart_box ?? null} layer={overlay ? r.overlay_png : null} alt="" />
                <span className="cmp-head">
                  <b>Image {r.image_no}</b><span className="mono">{fmtHz(r.offset_hz)}</span>
                  {st && <span className={`pill ${TONE[st]}`}>{st}</span>}
                </span>
                <span className="cmp-verdict">{verdict(r, best, result)}</span>
                <span className="cmp-nums">
                  <span>Homogeneity<b>{num3(r.homogeneity)}</b></span>
                  <span>In a dark band<b>{pct(r.banded_fraction)}</b></span>
                </span>
                <span className="caption">{by.length > 1 && by.length === tools ? 'Favoured by every tool' : by.length ? `Favoured by: ${by.join(', ')}` : 'Neighbouring offset'}</span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
