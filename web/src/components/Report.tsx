import { useState } from 'react'
import { SealCheck, FileText } from '@phosphor-icons/react'
import type { AnalysisResult, Fact } from '../api/client'
import { splitCitations } from '../lib/format'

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

  return (
    <section className="report" aria-labelledby="h-report">
      <div className="row spread">
        <h2 className="title" id="h-report">Why this image</h2>
        {report.source === 'llm'
          ? <span className="pill ok"><SealCheck size={13} aria-hidden="true" /> AI-written · every sentence verified</span>
          : <span className="pill neutral"><FileText size={13} aria-hidden="true" /> Standard report</span>}
      </div>
      {report.sections.map((sec) => (
        <div key={sec.title}>
          <h3>{sec.title}</h3>
          <p>
            {sec.sentences.map((s, si) => (
              <span key={si}>
                {splitCitations(s).map((part, pi) => {
                  if ('text' in part) return <span key={pi}>{part.text}</span>
                  const key = `${sec.title}-${si}-${pi}`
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
        </div>
      ))}
      <p className="caption" style={{ marginTop: '1rem' }}>
        Each chip names the measured facts a sentence relies on; hover or focus it to highlight those images.
        Sentences are checked against the measurements before they are shown.
      </p>
    </section>
  )
}
