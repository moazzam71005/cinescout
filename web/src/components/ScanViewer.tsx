import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from 'react'
import { Pause, Play } from '@phosphor-icons/react'
import { demo, LAST, PICK, srcOf, SWEEP_MS, sweepAt, verdict } from '../lib/demo'
import { fmtHz, num3, pct } from '../lib/format'

const W = 600
const H = 74
const LO = 0.35
const HI = 0.86
const xy = demo.images.map((d, i) => [(i / LAST) * W, H - 8 - ((d.homogeneity - LO) / (HI - LO)) * (H - 16)] as const)
const line = xy.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join('')
const win = [demo.window[0] - 1, demo.window[demo.window.length - 1] - 1].map((i) => (i / LAST) * W)
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** A real scout under a slider. Moving it writes styles directly; React renders only when the nearest image changes. */
export function ScanViewer() {
  const root = useRef<HTMLDivElement>(null)
  const range = useRef<HTMLInputElement>(null)
  const imgs = useRef<(HTMLImageElement | null)[]>([])
  const pos = useRef(PICK)
  const touched = useRef(false)
  const [at, setAt] = useState(PICK)
  const [playing, setPlaying] = useState(false)
  const [outline, setOutline] = useState(true)
  const row = demo.images[at]
  const v = verdict(row)

  const place = useCallback((p: number) => {
    pos.current = p
    const lo = Math.floor(p)
    imgs.current.forEach((el, i) => { if (el) el.style.opacity = i === lo ? '1' : i === lo + 1 ? String(p - lo) : '0' })
    root.current?.style.setProperty('--at', String(p / LAST))
    if (range.current) range.current.value = String(p)
    setAt(Math.round(p))
  }, [])

  // One sweep when all images are in, unless the visitor got there first.
  useEffect(() => {
    if (reduced()) return
    let gone = false
    Promise.all(imgs.current.map((el) => el?.decode?.())).then(() => { if (!gone && !touched.current) setPlaying(true) }, () => {})
    return () => { gone = true }
  }, [])

  useEffect(() => {
    if (!playing) return
    let raf = 0
    let t0 = 0
    const tick = (t: number) => {
      t0 ||= t
      if (t - t0 >= SWEEP_MS) { place(PICK); setPlaying(false); return }
      place(sweepAt(t - t0))
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    const seen = new IntersectionObserver(([e]) => { if (!e.isIntersecting) { place(PICK); setPlaying(false) } })
    if (root.current) seen.observe(root.current)
    return () => { cancelAnimationFrame(raf); seen.disconnect() }
  }, [playing, place])

  const take = (p: number) => { touched.current = true; setPlaying(false); place(p) }
  const settle = () => take(Math.round(pos.current)) // only the 13 acquired images have measurements
  const keys = (e: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]
    const to = e.key === 'Home' ? 0 : e.key === 'End' ? LAST : step ? Math.round(pos.current) + step : null
    if (to == null) return
    e.preventDefault()
    take(Math.min(LAST, Math.max(0, to)))
  }
  const toggle = () => { touched.current = true; if (playing) settle(); else setPlaying(true) }

  return (
    <div className="sv" ref={root} style={{ '--at': PICK / LAST } as CSSProperties}>
      <div className="sv-stage">
        <div className="sv-scan">
          {demo.images.map((d, i) => (
            <img key={d.no} ref={(el) => { imgs.current[i] = el }} src={srcOf(d.no)} width={520} height={640} alt=""
                 style={{ opacity: i === PICK ? 1 : 0 }} fetchPriority={i === PICK ? 'high' : 'low'} decoding="async" />
          ))}
          <svg viewBox={`0 0 ${demo.width} ${demo.height}`} aria-hidden="true">
            <path className="sv-dark" d={row.dark} />
            {outline && <><path className="sv-outline" d={demo.epi} /><path className="sv-outline" d={demo.endo} /></>}
          </svg>
        </div>
        <div className="sv-top">
          <p className="sv-hz"><span>Image {row.no} of {demo.images.length}</span><b className="mono">{fmtHz(row.hz)}</b></p>
          <div className="sv-tools">
            <button className="sv-tool" aria-pressed={outline} onClick={() => setOutline(!outline)}>Outline</button>
            <button className="sv-tool" onClick={toggle}>
              {playing ? <Pause size={13} weight="fill" aria-hidden="true" /> : <Play size={13} weight="fill" aria-hidden="true" />}
              {playing ? 'Pause' : 'Sweep'}
            </button>
          </div>
        </div>
        <dl className="sv-read">
          <div><dt>Homogeneity</dt><dd className="mono">{num3(row.homogeneity)}</dd></div>
          <div><dt><i className="sv-key" aria-hidden="true" />Muscle in a dark band</dt><dd className="mono">{pct(row.banded)}</dd></div>
          <div className={`sv-verdict ${v.tone}`}><dt>CineScout</dt><dd>{v.text}</dd></div>
        </dl>
      </div>

      <div className="sv-curve">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
          <rect className="sv-win" x={win[0]} width={win[1] - win[0]} y="0" height={H} />
          <path className="sv-area" d={`${line}L${W} ${H}L0 ${H}Z`} />
          <path className="sv-path" d={line} />
        </svg>
        {xy.map(([x, y], i) => (
          <i key={demo.images[i].no} className={`sv-dot${i === PICK ? ' pick' : ''}`} style={{ left: `${(x / W) * 100}%`, top: y }} aria-hidden="true" />
        ))}
        <div className="sv-rail" aria-hidden="true"><i /></div>
        <input ref={range} type="range" min={0} max={LAST} step={0.01} defaultValue={PICK}
               aria-label="Frequency offset" aria-valuetext={`Image ${row.no}, ${fmtHz(row.hz)}, ${v.text}`}
               onChange={(e) => take(Number(e.target.value))} onPointerUp={settle} onKeyDown={keys} />
      </div>
      <div className="sv-axis mono" aria-hidden="true">
        <span>{fmtHz(demo.images[0].hz)}</span><span>{fmtHz(demo.images[LAST].hz)}</span>
        <b style={{ left: `${(PICK / LAST) * 100}%` }}>{fmtHz(demo.images[PICK].hz)}</b>
      </div>
    </div>
  )
}
