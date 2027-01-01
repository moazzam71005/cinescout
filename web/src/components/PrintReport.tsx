import { useEffect, useState } from 'react'
import { createPortal, flushSync } from 'react-dom'
import type { AnalysisResult } from '../api/client'
import { acceptableText, fmtHz, num3, pct } from '../lib/format'
import { cautions, howChosen, limitOf, REASONING, standing, stripCitations } from '../lib/report'
import { VOTER, toolsOf } from '../lib/markers'
import { Curve } from './Curve'
import { Wordmark } from './Wordmark'
import './print.css'

/** The A4 report. It is in the page only while the browser prints, from the button or from Ctrl+P. */
export function PrintReport({ result }: { result: AnalysisResult }) {
  const [at, setAt] = useState<Date>()
  useEffect(() => {
    let title = document.title
    const before = () => {
      title = document.title // read now: the tab's title may have changed since the result opened
      document.title = `CineScout report - ${result.series_label || 'frequency scout'}`
      flushSync(() => setAt(new Date()))
    }
    const after = () => { document.title = title; setAt(undefined) }
    addEventListener('beforeprint', before)
    addEventListener('afterprint', after)
    return () => { removeEventListener('beforeprint', before); removeEventListener('afterprint', after) }
  }, [result])
  return at ? createPortal(<Doc result={result} at={at} />, document.body) : null
}

