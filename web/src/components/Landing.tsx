import { ArrowRight, Heartbeat, Scan, ShieldCheck, Waveform, SealCheck, Gauge, HandPalm } from '@phosphor-icons/react'
import { Wordmark } from './Wordmark'
import { FeaturedFrame, ScoutVisual } from './ScoutVisual'

type Props = { needCode: boolean; signedIn: boolean; onStart: () => void }

const STEPS = [
  { icon: ShieldCheck, title: 'Read and de-identify', body: 'Names, IDs and dates are stripped on arrival. Images are ordered by instance number, so gaps are caught, not hidden.' },
  { icon: Heartbeat, title: 'Find the heart', body: 'A cardiac U-Net outlines the left-ventricular muscle on every offset and votes on one shared contour.' },
  { icon: Waveform, title: 'Measure the banding', body: 'Signal evenness, dark-band coverage and trough depth are measured inside the muscle for all 13 offsets.' },
  { icon: SealCheck, title: 'Recommend and explain', body: 'The most even image wins. Each sentence of the report cites a measurement and is checked before you see it.' },
]

export function Landing({ needCode, signedIn, onStart }: Props) {
  const cta = !needCode || signedIn ? 'Open workspace' : 'Sign in to start'
  return (
    <div className="landing">
      <header className="nav">
        <Wordmark />
        <nav aria-label="Page">
          <a href="#how">How it works</a>
          <a href="#trust">Safeguards</a>
          <button className="btn btn-glass" onClick={onStart}>{!needCode || signedIn ? 'Open' : 'Sign in'}</button>
        </nav>
      </header>

      <section className="hero-block" aria-labelledby="h-hero">
        <div className="hero-copy">
          <span className="eyebrow"><Scan size={14} aria-hidden="true" /> Cardiac MRI · bSSFP frequency scouts</span>
          <h1 id="h-hero" className="hero-title">Find the cleanest frequency offset in seconds.</h1>
          <p className="hero-sub">
            CineScout reads a frequency-scout series, outlines the heart and measures banding at every offset.
            It recommends the most even image and explains why, citing the measurements.
          </p>
          <div className="row">
            <button className="btn btn-primary btn-lg" onClick={onStart}>
              {cta} <ArrowRight size={18} weight="bold" aria-hidden="true" />
            </button>
            <a className="btn btn-ghost btn-lg" href="#how">How it works</a>
          </div>
          <dl className="hero-meta">
            <div><dt>Offsets</dt><dd className="mono">13 · −150 to +150 Hz</dd></div>
            <div><dt>Per series</dt><dd className="mono">under 30 s</dd></div>
            <div><dt>Report</dt><dd className="mono">every claim checked</dd></div>
          </dl>
        </div>
        <figure className="hero-panel">
          <div className="panel-chrome" aria-hidden="true">
            <span className="mono">SAX scout · 13 offsets</span>
            <span className="pill accent mono">image 8 · most even</span>
          </div>
          <div className="featured">
            <FeaturedFrame />
            <dl className="readout">
              <div><dt>Recommended</dt><dd className="mono big">Image 8</dd></div>
              <div><dt>Homogeneity</dt><dd className="mono">0.98</dd></div>
              <div><dt>Muscle in a dark band</dt><dd className="mono">0.0%</dd></div>
              <div><dt>Acceptable</dt><dd className="mono ok">images 7–9</dd></div>
            </dl>
          </div>
          <ScoutVisual />
          <figcaption className="caption">Illustration. The dark band moves with the offset; CineScout picks the image where it misses the heart.</figcaption>
        </figure>
      </section>

      <section id="how" className="section" aria-labelledby="h-how">
        <h2 id="h-how" className="section-title">From upload to a reasoned pick</h2>
        <p className="section-sub">Four steps, all on the server, no tuning knobs. The same series always gives the same answer.</p>
        <ol className="steps">
          {STEPS.map(({ icon: Icon, title, body }, i) => (
            <li key={title} className="step-card">
              <span className="step-icon"><Icon size={22} aria-hidden="true" /></span>
              <span className="mono step-no">{String(i + 1).padStart(2, '0')}</span>
              <h3 className="headline">{title}</h3>
              <p className="callout muted">{body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section id="trust" className="section trust" aria-labelledby="h-trust">
        <div>
          <h2 id="h-trust" className="section-title">Built to say “I'm not sure”</h2>
          <p className="section-sub">
            When two offsets tie far apart, the heart isn't found, or the protocol looks unfamiliar, CineScout stops and asks for a manual review instead of guessing.
          </p>
        </div>
        <ul className="trust-list">
          <li><HandPalm size={20} aria-hidden="true" /><span><b>Abstains when unsure.</b> Shows the reason and still lays out every image for you.</span></li>
          <li><SealCheck size={20} aria-hidden="true" /><span><b>Verified wording.</b> A sentence that cites a wrong number or image is rejected.</span></li>
          <li><Gauge size={20} aria-hidden="true" /><span><b>Image numbers first.</b> Hz values stay hedged until the scanner's sign convention is confirmed.</span></li>
          <li><ShieldCheck size={20} aria-hidden="true" /><span><b>Nothing stored.</b> Uploaded files are deleted when the analysis ends; results expire after 30 minutes.</span></li>
        </ul>
      </section>

      <section className="section cta-band">
        <h2 className="section-title">Ready with a scout series?</h2>
        <button className="btn btn-primary btn-lg" onClick={onStart}>
          {cta} <ArrowRight size={18} weight="bold" aria-hidden="true" />
        </button>
      </section>
    </div>
  )
}
