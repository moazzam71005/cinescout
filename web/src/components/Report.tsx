import { useState } from 'react'
import { Brain, FileText } from '@phosphor-icons/react'
import type { AnalysisResult, Fact } from '../api/client'
import { splitCitations } from '../lib/format'
import { REASONING, type Section } from '../lib/report'

type Props = { report: AnalysisResult['report']; facts: Fact[]; onHighlight: (images: number[]) => void }

function factText(f: Fact) {
  const v = Array.isArray(f.value) ? (f.value as unknown[]).join(', ') : String(f.value)
  return `${f.id}: ${f.label} = ${v}${f.unit ? ' ' + f.unit : ''}`
}

export function Report({ report, facts, onHighlight }: Props) {
  const byId = new Map(facts.map((f) => [f.id, f]))
  const [active, setActive] = useState<string | null>(null)

  const show = (ids: string[], key: string | null) => {
    setActive(key)
    onHighlight(key ? ids.flatMap((id) => byId.get(id)?.images ?? []) : [])
  }

  const text = (sec: Section) => (
    <p>
      {sec.sentences.map((s, si) => (
        <span key={si}>
          {splitCitations(s).map((part, pi) => {
            if ('text' in part) return <span key={pi}>{part.text}</span>
            const key = `${sec.key}-${si}-${pi}`
            const label = part.facts.map((id) => byId.get(id)).filter(Boolean).map((f) => factText(f!)).join('; ')
            return (
              <button key={pi} className="chip" title={label} aria-label={`Source facts: ${label}`}
                      aria-expanded={active === key}
                      onMouseEnter={() => show(part.facts, key)} onMouseLeave={() => show([], null)}
                      onFocus={() => show(part.facts, key)} onBlur={() => show([], null)}
                      onClick={() => show(part.facts, active === key ? null : key)}>
                {part.facts.join(',')}
              </button>
            )
          })}{' '}
        </span>
      ))}
    </p>
  )
  const plain = (sec: Section) => <div key={sec.key}><h3>{sec.title}</h3>{text(sec)}</div>

  const first = report.sections.filter((s) => s.key === 'recommendation')
  const steps = report.sections.filter((s) => REASONING.includes(s.key))
  const rest = report.sections.filter((s) => s.key === 'ruled_out' || s.key === 'limits')
  const ai = report.source === 'llm'
  const refused = report.failed_claims.length

  return (
    <section className="report" aria-labelledby="h-report">
      <div className="row spread">
        <h2 className="title" id="h-report">Why this image</h2>
        {ai
          ? <span className="pill ok"><Brain size={13} aria-hidden="true" /> AI reasoning · every sentence checked</span>
          : <span className="pill neutral"><FileText size={13} aria-hidden="true" /> Standard report</span>}
      </div>
      {first.map(plain)}
      {steps.length > 0 && (
        <div className="reasoning">
          <h3>Reasoning</h3>
          <ol>
            {steps.map((sec) => <li key={sec.key}><h4>{sec.title}</h4>{text(sec)}</li>)}
          </ol>
        </div>
      )}
      {rest.map(plain)}
      <p className="caption" style={{ marginTop: '1rem' }}>
        {ai && <>The image was chosen first; the AI then explained the choice from the measurements.{' '}
          {refused > 0 && `The checker refused ${refused} draft ${refused === 1 ? 'sentence' : 'sentences'}, which ${refused === 1 ? 'is' : 'are'} not shown. `}</>}
        Each chip names the measured facts behind a sentence; hover or focus it to highlight those images.
      </p>
    </section>
  )
}
