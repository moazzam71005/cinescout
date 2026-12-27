import type { Health } from '../api/client'
import { demo, PICK } from '../lib/demo'
import { num3, pct } from '../lib/format'
import { ScanStory } from './ScanStory'
import { ScanViewer } from './ScanViewer'
import { Wordmark } from './Wordmark'
import './landing.css'

type Props = { needCode: boolean; signedIn: boolean; health?: Health; offline?: boolean; onStart: () => void }

const STEPS = [
  ['Read', 'Patient details are removed as the DICOM files arrive. Images are ordered by instance number, so a missing one is reported.'],
  ['Segment', 'A U-Net outlines the left-ventricular muscle on every image. A majority vote gives one outline for all of them.'],
  ['Measure', 'Inside that outline: how even the signal is, and how much of the muscle sits in a dark band.'],
  ['Decide', 'Each measurement tool names the image it favours. On a close call, a language model chooses from the numbers only, and its answer is checked.'],
  ['Explain', 'Every sentence of the report must cite a measurement. Sentences that fail the check are removed.'],
]
const SAFETY = [
  'This is a research prototype, not for clinical decisions. The reader makes the final choice.',
  'It asks for a manual review when the heart is not found, every image is poor, or the protocol differs.',
  'Uploaded files are deleted when the analysis ends. Results expire after 30 minutes.',
]

export function Landing({ needCode, signedIn, health, offline, onStart }: Props) {
  const open = !needCode || signedIn
  const pick = demo.images[PICK]
  return (
    <div className="ld">
      <header className="ld-nav">
        <Wordmark />
        <nav aria-label="Page sections">
          <a href="#how">How it works</a><a href="#safety">Safety</a>
        </nav>
      </header>

      <main className="ld-main">
        <section className="ld-hero" aria-labelledby="h-intro">
          <div>
            <h1 id="h-intro">Find the optimal frequency offset at 3.0T automatically</h1>
            <p>
              CineScout reads a bSSFP frequency scout, one image per frequency offset, measures the dark bands over the heart muscle
              and proposes the offset to scan with. It shows every measurement behind the choice.
            </p>
            <div className="ld-actions">
              <button className="btn btn-primary btn-lg" onClick={onStart}>{open ? 'Open workspace' : 'Sign in'}</button>
              <span className="ld-server" role="status">
                <i className={`led${offline ? ' warn' : health ? (health.model_loaded ? ' ok' : ' warn') : ''}`} aria-hidden="true" />
                {offline ? "Can't reach the server, trying again" : health ? (health.model_loaded ? 'Server ready' : 'Model not installed') : 'Checking the server'}
              </span>
            </div>
          </div>
          <figure>
            <ScanViewer />
            <figcaption>A real, anonymised short-axis scout at 3 T. Drag the curve to change the offset.</figcaption>
          </figure>
        </section>

        <ScanStory />

        <section className="ld-sec ld-case" aria-labelledby="h-case">
          <div>
            <h2 className="ld-h2" id="h-case">What CineScout reports for this scan</h2>
            <p>These sentences are from the report. Each one is tied to a measurement and checked before it is shown.</p>
          </div>
          <blockquote>
            <p>Use image {demo.pick}.</p>
            <p>Image {demo.pick} has the most even signal over the heart muscle, with homogeneity {num3(pick.homogeneity)}.</p>
            <p>{pct(pick.banded)} of the heart muscle in image {demo.pick} lies inside a dark band.</p>
            <p>Images {demo.window[0]} to {demo.window[demo.window.length - 1]} are also acceptable.</p>
            <footer>The expert chose image 7 for this patient, one step away.</footer>
          </blockquote>
        </section>

        <section className="ld-sec" aria-labelledby="h-steps">
          <h2 className="ld-h2" id="h-steps">What happens to an upload</h2>
          <ol className="ld-steps">{STEPS.map(([k, v]) => <li key={k}><h3>{k}</h3><p>{v}</p></li>)}</ol>
        </section>

        <section className="ld-sec ld-safety" id="safety" aria-labelledby="h-safety">
          <h2 className="ld-h2" id="h-safety">Safety</h2>
          <ul>{SAFETY.map((l) => <li key={l}>{l}</li>)}</ul>
        </section>
      </main>

      <footer className="ld-foot">
        <span>CineScout <span className="mono">v{health?.version ?? '0.1'}</span>, final-year project, NUST SEECS</span>
        <button className="link" onClick={onStart}>{open ? 'Go to the workspace' : 'Sign in to the workspace'}</button>
      </footer>
    </div>
  )
}
