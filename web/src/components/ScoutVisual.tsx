// Stylised frequency-scout "instrument": 13 short-axis frames whose dark bSSFP band moves
// with the offset, plus the homogeneity curve that picks the cleanest one.
// Drawn procedurally — illustrative only, no patient data.

const N = 13
const BEST = 7 // 0-based → image 8
const CELL = 64
const GAP = 8
const W = N * CELL + (N - 1) * GAP
const homog = (i: number) => 0.42 + 0.56 * Math.exp(-((i - BEST) ** 2) / 7)

function Frame({ i, x, best, uid = '' }: { i: number; x: number; best: boolean; uid?: string }) {
  const cx = x + CELL / 2
  const cy = CELL / 2
  // Two bands 60 px apart move with the offset: clear of the heart at the best image, through it 5 images away.
  const shift = (i - BEST) * 6
  const id = `body-${uid}${i}`
  return (
    <g className={`sv-frame${best ? ' best' : ''}`} style={{ ['--i' as string]: i }}>
      <defs>
        <clipPath id={id}><ellipse cx={cx} cy={cy + 2} rx={26} ry={22} /></clipPath>
      </defs>
      <rect x={x} y={0} width={CELL} height={CELL} rx={10} className="sv-bg" />
      <g clipPath={`url(#${id})`}>
        <ellipse cx={cx} cy={cy + 2} rx={26} ry={22} fill="#6e7783" />
        <ellipse cx={cx - 2} cy={cy + 1} rx={12} ry={11} fill="#3b424c" />
        <ellipse cx={cx - 2} cy={cy + 1} rx={7.5} ry={7} fill="#f1f4f8" />
        {[-30, 30].map((o) => (
          <path key={o} d={`M ${cx + shift + o - 6} -4 Q ${cx + shift + o + 8} ${cy} ${cx + shift + o - 6} ${CELL + 4}`}
                stroke="#020304" strokeWidth={4.5} fill="none" />
        ))}
      </g>
      {best && <ellipse cx={cx - 2} cy={cy + 1} rx={12.5} ry={11.5} className="sv-contour" />}
    </g>
  )
}

export function ScoutVisual({ scanning = false }: { scanning?: boolean }) {
  const H = 64
  const top = CELL + 26
  const pts = Array.from({ length: N }, (_, i) => {
    const x = i * (CELL + GAP) + CELL / 2
    const y = top + H - (homog(i) - 0.35) / 0.65 * H
    return [x, y] as const
  })
  const line = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const area = `${line} L${pts[N - 1][0]},${top + H} L${pts[0][0]},${top + H} Z`
  const winX0 = (BEST - 1) * (CELL + GAP) - GAP / 2
  const winX1 = (BEST + 2) * (CELL + GAP) - GAP / 2
  const [bx, by] = pts[BEST]

  return (
    <svg className={`scout-visual${scanning ? ' scanning' : ''}`} viewBox={`-8 -8 ${W + 16} ${top + H + 34}`}
         role="img" aria-label="Illustration: thirteen frequency offsets, the dark band moving across the heart, and a curve peaking at image 8">
      <defs>
        <linearGradient id="sv-area" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="var(--accent)" stopOpacity=".35" />
          <stop offset="1" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect x={winX0} y={-6} width={winX1 - winX0} height={top + H + 8} rx={12} className="sv-window" />
      {Array.from({ length: N }, (_, i) => <Frame key={i} i={i} x={i * (CELL + GAP)} best={i === BEST} />)}
      <path d={area} fill="url(#sv-area)" />
      <path d={line} className="sv-line" pathLength={1} />
      {[0.25, 0.5, 0.75].map((t) => (
        <line key={t} x1={0} x2={W} y1={top + H * t} y2={top + H * t} className="sv-grid" />
      ))}
      <circle cx={bx} cy={by} r={5} className="sv-peak" />
      <circle cx={bx} cy={by} r={11} className="sv-peak-ring" />
      {Array.from({ length: N }, (_, i) => (
        <text key={i} x={i * (CELL + GAP) + CELL / 2} y={top + H + 22} className={`sv-num${i === BEST ? ' best' : ''}`}>{i + 1}</text>
      ))}
      <rect className="sv-cursor" x={-3} y={-6} width={CELL + 6} height={CELL + 12} rx={12} />
    </svg>
  )
}

/** One offset, large: the frame CineScout recommends, with its heart outline. */
export function FeaturedFrame({ i = BEST }: { i?: number }) {
  return (
    <svg className="featured-frame" viewBox={`0 0 ${CELL} ${CELL}`} role="img" aria-label={`Illustration: image ${i + 1}, band clear of the heart`}>
      <Frame i={i} x={0} best={i === BEST} uid="f" />
    </svg>
  )
}
