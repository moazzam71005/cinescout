import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft, ArrowRight, Brain, CaretLeft, CaretRight, ChartLineUp, CheckCircle, FileMagnifyingGlass, GitFork,
  Heart, Pause, Play, Prohibit,
} from '@phosphor-icons/react'
import type { AnalysisResult, Decision, ImageRow } from '../api/client'
import { fmtHz, num3, pct } from '../lib/format'

// "How CineScout got here": the finished analysis, replayed step by step. Nothing is recomputed;
// every panel reads the result the server already returned, so processing stays as fast as before.

type Step = { key: string; n: number; label: string; icon: typeof Heart }
const STEPS: Step[] = [
  { key: 'read', n: 1, label: 'Read', icon: FileMagnifyingGlass },
  { key: 'heart', n: 2, label: 'Segment the LV', icon: Heart },
  { key: 'measure', n: 3, label: 'Measure', icon: ChartLineUp },
  { key: 'vote', n: 4, label: 'Tools vote', icon: GitFork },
  { key: 'decide', n: 5, label: 'Check & arbitrate', icon: Brain },
  { key: 'report', n: 6, label: 'Verified report', icon: CheckCircle },
]

const STATUS: Record<string, { label: string; tone: 'ok' | 'warn' | 'neutral'; text: string }> = {
  consensus: { label: 'Tools agree', tone: 'ok', text: 'Every tool picked the same image, so no arbitration was needed.' },
  plateau: { label: 'Neighbouring images', tone: 'ok', text: 'The tools picked adjacent images on a flat plateau, so no arbitration was needed.' },
  borderline: { label: 'Borderline banding', tone: 'warn', text: 'The most even image still had heart muscle in a dark band, so the decision went to arbitration.' },
  divergent: { label: 'Tools disagree', tone: 'warn', text: 'The tools picked images more than one step apart, so the decision went to arbitration.' },
  single: { label: 'One tool only', tone: 'neutral', text: 'Only one tool produced a vote.' },
  none: { label: 'Not applicable', tone: 'neutral', text: 'No tool could vote because the myocardium was not found.' },
}
const ROUTE: Record<string, string> = {
  deterministic: 'Not needed',
  llm: 'LLM arbitrated',
  llm_unavailable: 'Needed, not configured',
  llm_rejected: 'Rejected by audit',
  llm_error: 'LLM unavailable',
}
const strip = (s: string) => s.replace(/\s*\[F\d+(?:\s*,\s*F\d+)*\]/g, '')

