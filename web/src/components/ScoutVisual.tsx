// Schematic bSSFP short-axis slice (mid-ventricle) and the 13-offset scout strip.
// Drawn procedurally — not patient data. Each frame shares one anatomy; only the
// off-resonance bands move with the offset, as they do on the scanner.
import { useId } from 'react'

const N = 13
const BEST = 7 // 0-based → image 8
const CELL = 64
const GAP = 8
const W = N * CELL + (N - 1) * GAP
// Organic outlines (no perfect circles): LV epicardium, LV endocardium, RV cavity.
const EPI = 'M 54 38.6 C 62 38.4, 67.4 44, 67 51.5 C 66.6 58.8, 61 63.6, 53.6 63.3 C 46 63, 40.8 57.6, 41 50.6 C 41.2 43.6, 46.4 38.8, 54 38.6 Z'
const ENDO = 'M 54.8 43.8 C 59.4 43.7, 62.3 47, 62.1 51.2 C 61.9 55.4, 58.8 58.3, 54.5 58.1 C 50.2 57.9, 47.2 54.8, 47.4 50.7 C 47.6 46.6, 50.6 43.9, 54.8 43.8 Z'
const RV = 'M 52 39 C 42 36.5, 30 40, 29 49.8 C 28.2 58.5, 37 63.5, 50 62.5 Z'
const homog = (i: number) => 0.42 + 0.56 * Math.exp(-((i - BEST) ** 2) / 7)

/** Shared <defs>: body clip, soft-tissue blur and MR noise. */
function Defs({ p }: { p: string }) {
  return (
    <defs>
      <clipPath id={`${p}body`}><ellipse cx="50" cy="53" rx="45" ry="35" /></clipPath>
      <filter id={`${p}soft`} x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="0.45" /></filter>
      <filter id={`${p}noise`} x="0" y="0" width="100%" height="100%">
        <feTurbulence type="fractalNoise" baseFrequency="1.4" numOctaves="2" seed="7" />
        <feColorMatrix type="saturate" values="0" />
        <feComponentTransfer><feFuncA type="table" tableValues="0 .22" /></feComponentTransfer>
      </filter>
    </defs>
  )
}

/** One offset as a 100×100 slice. `band` is the off-resonance band shift in slice units. */
function Slice({ p, band, contour }: { p: string; band: number; contour?: boolean }) {
  const stripe = (x: number) => `M ${x - 4} 14 C ${x + 6} 34, ${x - 6} 62, ${x + 5} 92`
  return (
    <>
      <rect width="100" height="100" fill="#000" />
      <g clipPath={`url(#${p}body)`}>
        <g filter={`url(#${p}soft)`}>
          {/* subcutaneous fat (bright on bSSFP) and chest wall */}
          <ellipse cx="50" cy="53" rx="45" ry="35" fill="#a9aeb4" />
          <ellipse cx="50" cy="54" rx="41.5" ry="31.5" fill="#5f656d" />
          {/* lungs */}
          <path d="M 13 52 C 12 34, 22 26, 33 30 C 38 34, 36 52, 34 66 C 28 74, 16 70, 13 52 Z" fill="#0c0e11" />
          <path d="M 87 50 C 88 33, 78 26, 67 29 C 61 33, 63 50, 66 64 C 72 73, 85 68, 87 50 Z" fill="#0c0e11" />
          {/* liver edge, spine with CSF, descending aorta */}
          <path d="M 20 70 C 28 80, 40 84, 44 84 L 36 88 C 28 86, 20 80, 20 70 Z" fill="#7c828a" />
          <ellipse cx="51" cy="77" rx="6.5" ry="5.5" fill="#6d737a" />
          <ellipse cx="51" cy="84" rx="2.6" ry="2.2" fill="#d6dbe0" />
          <circle cx="61.5" cy="72" r="3.6" fill="#e8ebef" />
          {/* pericardial fat */}
          <ellipse cx="48" cy="51" rx="21" ry="18" fill="#8d939a" />
          {/* RV: bright crescent with thin free wall */}
          <path d={RV} fill="#e3e7ec" stroke="#3a4048" strokeWidth="1.1" />
          {/* LV myocardium, blood pool, papillary muscles */}
          <path d={EPI} fill="#3a4048" />
          <path d={ENDO} fill="#f2f4f7" />
          <ellipse cx="58.3" cy="47.2" rx="1.9" ry="1.5" fill="#4b5159" />
          <ellipse cx="56.4" cy="55.8" rx="1.8" ry="1.6" fill="#4b5159" />
          {/* off-resonance bands */}
          {[-40, 40].map((o) => (
            <path key={o} d={stripe(50 + band + o)} stroke="#020304" strokeWidth="3.2" fill="none" />
          ))}
        </g>
        <rect width="100" height="100" filter={`url(#${p}noise)`} />
      </g>
      {contour && (
        <g fill="none" stroke="var(--contour)" strokeWidth=".55">
          <path d={EPI} />
          <path d={ENDO} />
        </g>
      )}
    </>
  )
}

