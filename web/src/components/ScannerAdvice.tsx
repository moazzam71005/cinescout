import { Wrench } from '@phosphor-icons/react'
import type { Advice } from '../api/client'
import { stripCitations } from '../lib/report'

/** Beta: what to try on the scanner when no offset is good enough. Measured findings and general practice stay apart. */
export function ScannerAdvice({ advice }: { advice: Advice }) {
  const quiet = advice.level === 'none'
  return (
    <section className="card section-card advice" aria-labelledby="h-advice">
      <div className="row spread">
        <h2 className="title" id="h-advice"><Wrench size={18} aria-hidden="true" /> Scanner advice</h2>
        <span className="pill neutral">Beta · not clinically confirmed</span>
      </div>
      <p className="advice-head">{advice.headline}</p>
      <p className={quiet ? 'caption' : undefined}>{advice.findings.map(stripCitations).join(' ')}</p>
      {!quiet && (
        <div className="advice-cols">
          <div>
            <h3>What to try, in this order</h3>
            <ol>
              {advice.steps.map((s) => (
                <li key={s.title}>
                  <b>{s.title}</b>
                  <p>{s.detail}</p>
                  {s.sources.length > 0 && (
                    <p className="caption">Source: {s.sources.map((r, i) => (
                      <span key={r.url}>{i > 0 && '; '}<a href={r.url} target="_blank" rel="noreferrer">{r.label}</a></span>
                    ))}</p>
                  )}
                </li>
              ))}
            </ol>
          </div>
          {advice.checks.length > 0 && (
            <div>
              <h3>Please check: the images can't show this</h3>
              <ul>{advice.checks.map((c) => <li key={c}>{c}</li>)}</ul>
            </div>
          )}
        </div>
      )}
      {!quiet && <p className="caption">The steps are general 3T practice, not measurements from this series. The operator decides.</p>}
    </section>
  )
}