function Doc({ result, at }: { result: AnalysisResult; at: Date }) {
  const { selection: sel, report, decision: d, protocol, versions } = result
  const rows = result.images
  const pick = sel.abstain ? undefined : rows.find((r) => r.image_no === sel.image_no)
  const limit = limitOf(result)
  const of = (key: string) => report.sections.find((s) => s.key === key)
  const steps = REASONING.map(of).filter((s) => s != null)
  const tools = d ? toolsOf(d) : []
  const votes = (n: number) => tools.filter((v) => v.enabled && v.image_no === n).map((v) => VOTER[v.key]?.mark ?? '').join(' ')
  const marks = tools.filter((v) => v.enabled).map((v) => `${VOTER[v.key]?.mark} = ${v.label.replace(/\s*\(.*\)/, '').toLowerCase()}`)
  const homs = rows.map((r) => r.homogeneity ?? 0)
  const top = Math.max(0.001, ...rows.map((r) => r.banded_fraction ?? 0))

  return (
    <article className="pr">
      <header className="pr-head">
        <Wordmark size={26} />
        <div><b>Frequency offset report</b><span>bSSFP frequency scout, short axis</span></div>
      </header>

      <dl className="pr-meta">
        <div><dt>Series</dt><dd>{result.series_label || 'Frequency scout'}</dd></div>
        <div><dt>Images</dt><dd>{result.n_images}</dd></div>
        <div><dt>Printed</dt><dd>{at.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}</dd></div>
        <div className="pr-blank"><dt>Case reference</dt><dd /></div>
      </dl>

      <section className={`pr-answer${pick ? '' : ' none'}`}>
        {pick && (
          <figure>
            <img src={pick.image_png} alt={`Image ${pick.image_no}`} />
            {pick.overlay_png && <img src={pick.overlay_png} alt="" />}
          </figure>
        )}
        <div>
          <span className="pr-k">{pick ? 'Recommended' : 'No recommendation'}</span>
          <h1>{pick ? `Image ${pick.image_no}` : 'Review manually'}</h1>
          {pick
            ? <p className="pr-hz">{protocol.sign_confirmed
              ? <>Set the frequency offset to <b>{fmtHz(pick.offset_hz)}</b></>
              : <>Go by the image number. The Hz values of this series are not confirmed.</>}</p>
            : <p className="pr-hz">{sel.abstain_reason}</p>}
          {pick && (
            <dl>
              <dt>Acceptable range</dt><dd>{acceptableText(sel.window)}</dd>
              <dt>Signal homogeneity</dt><dd>{num3(pick.homogeneity)}</dd>
              <dt>Heart muscle in a dark band</dt><dd>{pct(pick.banded_fraction)}</dd>
              {d && <><dt>How it was chosen</dt><dd>{howChosen(d)}</dd></>}
              {d && <><dt>Confidence</dt><dd>{d.confidence}</dd></>}
            </dl>
          )}
        </div>
      </section>

      {cautions(result.issues).length > 0 && (
        <section className="pr-keep">
          <h2>Check before you use this result</h2>
          <ul>{cautions(result.issues).map((i) => <li key={i.code}><b>{i.message}</b> {i.fix}</li>)}</ul>
        </section>
      )}

      {steps.length > 0 && (
        <section>
          <h2>Reasoning</h2>
          <ol className="pr-steps">
            {steps.map((s) => <li key={s.key}><h3>{s.title}</h3><p>{s.sentences.map(stripCitations).join(' ')}</p></li>)}
          </ol>
        </section>
      )}

      {!sel.abstain && <section className="pr-curve"><Curve result={result} highlight={[]} /></section>}

      <section className="pr-all">
        <h2>All images</h2>
        <table>
          <thead><tr><th>Image</th><th /><th>Offset</th><th>Homogeneity</th><th>Muscle in a dark band</th><th>Favoured by</th><th>Result</th></tr></thead>
          <tbody>
            {rows.map((r) => {
              const st = standing(r, result)
              return (
                <tr key={r.image_no} className={st.toLowerCase().replace(' ', '-')}>
                  <td><b>{r.image_no}</b></td>
                  <td className="pr-thumb"><img src={r.image_png} alt="" /></td>
                  <td>{fmtHz(r.offset_hz)}</td>
                  <td><span className="pr-bar hom"><i style={{ width: `${(100 * (r.homogeneity ?? 0)) / Math.max(0.001, ...homs)}%` }} /></span>{num3(r.homogeneity)}</td>
                  <td><span className="pr-bar band"><i style={{ width: `${(100 * (r.banded_fraction ?? 0)) / top}%` }} /></span>{pct(r.banded_fraction)}</td>
                  <td>{votes(r.image_no)}</td>
                  <td>{st}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        <p className="pr-note">
          Homogeneity: 1 is perfectly even signal over the heart muscle.
          {limit != null && ` Images with more than ${Math.round(limit * 100)}% of the muscle in a dark band are ruled out.`}
          {marks.length > 0 && ` Tools: ${marks.join(', ')}.`}
          {!protocol.sign_confirmed && ' Offsets are assumed from the image order.'}
        </p>
      </section>

      {result.advice && result.advice.level !== 'none' && (
        <section className="pr-keep"><h2>Scanner advice (beta, not clinically confirmed)</h2>
          <p>{result.advice.headline}. {result.advice.findings.map(stripCitations).join(' ')}</p>
          <ol>{result.advice.steps.map((s) => <li key={s.title}><b>{s.title}.</b> {s.detail}</li>)}</ol>
          {result.advice.checks.length > 0 && <p>Please check: {result.advice.checks.join(' ')}</p>}
          <p className="pr-note">The steps are general 3T practice, not measurements from this series.</p>
        </section>
      )}

      {of('limits') && (
        <section className="pr-keep"><h2>Limits of this result</h2>
          <ul>{of('limits')!.sentences.map((s) => <li key={s}>{stripCitations(s)}</li>)}</ul></section>
      )}

      <section className="pr-sign pr-keep">
        <div><span>Image used</span></div><div><span>Reviewed by</span></div><div><span>Date</span></div>
      </section>

      <footer>
        <b>Research prototype. Not for clinical decisions.</b>{' '}
        {report.source === 'llm'
          ? `Reasoning written by an AI model (${report.model}) from the measurements; every sentence was checked against them.`
          : 'Text generated from the measurements.'}{' '}
        CineScout {versions.app}, {versions.selector}, {versions.selector_hash}.
      </footer>
    </article>
  )
}