const bandFor = (i: number) => (i - BEST) * 8

export function ScoutVisual({ scanning = false }: { scanning?: boolean }) {
  const p = useId().replace(/:/g, '')
  const H = 64
  const top = CELL + 26
  const pts = Array.from({ length: N }, (_, i) => {
    const x = i * (CELL + GAP) + CELL / 2
    const y = top + H - ((homog(i) - 0.35) / 0.65) * H
    return [x, y] as const
  })
  const line = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const winX0 = (BEST - 1) * (CELL + GAP) - GAP / 2
  const winX1 = (BEST + 2) * (CELL + GAP) - GAP / 2
  const [bx, by] = pts[BEST]

  return (
    <svg className={`scout-visual${scanning ? ' scanning' : ''}`} viewBox={`-8 -8 ${W + 16} ${top + H + 34}`}
         role="img" aria-label="Schematic: thirteen frequency offsets of one short-axis slice; the dark bands move with the offset, and homogeneity peaks at image 8">
      <Defs p={p} />
      <rect x={winX0} y={-6} width={winX1 - winX0} height={top + H + 8} rx={10} className="sv-window" />
      {Array.from({ length: N }, (_, i) => (
        <svg key={i} x={i * (CELL + GAP)} y={0} width={CELL} height={CELL} viewBox="0 0 100 100">
          <Slice p={p} band={bandFor(i)} />
        </svg>
      ))}
      <rect x={BEST * (CELL + GAP) - 2} y={-2} width={CELL + 4} height={CELL + 4} rx={5} className="sv-best" />
      {[0.25, 0.5, 0.75].map((t) => (
        <line key={t} x1={0} x2={W} y1={top + H * t} y2={top + H * t} className="sv-grid" />
      ))}
      <path d={line} className="sv-line" />
      {pts.map(([x, y], i) => i !== BEST && <circle key={i} cx={x} cy={y} r={2.5} className="sv-pt" />)}
      <circle cx={bx} cy={by} r={4.5} className="sv-peak" />
      {Array.from({ length: N }, (_, i) => (
        <text key={i} x={i * (CELL + GAP) + CELL / 2} y={top + H + 22} className={`sv-num${i === BEST ? ' best' : ''}`}>{i + 1}</text>
      ))}
      {scanning && <rect className="sv-cursor" x={-3} y={-3} width={CELL + 6} height={CELL + 6} rx={7} />}
    </svg>
  )
}

/** One offset, large, with the left-ventricular contour CineScout measures inside. */
export function FeaturedFrame({ i = BEST }: { i?: number }) {
  const p = useId().replace(/:/g, '')
  return (
    <svg className="featured-frame" viewBox="14 17 72 72" role="img"
         aria-label={`Schematic short-axis slice, image ${i + 1}: the bands fall outside the heart`}>
      <Defs p={p} />
      <Slice p={p} band={bandFor(i)} contour />
    </svg>
  )
}
