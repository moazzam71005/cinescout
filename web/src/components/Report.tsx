import { useState } from 'react'
import { Brain, CheckCircle, FileText, Info, Printer } from '@phosphor-icons/react'
import type { AnalysisResult, Fact } from '../api/client'
import { plainFact } from '../lib/facts'
import { splitCitations } from '../lib/format'
import { REASONING, stripCitations, type Section } from '../lib/report'

type Props = { report: AnalysisResult['report']; facts: Fact[]; onHighlight: (images: number[]) => void; abstained?: boolean }

export function Report({ report, facts, onHighlight, abstained = false }: Props) {
  const byId = new Map(facts.map((f) => [f.id, f]))
  const [open, setOpen] = useState<string | null>(null)
  const checked = report.verifier_passed

  const highlight = (fs: Fact[]) => onHighlight([...new Set(fs.flatMap((f) => f.images))])

  const text = (sec: Section) => {
    const rows = sec.sentences.map((s, i) => {
      const parts = splitCitations(s)
      const ids = [...new Set(parts.flatMap((p) => ('facts' in p ? p.facts : [])))]
      return {
        key: `${sec.key}-${i}`,
        text: stripCitations(s),
        facts: ids.map((id) => byId.get(id)).filter((f): f is Fact => f != null),
      }
    })
    const shown = rows.find((r) => r.key === open)
    return (
      <>
        <p>
          {rows.map((r) => (
            <span key={r.key} className={r.key === open ? 'said on' : 'said'}>
              {r.facts.length === 0 ? r.text : (
                <>
                  {r.text.slice(0, r.text.lastIndexOf(' ') + 1)}
                  <span className="keep">
                    {r.text.slice(r.text.lastIndexOf(' ') + 1)}
                    <button className="src" aria-expanded={r.key === open} aria-controls={`src-${sec.key}`}
                            aria-label={`Source facts: ${r.facts.map(plainFact).join(' ')}`} title="Show the measured facts behind this sentence"
                            onMouseEnter={() => highlight(r.facts)} onMouseLeave={() => onHighlight([])}
                            onFocus={() => highlight(r.facts)} onBlur={() => onHighlight([])}
                            onClick={() => setOpen(r.key === open ? null : r.key)}>
                      {checked ? <CheckCircle size={15} weight="fill" aria-hidden="true" /> : <Info size={15} aria-hidden="true" />}
                    </button>
                  </span>
                </>
              )}{' '}
            </span>
          ))}
        </p>
        <div id={`src-${sec.key}`}>
          {shown && (
            <div className="src-list">
              <b>Measured facts behind this sentence</b>
              <ul>{shown.facts.map((f) => <li key={f.id}>{plainFact(f)}</li>)}</ul>
            </div>
          )}
        </div>
      </>
    )
  }
  const plain = (sec: Section) => <div key={sec.key}><h3>{sec.title}</h3>{text(sec)}</div>

  const first = report.sections.filter((s) => s.key === 'recommendation')
  const steps = report.sections.filter((s) => REASONING.includes(s.key))
  const rest = report.sections.filter((s) => s.key === 'ruled_out' || s.key === 'limits')
  const ai = report.source === 'llm'
  const refused = report.failed_claims.length

  return (
    <section className="report" aria-labelledby="h-report">
      <div className="row spread">
        <h2 className="title" id="h-report">{abstained ? 'Why no image is recommended' : 'Why this image'}</h2>
        <div className="row report-tools">
          {ai
            ? <span className="pill ok"><Brain size={13} aria-hidden="true" /> AI reasoning{checked && ' · every sentence checked'}</span>
            : <span className="pill neutral"><FileText size={13} aria-hidden="true" /> Standard report</span>}
          <button className="btn btn-plain btn-sm no-print" onClick={() => window.print()}>
            <Printer size={16} aria-hidden="true" /> Print report
          </button>
        </div>
      </div>
      {first.map((sec) => <div key={sec.key} className="report-lead"><h3 className="sr-only">{sec.title}</h3>{text(sec)}</div>)}
      {steps.length > 0 && (
        <div className="reasoning">
          <h3>Reasoning</h3>
          <ol>
            {steps.map((sec) => <li key={sec.key}><h4>{sec.title}</h4>{text(sec)}</li>)}
          </ol>
        </div>
      )}
      {rest.length > 0 && <div className="report-rest">{rest.map(plain)}</div>}
      <p className="caption" style={{ marginTop: '1rem' }}>
        {ai && <>The image was chosen first; the AI then explained the choice from the measurements.{' '}
          {refused > 0 && `The checker refused ${refused} draft ${refused === 1 ? 'sentence' : 'sentences'}, which ${refused === 1 ? 'is' : 'are'} not shown. `}</>}
        {checked
          ? 'A check mark means the sentence was compared with the measurements. Select it to see them.'
          : 'Select the mark after a sentence to see the measurements it refers to.'}
      </p>
    </section>
  )
}
