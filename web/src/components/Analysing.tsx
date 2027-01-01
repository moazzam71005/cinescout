import { useEffect, useState } from 'react'
import { Check } from '@phosphor-icons/react'
import type { JobStatus } from '../api/client'
import { ScoutVisual } from './ScoutVisual'

// Relative time per stage (measured: segmentation dominates), used only to draw the bar.
const WEIGHT: Record<string, number> = { reading: 4, checking: 2, segmenting: 70, measuring: 10, selecting: 2, explaining: 12 }
const DEFAULT_STAGES = [
  ['reading', 'Reading files'], ['checking', 'Checking series'], ['segmenting', 'Segmenting the LV'],
  ['measuring', 'Measuring banding'], ['selecting', 'Choosing'], ['explaining', 'Writing explanation'],
].map(([key, label]) => ({ key, label }))

export function Analysing({ status, lost, neural, onCancel }: { status?: JobStatus; lost?: string; neural?: boolean; onCancel: () => void }) {
  const stages = status?.stages ?? DEFAULT_STAGES
  const stage = status?.stage ?? 'queued'
  const idx = stages.findIndex((s) => s.key === stage)
  const done = stages.slice(0, Math.max(idx, 0)).reduce((a, s) => a + (WEIGHT[s.key] ?? 5), 0)
  const total = stages.reduce((a, s) => a + (WEIGHT[s.key] ?? 5), 0)
  const warnings = (status?.issues ?? []).filter((i) => i.severity === 'warn')
  const [t0] = useState(() => Date.now())
  const [now, setNow] = useState(t0)
  useEffect(() => {
    if (lost) return
    const t = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(t)
  }, [lost])
  const secs = Math.floor((now - t0) / 1000)

  return (
    <section className="screen" aria-labelledby="h-run">
      <div className="card run-card">
        <div className="run-visual" aria-hidden="true">
          <ScoutVisual scanning={!lost} />
        </div>
        <div className="run-side">
          <div className="row spread">
            <h1 className="title" id="h-run">{lost ? 'The analysis stopped' : 'Analysing the series'}</h1>
            <span className="mono caption elapsed" aria-label={`${secs} seconds elapsed`}>
              {String(Math.floor(secs / 60)).padStart(2, '0')}:{String(secs % 60).padStart(2, '0')}
            </span>
          </div>
          {status?.stage === 'queued' && !lost && (
            <p className="muted callout" role="status">
              Waiting in line{status?.queue_position ? ` (position ${status.queue_position})` : ''}. This starts automatically.
            </p>
          )}
          <div className="progress" aria-hidden="true"><i style={{ transform: `scaleX(${done / total})` }} /></div>
          <ol className="stages" aria-label="Progress">
            {stages.map((s, i) => {
              const state = idx < 0 ? '' : i < idx ? 'done' : i === idx ? 'now' : ''
              return (
                <li key={s.key} className={state} aria-current={state === 'now' ? 'step' : undefined}>
                  <span className="dot">{state === 'done' && <Check size={12} weight="bold" aria-hidden="true" />}</span>
                  {s.label}
                  {s.key === 'checking' && warnings.length > 0 && i < idx && (
                    <span className="aside">{warnings.length} warning{warnings.length > 1 ? 's' : ''}</span>
                  )}
                  {s.key === 'segmenting' && state === 'now' && <span className="aside">usually under 30 s</span>}
                  {s.key === 'selecting' && state === 'now' && neural && <span className="aside">neural ranker, about 30 s</span>}
                </li>
              )
            })}
          </ol>
          {lost && <div className="alert" role="alert"><div><b>{lost}</b></div></div>}
          <div className="row" style={{ marginTop: '1.25rem' }}>
            <button className={`btn ${lost ? 'btn-primary' : 'btn-ghost'}`} onClick={onCancel}>
              {lost ? 'Upload again' : 'Cancel'}
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}
