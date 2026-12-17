import { ArrowRight, Brain, CheckCircle, GitFork, Scales, Prohibit } from '@phosphor-icons/react'
import type { Decision } from '../api/client'
import { toolsOf } from '../lib/markers'

// The research Exp 13/18 architecture, drawn per case:
// what each tool found → consistency check → LLM arbitration (only on a close call) → audited result.

const STATUS: Record<Decision['status'], { label: string; tone: 'ok' | 'warn' | 'neutral' }> = {
  consensus: { label: 'Clear choice', tone: 'ok' },
  plateau: { label: 'Neighbouring images', tone: 'ok' },
  borderline: { label: 'Borderline banding', tone: 'warn' },
  divergent: { label: 'Close call', tone: 'warn' },
  single: { label: 'One measure only', tone: 'neutral' },
  none: { label: 'Not applicable', tone: 'neutral' },
}

const ROUTE: Record<Decision['route'], string> = {
  deterministic: 'Not needed',
  llm: 'LLM arbitrated',
  llm_unavailable: 'Needed, not configured',
  llm_rejected: 'Rejected by audit',
  llm_error: 'LLM unavailable',
}

const strip = (s: string) => s.replace(/\s*\[F\d+(?:\s*,\s*F\d+)*\]/g, '')

export function DecisionCard({ d, finalImage }: { d: Decision; finalImage: number | null }) {
  const st = STATUS[d.status]
  const arbitrated = d.route === 'llm'
  const needed = d.status === 'divergent' || d.status === 'borderline'
  return (
    <section className="card section-card decision" aria-labelledby="h-dec">
      <div className="row spread">
        <h2 className="headline" id="h-dec">How this image was chosen</h2>
        <span className="caption">Agentic selector v0.2 · same design as research Exp 13/18</span>
      </div>

      <ol className="flow">
        <li className="flow-step">
          <span className="flow-k caption"><GitFork size={14} aria-hidden="true" /> 1 · What each tool found</span>
          <ul className="votes">
            {toolsOf(d).map((v) => (
              <li key={v.key} className={v.enabled ? '' : 'off'}>
                <span>{v.label}</span>
                {v.enabled
                  ? <b className="mono">image {v.image_no}</b>
                  : <span className="caption" title={v.note}><Prohibit size={12} aria-hidden="true" /> off</span>}
              </li>
            ))}
          </ul>
        </li>
        <ArrowRight className="flow-arrow" size={16} aria-hidden="true" />
        <li className="flow-step">
          <span className="flow-k caption"><Scales size={14} aria-hidden="true" /> 2 · Consistency check</span>
          <span className={`pill ${st.tone}`}>{st.label}</span>
          {d.stage_a_image != null && <span className="caption">Stage A pick: image {d.stage_a_image}</span>}
        </li>
        <ArrowRight className="flow-arrow" size={16} aria-hidden="true" />
        <li className={`flow-step${needed ? ' active' : ''}`}>
          <span className="flow-k caption"><Brain size={14} aria-hidden="true" /> 3 · LLM arbitration</span>
          <span className={`pill ${arbitrated ? 'accent' : needed ? 'warn' : 'neutral'}`}>{ROUTE[d.route]}</span>
          {arbitrated && <span className="caption">chose image {d.llm_image} from {d.candidates.length} candidates{d.model ? ` · ${d.model}` : ''}</span>}
        </li>
        <ArrowRight className="flow-arrow" size={16} aria-hidden="true" />
        <li className="flow-step">
          <span className="flow-k caption"><CheckCircle size={14} aria-hidden="true" /> 4 · Audited result</span>
          <b className="flow-final">{finalImage != null ? `Image ${finalImage}` : 'Review manually'}</b>
          <span className="caption">confidence {d.confidence}</span>
        </li>
      </ol>

      {arbitrated && d.rationale.length > 0 && (
        <blockquote className="rationale">
          <span className="caption">Arbitrator's reasoning, every sentence checked against the measurements</span>
          {d.rationale.map((s) => <p key={s}>{strip(s)}</p>)}
        </blockquote>
      )}
      {d.audit_notes.length > 0 && (
        <ul className="audit caption">{d.audit_notes.map((n) => <li key={n}>{n}</li>)}</ul>
      )}
    </section>
  )
}
