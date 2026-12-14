import { CheckCircle, LockSimple } from '@phosphor-icons/react'
import type { Health } from '../api/client'
import { Wordmark } from './Wordmark'
import { FeaturedFrame, ScoutVisual } from './ScoutVisual'

type Props = { needCode: boolean; signedIn: boolean; health?: Health; onStart: () => void }

const METHOD = [
  ['Read', 'DICOM files are de-identified on arrival and ordered by instance number, so a missing image is reported, not skipped.'],
  ['Segment', 'A cardiac U-Net outlines the left-ventricular myocardium on each offset; the outlines are combined by majority vote.'],
  ['Measure', 'Homogeneity (1 − coefficient of variation), dark-band coverage and trough depth are computed inside that outline.'],
  ['Select', 'Two measurement tools each name an image. When they agree, the most homogeneous one is proposed; when they disagree, a language model sees the numbers only and picks between audited candidates.'],
  ['Explain', 'A short report cites each measurement it uses; sentences that do not match the numbers are removed before display.'],
]

const LIMITS = [
  'Research prototype. Not for clinical decisions; the reader makes the final choice.',
  'Developed on 25 patients from one centre. Performance on other scanners is unknown.',
  'Declines to recommend when two distant offsets tie, the heart is not found, or the protocol differs.',
  'Scanner offsets follow the expert sheet: image 1 = +150 Hz, image 13 = −150 Hz. Image numbers are always shown too.',
  'Uploaded files are deleted when the analysis ends; results expire after 30 minutes.',
]

export function Landing({ needCode, signedIn, health, onStart }: Props) {
  const open = !needCode || signedIn
  return (
    <div className="landing">
      <header className="nav">
        <Wordmark />
        <span className="caption">Research prototype</span>
      </header>

      <section className="intro" aria-labelledby="h-intro">
        <div className="intro-copy">
          <h1 id="h-intro" className="intro-title">Frequency-offset selection for bSSFP cardiac MRI</h1>
          <p className="intro-sub">
            Upload a short-axis frequency-scout series. CineScout measures banding over the left-ventricular
            myocardium at each of the 13 offsets, proposes the most uniform image and shows the measurements behind it.
          </p>
          <button className="btn btn-primary" onClick={onStart}>{open ? 'Open workspace' : 'Sign in'}</button>

          <dl className="status">
            <div>
              <dt>Server</dt>
              <dd>{health ? <><i className={`led ${health.model_loaded ? 'ok' : 'warn'}`} />{health.model_loaded ? 'Ready' : 'Loading model'}</> : <><i className="led" />Checking…</>}</dd>
            </div>
            <div><dt>Selector</dt><dd className="mono">{health?.selector ?? '—'}</dd></div>
            <div><dt>Protocol</dt><dd className="mono">13 × 25 Hz, −150…+150</dd></div>
            <div><dt>Sign convention</dt><dd>{health?.protocol?.sign_confirmed
              ? <><CheckCircle size={13} aria-hidden="true" /> Image 1 = <span className="mono">{health.protocol?.sign_convention === 'inverted' ? '+150' : '−150'} Hz</span> on the scanner</>
              : <><LockSimple size={13} aria-hidden="true" /> Unconfirmed</>}</dd></div>
          </dl>
        </div>

        <figure className="specimen">
          <div className="specimen-main">
            <FeaturedFrame />
            <dl className="readout">
              <div><dt>Proposed</dt><dd className="big">Image 8</dd></div>
              <div><dt>Homogeneity</dt><dd className="mono">0.98</dd></div>
              <div><dt>Myocardium in a band</dt><dd className="mono">0.0%</dd></div>
              <div><dt>Acceptable</dt><dd className="mono">7–9</dd></div>
            </dl>
          </div>
          <ScoutVisual />
          <figcaption className="caption">Schematic mid-ventricular slice, not patient data. The dark off-resonance bands move with the offset; the proposed image is the one where they miss the myocardium.</figcaption>
        </figure>
      </section>

      <section className="notes">
        <div>
          <h2 className="headline">Method</h2>
          <ol className="method">
            {METHOD.map(([k, v]) => <li key={k}><span className="mono">{k}</span><p>{v}</p></li>)}
          </ol>
        </div>
        <div>
          <h2 className="headline">Limits</h2>
          <ul className="limits">{LIMITS.map((l) => <li key={l}>{l}</li>)}</ul>
        </div>
      </section>

      <footer className="caption landing-foot">
        CineScout <span className="mono">v{health?.version ?? '0.1'}</span> · Final-year project, cardiac MRI
      </footer>
    </div>
  )
}
