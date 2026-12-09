import { Check } from '@phosphor-icons/react'
import type { JobStatus } from '../api/client'

// Relative time per stage (measured: segmentation dominates), used only to draw the bar.
const WEIGHT: Record<string, number> = { reading: 4, checking: 2, segmenting: 70, measuring: 10, selecting: 2, explaining: 12 }
const DEFAULT_STAGES = [
  ['reading', 'Reading files'], ['checking', 'Checking series'], ['segmenting', 'Finding the heart'],
  ['measuring', 'Measuring banding'], ['selecting', 'Choosing'], ['explaining', 'Writing explanation'],
].map(([key, label]) => ({ key, label }))

export function Analysing({ status, lost, onCancel }: { status?: JobStatus; lost?: string; onCancel: () => void }) {
  const stages = status?.stages ?? DEFAULT_STAGES
  const stage = status?.stage ?? 'queued'
  const idx = stages.findIndex((s) => s.key === stage)
  const done = stages.slice(0, Math.max(idx, 0)).reduce((a, s) => a + (WEIGHT[s.key] ?? 5), 0)
  const total = stages.reduce((a, s) => a + (WEIGHT[s.key] ?? 5), 0)
  const warnings = (status?.issues ?? []).filter((i) => i.severity === 'warn')

  return (
    <section className="screen" aria-labelledby="h-run">
      <h1 className="title" id="h-run">Analysing the series</h1>
      {stage === 'queued' && (
        <p className="muted callout" role="status">
          Waiting in line{status?.queue_position ? ` (position ${status.queue_position})` : ''}. This starts automatically.
        </p>
      )}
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
            </li>
          )
        })}
      </ol>
      <div className="progress" aria-hidden="true"><i style={{ transform: `scaleX(${done / total})` }} /></div>
      {lost && <div className="alert" role="alert"><div><b>{lost}</b></div></div>}
      <div className="row" style={{ marginTop: '1.5rem' }}>
        <button className={`btn ${lost ? 'btn-primary' : 'btn-plain'}`} onClick={onCancel}>
          {lost ? 'Upload again' : 'Cancel'}
        </button>
      </div>
    </section>
  )
}