export function Walkthrough({ result }: { result: AnalysisResult }) {
  const rows = result.images
  const sel = result.selection
  const seg = result.segmentation ?? null
  const recommended = sel.abstain ? null : sel.image_no
  const [step, setStep] = useState(0)
  const [cur, setCur] = useState<number>(recommended ?? rows[Math.floor(rows.length / 2)]?.image_no ?? 1)
  const [playing, setPlaying] = useState(false)
  const [zoom, setZoom] = useState(true)
  const [layer, setLayer] = useState<'labels' | 'agreement' | 'outline'>('labels')
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const idx = Math.max(0, rows.findIndex((r) => r.image_no === cur))
  const row = rows[idx]
  const limit = useMemo(() => {
    const v = result.facts.find((x) => x.kind === 'rule')?.value
    return typeof v === 'number' ? v : 0.08
  }, [result.facts])

  useEffect(() => {
    if (!playing) return
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { setPlaying(false); return }
    const t = setInterval(() => setCur((c) => {
      const i = rows.findIndex((r) => r.image_no === c)
      return rows[(i + 1) % rows.length].image_no
    }), 420)
    return () => clearInterval(t)
  }, [playing, rows])

  const go = (i: number) => {
    const n = (i + STEPS.length) % STEPS.length
    setStep(n)
    tabs.current[n]?.focus()
  }
  const S = STEPS[step]
  const showViewer = S.key !== 'report' && S.key !== 'read'

  return (
    <section className="card section-card walk" aria-labelledby="h-walk">
      <div className="row spread walk-head">
        <div>
          <h2 className="headline" id="h-walk">How CineScout got here</h2>
          <p className="caption">Replay of this analysis, step by step. Nothing is recomputed.</p>
        </div>
        <div className="row walk-nav">
          <button className="btn btn-plain btn-sm" onClick={() => go(step - 1)} disabled={step === 0} aria-label="Previous step">
            <ArrowLeft size={16} aria-hidden="true" />
          </button>
          <button className="btn btn-plain btn-sm" onClick={() => go(step + 1)} disabled={step === STEPS.length - 1} aria-label="Next step">
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="walk-rail" role="tablist" aria-label="Pipeline steps"
           onKeyDown={(e) => {
             if (e.key === 'ArrowRight') { e.preventDefault(); go(step + 1) }
             if (e.key === 'ArrowLeft') { e.preventDefault(); go(step - 1) }
           }}>
        {STEPS.map((s, i) => (
          <button key={s.key} ref={(el) => { tabs.current[i] = el }} role="tab" id={`wt-${s.key}`}
                  aria-selected={i === step} aria-controls="wp" tabIndex={i === step ? 0 : -1}
                  className={`walk-tab${i < step ? ' done' : ''}`} onClick={() => setStep(i)}>
            <span className="walk-n mono">{s.n}</span>
            <s.icon size={16} aria-hidden="true" />
            <span className="walk-lbl">{s.label}</span>
          </button>
        ))}
      </div>

      <div className={`walk-body${showViewer ? '' : ' single'}`} role="tabpanel" id="wp" aria-labelledby={`wt-${S.key}`}>
        {showViewer && row && (
          <figure className="walk-viewer">
            <div className="viewer-box">
            <Viewer row={row} box={zoom ? seg?.heart_box ?? null : null}
                    layer={S.key === 'heart'
                      ? (layer === 'labels' ? seg?.labels_png ?? row.overlay_png : layer === 'agreement' ? seg?.agreement_png ?? null : row.overlay_png)
                      : row.overlay_png}
                    alt={`Image ${row.image_no}, ${fmtHz(row.offset_hz)}`} />
            <div className="hud" aria-hidden="true">
              <span className="mono">IMG {String(row.image_no).padStart(2, '0')} · {fmtHz(row.offset_hz)}</span>
              {row.image_no === recommended && <span className="pill accent mono">recommended</span>}
            </div>
            <div className="walk-viewer-tools">
              {seg?.heart_box && (
                <button className="toggle" aria-pressed={zoom} onClick={() => setZoom(!zoom)}>Zoom to heart</button>
              )}
              {S.key === 'heart' && (seg?.labels_png || seg?.agreement_png) && (
                <div className="seg" role="group" aria-label="Layer">
                  {seg?.labels_png && <button className="toggle" aria-pressed={layer === 'labels'} onClick={() => setLayer('labels')}>Segmentation</button>}
                  {seg?.agreement_png && <button className="toggle" aria-pressed={layer === 'agreement'} onClick={() => setLayer('agreement')}>Agreement</button>}
                  <button className="toggle" aria-pressed={layer === 'outline'} onClick={() => setLayer('outline')}>Myocardium outline</button>
                </div>
              )}
            </div>
            </div>
            <Scrubber rows={rows} cur={cur} recommended={recommended} playing={playing}
                      onChange={(n) => { setPlaying(false); setCur(n) }} onPlay={() => setPlaying(!playing)} />
          </figure>
        )}

        <div className="walk-panel">
          {S.key === 'read' && <ReadPanel result={result} />}
          {S.key === 'heart' && <HeartPanel result={result} cur={cur} onPick={setCur} layer={layer} />}
          {S.key === 'measure' && <MeasurePanel result={result} row={row} cur={cur} onPick={setCur} limit={limit} />}
          {S.key === 'vote' && <VotePanel result={result} cur={cur} onPick={setCur} />}
          {S.key === 'decide' && <DecidePanel result={result} cur={cur} onPick={setCur} limit={limit} />}
          {S.key === 'report' && <ReportPanel result={result} />}
          <div className="row walk-foot">
            {result.timings_s[TIMING[S.key]] != null && (
              <span className="caption walk-t">Server time for this stage: <span className="mono">{fmtS(result.timings_s[TIMING[S.key]])}</span></span>
            )}
            {step < STEPS.length - 1 && (
              <button className="btn btn-plain btn-sm" onClick={() => go(step + 1)}>
                Next: {STEPS[step + 1].label} <ArrowRight size={14} aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}

const TIMING: Record<string, string> = {
  read: 'reading', heart: 'segmenting', measure: 'measuring', vote: 'selecting', decide: 'selecting', report: 'explaining',
}
const fmtS = (s: number) => (s < 1 ? `${Math.round(s * 1000)} ms` : `${s.toFixed(1)} s`)

// ------------------------------------------------------------------ viewer + scrubber

function Viewer({ row, box, layer, alt }: { row: ImageRow; box: number[] | null; layer: string | null; alt: string }) {
  const style = box
    ? { width: `${100 / (box[2] - box[0])}%`, transform: `translate(${-box[0] * 100}%, ${-box[1] * 100}%)` }
    : undefined
  return (
    <div className={`viewer${box ? ' zoomed' : ''}`}>
      <div className="layered" style={style}>
        <img src={row.image_png} alt={alt} />
        {layer && <img src={layer} alt="" aria-hidden="true" />}
      </div>
    </div>
  )
}

function Scrubber({ rows, cur, recommended, playing, onChange, onPlay }: {
  rows: ImageRow[]; cur: number; recommended: number | null; playing: boolean
  onChange: (n: number) => void; onPlay: () => void
}) {
  const i = Math.max(0, rows.findIndex((r) => r.image_no === cur))
  return (
    <div className="scrub">
      <button className="btn btn-plain btn-sm" onClick={onPlay} aria-label={playing ? 'Pause sweep' : 'Play sweep through offsets'}>
        {playing ? <Pause size={14} weight="fill" aria-hidden="true" /> : <Play size={14} weight="fill" aria-hidden="true" />}
      </button>
      <button className="btn btn-plain btn-sm" aria-label="Previous image" disabled={i === 0} onClick={() => onChange(rows[i - 1].image_no)}>
        <CaretLeft size={14} aria-hidden="true" />
      </button>
      <div className="scrub-track">
        <input type="range" min={0} max={rows.length - 1} step={1} value={i}
               aria-label="Image" aria-valuetext={`Image ${rows[i].image_no}, ${fmtHz(rows[i].offset_hz)}`}
               onChange={(e) => onChange(rows[Number(e.target.value)].image_no)} />
        <div className="scrub-ticks" aria-hidden="true">
          {rows.map((r) => (
            <span key={r.image_no} className={`${r.image_no === recommended ? 'rec' : ''}${r.image_no === cur ? ' on' : ''}`}>
              {r.image_no}
            </span>
          ))}
        </div>
      </div>
      <button className="btn btn-plain btn-sm" aria-label="Next image" disabled={i === rows.length - 1} onClick={() => onChange(rows[i + 1].image_no)}>
        <CaretRight size={14} aria-hidden="true" />
      </button>
    </div>
  )
}

// ------------------------------------------------------------------ chart

type Marker = { image_no: number; label: string; tone: 'accent' | 'ok' | 'band' | 'warn' }
function Chart({ rows, value, kind, cur, onPick, label, fmt, limit, window: win, markers = [], dim, height = 120 }: {
  rows: ImageRow[]; value: (r: ImageRow) => number | null | undefined; kind: 'line' | 'bar'
  cur: number; onPick: (n: number) => void; label: string; fmt: (v: number) => string
  limit?: { v: number; label: string }; window?: number[]; markers?: Marker[]; dim?: (r: ImageRow) => boolean; height?: number
}) {
  const pts = rows.filter((r) => value(r) != null)
  const svg = useRef<SVGSVGElement>(null)
  const drag = useRef(false)
  if (pts.length < 2) return <p className="caption">Not enough measurements to chart.</p>
  const W = 480, H = height, PX = 14, PT = markers.length ? 24 : 16, PB = 20
  const n = rows.length
  const x = (i: number) => PX + (i / Math.max(1, n - 1)) * (W - 2 * PX)
  const vals = pts.map((r) => value(r)!)
  let lo = Math.min(...vals, limit?.v ?? Infinity), hi = Math.max(...vals, limit?.v ?? -Infinity)
  if (kind === 'bar') lo = 0
  const span = Math.max(kind === 'bar' ? 0.02 : 0.05, hi - lo)
  const y = (v: number) => PT + (1 - (v - lo) / span) * (H - PT - PB)
  const ix = (no: number) => rows.findIndex((r) => r.image_no === no)
  const ci = ix(cur)
  const curV = rows[ci] ? value(rows[ci]) : null

  const pick = (clientX: number) => {
    const el = svg.current
    if (!el) return
    const b = el.getBoundingClientRect()
    const px = ((clientX - b.left) / b.width) * W
    const i = Math.round(((px - PX) / (W - 2 * PX)) * (n - 1))
    onPick(rows[Math.min(n - 1, Math.max(0, i))].image_no)
  }
  const line = pts.map((r, k) => `${k ? 'L' : 'M'}${x(ix(r.image_no)).toFixed(1)},${y(value(r)!).toFixed(1)}`).join(' ')
  const bw = (W - 2 * PX) / n * 0.62

  return (
    <figure className="wchart">
      <figcaption className="row spread caption">
        <span>{label}</span>
        <span className="mono">image {cur}: {curV == null ? '—' : fmt(curV)}</span>
      </figcaption>
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} role="img" className="wchart-svg"
           aria-label={`${label} per image. Image ${cur} is ${curV == null ? 'not measured' : fmt(curV)}. Use the image slider to move.`}
           onPointerDown={(e) => { drag.current = true; (e.target as Element).setPointerCapture?.(e.pointerId); pick(e.clientX) }}
           onPointerMove={(e) => { if (drag.current) pick(e.clientX) }}
           onPointerUp={() => { drag.current = false }}>
        {win && win.length > 0 && ix(win[0]) >= 0 && (
          <rect x={x(ix(win[0])) - 9} y={PT - 8} width={x(ix(win[win.length - 1])) - x(ix(win[0])) + 18} height={H - PT - PB + 10}
                rx={6} className="c-window" />
        )}
        {[0.25, 0.5, 0.75].map((t) => <line key={t} x1={PX} x2={W - PX} y1={PT + (H - PT - PB) * t} y2={PT + (H - PT - PB) * t} className="c-grid" />)}
        {limit && (
          <g>
            <line x1={PX} x2={W - PX} y1={y(limit.v)} y2={y(limit.v)} className="c-limit" />
            <text x={W - PX} y={y(limit.v) - 4} className="c-limit-t">{limit.label}</text>
          </g>
        )}
        <line x1={x(ci)} x2={x(ci)} y1={PT - 10} y2={H - PB + 2} className="c-cursor" />
        {kind === 'line' && <path d={line} className="c-line" />}
        {pts.map((r) => {
          const i = ix(r.image_no), v = value(r)!
          const faded = dim?.(r)
          return kind === 'bar'
            ? <rect key={r.image_no} x={x(i) - bw / 2} y={y(v)} width={bw} height={Math.max(1, y(lo) - y(v))} rx={2}
                    className={`c-bar${r.image_no === cur ? ' on' : ''}${faded ? ' dim' : ''}`} />
            : <circle key={r.image_no} cx={x(i)} cy={y(v)} r={r.image_no === cur ? 4.5 : 2.6}
                      className={`${r.image_no === cur ? 'c-best' : 'c-pt'}${faded ? ' dim' : ''}`} />
        })}
        {markers.map((m, k) => {
          const i = ix(m.image_no)
          if (i < 0) return null
          const r = rows[i], v = value(r)
          const yy = v == null ? PT : y(v)
          return (
            <g key={`${m.label}-${k}`} className={`c-mark ${m.tone}`}>
              <circle cx={x(i)} cy={yy} r={7} />
              <text x={x(i)} y={yy - 11}>{m.label}</text>
            </g>
          )
        })}
        {rows.map((r, i) => (
          <text key={r.image_no} x={x(i)} y={H - 5} className={`c-axis${r.image_no === cur ? ' on' : ''}`}>{r.image_no}</text>
        ))}
      </svg>
    </figure>
  )
}

// ------------------------------------------------------------------ panels

function Lede({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <>
      <h3 className="title walk-title">{title}</h3>
      <p className="muted walk-lede">{children}</p>
    </>
  )
}

function ReadPanel({ result }: { result: AnalysisResult }) {
  const rows = result.images
  const p = result.protocol
  const first = p.sign_convention === 'inverted' ? -p.min_hz : p.min_hz
  const missing = result.facts.find((f) => f.kind === 'missing')?.value
  const gaps = Array.isArray(missing) && missing.length > 0 ? missing.join(', ') : null
  return (
    <>
      <Lede title="Read and order the scout">
        The DICOM files were read in memory and stripped of patient details. Images are ordered by instance number and
        each one is given its frequency offset from the protocol: image 1 is {fmtHz(first)}, then {p.step_hz} Hz steps.
      </Lede>
      <dl className="kv walk-kv">
        <dt>Series</dt><dd>{result.series_label || '—'}</dd>
        <dt>Images</dt><dd>{result.n_images}</dd>
        <dt>Sign convention</dt><dd>{p.sign_confirmed ? p.sign_convention : 'unconfirmed'}</dd>
        <dt>Missing images</dt><dd>{gaps ?? 'none'}</dd>
      </dl>
      <div className="offsets" aria-label="Image number to offset">
        {rows.map((r) => (
          <span key={r.image_no} className="offset">
            <img src={r.image_png} alt="" aria-hidden="true" />
            <b className="mono">{r.image_no}</b>
            <span className="mono caption">{fmtHz(r.offset_hz)}</span>
          </span>
        ))}
      </div>
      {result.issues.length > 0 && (
        <ul className="audit caption">{result.issues.map((i) => <li key={i.code}>{i.message}</li>)}</ul>
      )}
    </>
  )
}

const CLASSES = [
  { key: 'lv', label: 'LV blood pool', cls: 'sw-lv' },
  { key: 'myo', label: 'LV myocardium', cls: 'sw-myo' },
  { key: 'rv', label: 'RV blood pool', cls: 'sw-rv' },
] as const

function HeartPanel({ result, cur, onPick, layer }: {
  result: AnalysisResult; cur: number; onPick: (n: number) => void; layer: 'labels' | 'agreement' | 'outline'
}) {
  const seg = result.segmentation
  const rows = result.images
  const dice = seg?.dice ?? []
  const withDice = rows.map((r, i) => ({ ...r, dice: dice[i] ?? null }))
  const meanDice = dice.length ? dice.reduce((a, b) => a + b, 0) / dice.length : null
  return (
    <>
      <Lede title="Segment the left ventricle">
        The LVSA U-Net (Unet_LVSA_best weights) labels every image into three regions: LV blood pool, LV myocardium
        and RV blood pool. It runs on each of the {rows.length} images separately, then the masks vote pixel by pixel,
        so a dark band in one image can't erase the myocardium. Only the myocardium is used for scoring.
      </Lede>
      {seg && seg.myo_pixels > 0 ? (
        <>
          {layer === 'agreement' ? (
            <p className="caption legend-note">
              <span className="sw sw-agree" aria-hidden="true" /> Myocardium agreement: faint = few images, solid = all {rows.length}.
            </p>
          ) : layer === 'outline' ? (
            <p className="caption legend-note">
              <span className="sw sw-contour" aria-hidden="true" /> Consensus myocardium outline
              <span className="sw sw-band" aria-hidden="true" /> myocardium in a dark band
            </p>
          ) : (
            <ul className="legend" aria-label="Segmentation classes">
              {CLASSES.map((c) => (
                <li key={c.key}>
                  <span className={`sw ${c.cls}`} aria-hidden="true" />{c.label}
                  <span className="mono caption">
                    {c.key === 'lv' ? seg.lv_pixels : c.key === 'myo' ? seg.myo_pixels : seg.rv_pixels} px
                  </span>
                </li>
              ))}
            </ul>
          )}
          <dl className="kv walk-kv">
            {meanDice != null && (<><dt>Mean overlap with consensus (Dice)</dt><dd>{meanDice.toFixed(2)}</dd></>)}
          </dl>
          {dice.length > 0 && (
            <Chart rows={withDice as ImageRow[]} value={(r) => (r as typeof withDice[number]).dice} kind="bar" cur={cur} onPick={onPick}
                   label="Each image's own mask vs the consensus (Dice)" fmt={(v) => v.toFixed(2)} />
          )}
          <p className="caption">Images where banding hides the myocardium overlap less with the consensus. That's why one shared mask is used to measure all {rows.length}.</p>
        </>
      ) : (
        <p className="callout">The myocardium was not found, so nothing could be measured.</p>
      )}
    </>
  )
}

function MeasurePanel({ result, row, cur, onPick, limit }: {
  result: AnalysisResult; row: ImageRow; cur: number; onPick: (n: number) => void; limit: number
}) {
  const rows = result.images
  return (
    <>
      <Lede title="Measure every offset">
        Inside the same mask, each image is scored for how even the muscle signal is and how much of it falls in a dark
        band. Purple pixels on the image are the banded ones. Drag across a chart to scrub.
      </Lede>
      <Chart rows={rows} value={(r) => r.homogeneity} kind="line" cur={cur} onPick={onPick}
             label="Homogeneity (1 − CoV), higher is more even" fmt={(v) => v.toFixed(3)} />
      <Chart rows={rows} value={(r) => r.banded_fraction} kind="bar" cur={cur} onPick={onPick}
             label="Heart muscle in a dark band, lower is better" fmt={pct}
             limit={{ v: limit, label: `${Math.round(limit * 100)}% limit` }} />
      <dl className="kv walk-kv">
        <dt>Homogeneity</dt><dd>{num3(row.homogeneity)}</dd>
        <dt>In a dark band</dt><dd>{pct(row.banded_fraction)}</dd>
        <dt>Trough depth</dt><dd>{num3(row.trough_depth)}</dd>
        <dt>Distance to nearest null</dt><dd>{row.null_distance_hz == null ? '—' : `${Math.round(row.null_distance_hz)} Hz`}</dd>
      </dl>
    </>
  )
}

const VOTER: Record<string, { mark: string; tone: Marker['tone'] }> = {
  homogeneity: { mark: 'H', tone: 'accent' }, banding: { mark: 'B', tone: 'band' },
  nullmap: { mark: 'D', tone: 'warn' }, neural: { mark: 'N', tone: 'ok' },
}

/** One marker per image: tools that chose the same image share it ("H+B") instead of overprinting. */
export function voteMarkers(votes: Decision['votes']): Marker[] {
  const out = new Map<number, Marker>()
  for (const v of votes) {
    if (!v.enabled || v.image_no == null) continue
    const { mark, tone } = VOTER[v.key] ?? { mark: v.key[0].toUpperCase(), tone: 'ok' as const }
    const seen = out.get(v.image_no)
    out.set(v.image_no, seen ? { ...seen, label: `${seen.label}+${mark}` } : { image_no: v.image_no, label: mark, tone })
  }
  return [...out.values()]
}

function VotePanel({ result, cur, onPick }: { result: AnalysisResult; cur: number; onPick: (n: number) => void }) {
  const d = result.decision
  const rows = result.images
  if (!d) {
    return (
      <Lede title="Pick the most even image">
        This server runs the v0.1 selector: the image with the highest homogeneity wins, and the acceptable window is
        every neighbour within 95% of it.
      </Lede>
    )
  }
  const markers = voteMarkers(d.votes)
  const neural = d.votes.find((v) => v.key === 'neural')
  return (
    <>
      <Lede title="Independent tools vote">
        Each tool looks at the measurements from its own angle and names one image. They don't see each other's vote.
      </Lede>
      <ul className="votes walk-votes">
        {d.votes.map((v) => (
          <li key={v.key} className={v.enabled ? '' : 'off'}>
            <span className={`vote-dot ${VOTER[v.key]?.tone ?? ''}`} aria-hidden="true" />
            <span>{v.label}{VOTER[v.key] && <span className="mono caption"> ({VOTER[v.key].mark})</span>}</span>
            {v.enabled && v.image_no != null
              ? <button className="linkish mono" onClick={() => onPick(v.image_no!)}>image {v.image_no}</button>
              : <span className="caption" title={v.note}><Prohibit size={12} aria-hidden="true" /> {v.enabled ? 'no vote' : 'off'}</span>}
          </li>
        ))}
      </ul>
      <Chart rows={rows} value={(r) => r.homogeneity} kind="line" cur={cur} onPick={onPick}
             label="Votes on the homogeneity curve" fmt={(v) => v.toFixed(3)} markers={markers} height={140} />
      {neural && !neural.enabled && (
        <p className="caption">The ViT + BiLSTM ranker is off by default: on held-out patients it changed little and it makes each analysis much slower.</p>
      )}
    </>
  )
}

function DecidePanel({ result, cur, onPick, limit }: {
  result: AnalysisResult; cur: number; onPick: (n: number) => void; limit: number
}) {
  const d = result.decision
  const sel = result.selection
  const final = sel.abstain ? null : sel.image_no
  if (!d) {
    return (
      <>
        <h3 className="title walk-title">How this image was chosen</h3>
        <p className="muted">{final != null ? `Image ${final} had the highest homogeneity.` : sel.abstain_reason}</p>
      </>
    )
  }
  const st = STATUS[d.status] ?? STATUS.none
  const arbitrated = d.route === 'llm'
  const cands = new Set(d.candidates)
  const markers: Marker[] = []
  if (d.stage_a_image != null) markers.push({ image_no: d.stage_a_image, label: 'A', tone: 'accent' })
  if (arbitrated && d.llm_image != null && d.llm_image !== d.stage_a_image) markers.push({ image_no: d.llm_image, label: 'LLM', tone: 'warn' })
  return (
    <>
      <h3 className="title walk-title">How this image was chosen</h3>
      <div className="decide-steps">
        <div className="decide-row">
          <span className="caption">Consistency check</span>
          <span className={`pill ${st.tone}`}>{st.label}</span>
        </div>
        <p className="muted walk-lede">{st.text}</p>
        <div className="decide-row">
          <span className="caption">LLM arbitration</span>
          <span className={`pill ${arbitrated ? 'accent' : d.status === 'divergent' || d.status === 'borderline' ? 'warn' : 'neutral'}`}>{ROUTE[d.route] ?? d.route}</span>
        </div>
        {d.candidates.length > 0 && (d.status === 'divergent' || d.status === 'borderline' || arbitrated) && (
          <>
            <p className="caption">
              Candidates: every image with at most {Math.round(limit * 100)}% of the muscle banded. The LLM sees only these
              numbers, never the images, and must choose one of them.
            </p>
            <div className="chips">
              {d.candidates.map((c) => (
                <button key={c} className={`chip mono${c === cur ? ' on' : ''}${c === final ? ' final' : ''}`} onClick={() => onPick(c)}>
                  {c}
                </button>
              ))}
            </div>
          </>
        )}
      </div>
      <Chart rows={result.images} value={(r) => r.banded_fraction} kind="bar" cur={cur} onPick={onPick}
             label="Banding, candidates highlighted" fmt={pct}
             limit={{ v: limit, label: `${Math.round(limit * 100)}% limit` }}
             dim={(r) => cands.size > 0 && !cands.has(r.image_no)} markers={markers} />
      {arbitrated && d.rationale.length > 0 && (
        <blockquote className="rationale">
          <span className="caption">Arbitrator's reasoning{d.model ? ` (${d.model})` : ''}, every sentence checked against the measurements</span>
          {d.rationale.map((s) => <p key={s}>{strip(s)}</p>)}
        </blockquote>
      )}
      {d.audit_notes.length > 0 && <ul className="audit caption">{d.audit_notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <div className="decide-final">
        <span className="caption">Audited result</span>
        <b>{final != null ? `Image ${final}` : 'Review manually'}</b>
        <span className="caption">confidence {d.confidence}</span>
      </div>
    </>
  )
}

function ReportPanel({ result }: { result: AnalysisResult }) {
  const r = result.report
  const sentences = r.sections.reduce((a, s) => a + s.sentences.length, 0)
  const cited = new Set(r.sections.flatMap((s) => s.sentences.flatMap((t) => [...t.matchAll(/F\d+/g)].map((m) => m[0]))))
  return (
    <>
      <Lede title="Write and verify the report">
        Every sentence in the report cites numbered facts from the measurements. A verifier checks each citation,
        number, image reference and comparison before anything is shown. Sentences that fail are never displayed.
      </Lede>
      <div className="verify-grid">
        <div><b className="mono">{sentences}</b><span className="caption">sentences</span></div>
        <div><b className="mono">{cited.size}</b><span className="caption">facts cited</span></div>
        <div><b className="mono">{result.facts.length}</b><span className="caption">facts available</span></div>
        <div>
          <b className={r.verifier_passed ? 'ok-t' : 'warn-t'}>{r.verifier_passed ? 'Passed' : 'Failed'}</b>
          <span className="caption">verifier</span>
        </div>
      </div>
      <p className="caption">
        Written by {r.source === 'llm' ? 'the LLM report writer' : 'the deterministic template'}
        {r.failed_claims.length > 0 ? `; ${r.failed_claims.length} sentence(s) removed by the verifier` : ''}.
        The full report and its facts are below.
      </p>
      <a className="btn btn-plain btn-sm" href="#h-report" onClick={(e) => {
        e.preventDefault(); document.getElementById('h-report')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }}>Read the report <ArrowRight size={14} aria-hidden="true" /></a>
    </>
  )
}
