import type { Health } from '../api/client'
import { demo, PICK } from '../lib/demo'
import { num3, pct } from '../lib/format'
import { ScanStory } from './ScanStory'
import { ScanViewer } from './ScanViewer'
import { Wordmark } from './Wordmark'
import '@fontsource-variable/instrument-sans/wght.css'
import './landing.css'

type Props = { needCode: boolean; signedIn: boolean; health?: Health; onStart: () => void }

const STEPS = [
  ['Read', 'Patient details are removed as the DICOM files arrive. Images are ordered by instance number, so a missing one is reported.'],
  ['Segment', 'A U-Net outlines the left-ventricular muscle on every image. A majority vote gives one outline for all of them.'],
  ['Measure', 'Inside that outline: how even the signal is, and how much of the muscle sits in a dark band.'],
  ['Decide', 'Two measurements each name an image. If they disagree, a language model chooses from the numbers only, and its answer is checked.'],
  ['Explain', 'Every sentence of the report must cite a measurement. Sentences that fail the check are removed.'],
]
const LIMITS = [
  'This is a research prototype, not for clinical decisions. The reader makes the final choice.',
  'It was developed on 25 patients from one centre. Performance on other scanners is unknown.',
  'It asks for a manual review when the heart is not found, every image is poor, or the protocol differs.',
  'Uploaded files are deleted when the analysis ends. Results expire after 30 minutes.',
]
// evals/results/selector_v0_2_arbitrated.json
const RESULTS = [
  ['Same image as the expert', '12 of 25', '7 of 25'],
  ['Within one image', '21 of 25', '21 of 25'],
  ['Average distance from the expert', '20 Hz', '25 Hz'],
]

export function Landing({ needCode, signedIn, health, onStart }: Props) {
  const open = !needCode || signedIn
  const pick = demo.images[PICK]
  return (
    <div className="ld">
      <header className="ld-nav">
        <Wordmark />
        <nav aria-label="Page sections">
          <a href="#how">How it works</a><a href="#results">Results</a><a href="#limits">Limits</a>
        </nav>
      </header>

      <main className="ld-main">
        <section className="ld-hero" aria-labelledby="h-intro">
          <div>
            <h1 id="h-intro">Find the frequency where the bands miss the heart</h1>
            <p>
              CineScout reads the 13 images of a bSSFP frequency scout, measures the dark bands over the heart muscle
              and proposes the offset to scan with. It shows every measurement behind the choice.
            </p>
            <div className="ld-actions">
              <button className="btn btn-primary btn-lg" onClick={onStart}>{open ? 'Open workspace' : 'Sign in'}</button>
              <span className="ld-server" role="status">
                <i className={`led${health ? (health.model_loaded ? ' ok' : ' warn') : ''}`} aria-hidden="true" />
                {health ? (health.model_loaded ? 'Server ready' : 'Loading the model') : 'Checking the server'}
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

        <section className="ld-sec" id="results" aria-labelledby="h-results">
          <h2 className="ld-h2" id="h-results">Compared with the expert on 25 patients</h2>
          <div className="ld-results">
            <table>
              <thead><tr><td /><th scope="col">CineScout</th><th scope="col">Always image&nbsp;8</th></tr></thead>
              <tbody>{RESULTS.map(([k, a, b]) => <tr key={k}><th scope="row">{k}</th><td>{a}</td><td>{b}</td></tr>)}</tbody>
            </table>
            <p>
              Picking image 8 every time is a strong simple guess, so it is the comparison to beat. CineScout finds the
              expert’s image more often and ties within one image. These are the patients it was developed on. It has not
              been tested on new ones yet.
            </p>
          </div>
        </section>

        <section className="ld-sec" aria-labelledby="h-steps">
          <h2 className="ld-h2" id="h-steps">What happens to an upload</h2>
          <ol className="ld-steps">{STEPS.map(([k, v]) => <li key={k}><h3>{k}</h3><p>{v}</p></li>)}</ol>
        </section>

        <section className="ld-sec ld-limits" id="limits" aria-labelledby="h-limits">
          <h2 className="ld-h2" id="h-limits">Know the limits</h2>
          <ul>{LIMITS.map((l) => <li key={l}>{l}</li>)}</ul>
        </section>
      </main>

      <footer className="ld-foot">
        <span>CineScout <span className="mono">v{health?.version ?? '0.1'}</span>, final-year project, NUST SEECS</span>
        <button className="link" onClick={onStart}>{open ? 'Go to the workspace' : 'Sign in to the workspace'}</button>
      </footer>
    </div>
  )
}
