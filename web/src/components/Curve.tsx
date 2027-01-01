import type { AnalysisResult } from '../api/client'

// Homogeneity across offsets: the shape behind the pick. Values are also in the Measurements table.
export function Curve({ result, highlight }: { result: AnalysisResult; highlight: number[] }) {
  const sel = result.selection
  const rows = result.images.filter((r) => r.homogeneity != null)
  const maxNo = Math.max(...result.images.map((r) => r.image_no))
  const firstNo = Math.min(1, ...result.images.map((r) => r.image_no)) // some exports number from 0
  if (rows.length < 2) return null
  const W = 320, H = 96, P = 6
  const x = (n: number) => P + ((n - firstNo) / Math.max(1, maxNo - firstNo)) * (W - 2 * P)
  const lo = Math.min(...rows.map((r) => r.homogeneity!)), hi = Math.max(...rows.map((r) => r.homogeneity!))
  const span = Math.max(0.05, hi - lo)
  const y = (h: number) => P + (1 - (h - lo) / span) * (H - 2 * P)
  const d = rows.map((r, i) => `${i ? 'L' : 'M'}${x(r.image_no).toFixed(1)},${y(r.homogeneity!).toFixed(1)}`).join(' ')
  const win = sel.abstain ? [] : sel.window
  const best = rows.find((r) => !sel.abstain && r.image_no === sel.image_no)
  const top = rows.reduce((a, r) => (r.homogeneity! > a.homogeneity! ? r : a)) // not always the pick: banding can rule it out

  return (
    <figure className="curve">
      <figcaption className="row spread caption">
        <span>Homogeneity by image</span>
        <span className="mono">{lo.toFixed(2)} – {hi.toFixed(2)}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H + 16}`} role="img"
           aria-label={`Homogeneity per image, highest at image ${top.image_no}.${best ? ` Recommended: image ${best.image_no}.` : ''} Exact values are in the Measurements tab.`}>
        {win.length > 0 && (
          <rect x={x(win[0]) - 6} y={0} width={x(win[win.length - 1]) - x(win[0]) + 12} height={H} rx={6} className="c-window" />
        )}
        {[0.25, 0.5, 0.75].map((t) => <line key={t} x1={0} x2={W} y1={H * t} y2={H * t} className="c-grid" />)}
        <path d={d} className="c-line" />
        {rows.map((r) => (
          <circle key={r.image_no} cx={x(r.image_no)} cy={y(r.homogeneity!)} r={highlight.includes(r.image_no) ? 4 : 2.2}
                  className={highlight.includes(r.image_no) ? 'c-hl' : 'c-pt'} />
        ))}
        {best && <circle cx={x(best.image_no)} cy={y(best.homogeneity!)} r={5} className="c-best" />}
        {[...new Set([firstNo, Math.ceil(maxNo / 2), maxNo])].map((n) => (
          <text key={n} x={x(n)} y={H + 13} className="c-axis">{n}</text>
        ))}
      </svg>
    </figure>
  )
}
