import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { demo, PICK, srcOf } from '../lib/demo'
import { fmtHz } from '../lib/format'

const BEATS = [
  ['The heart goes to the centre of the magnet', 'At 3 T the field around the heart is never perfectly even, so a bSSFP scan can put dark bands across it.'],
  ['The scanner takes a set of quick pictures', 'This is the frequency scout: the same slice each time, with the frequency moved one step. The bands move with it.'],
  ['CineScout proposes one', `For this patient it is image ${demo.pick}. The full CINE scan then uses that offset.`],
]
const clamp = (x: number) => Math.min(1, Math.max(0, x))
const SLIDE_END = 0.4
const SCOUT_END = 0.76

// Side view of a patient on the table. Feet at x = 0, top of the head at x = 333, table surface at y = 0.
const BODY = 'M4 -2C1 -12 1 -27 5 -35C8 -40 15 -39 17 -33C19 -25 21 -20 28 -19C52 -19 74 -27 96 -33C112 -37 128 -33 146 -33' +
  'C164 -33 176 -38 194 -40C214 -43 232 -48 250 -46C264 -44 272 -37 281 -29C285 -26 289 -24 293 -24L294 -5C284 -3 276 0 264 0' +
  'L150 0C132 0 122 -5 108 -5C84 -5 50 -1 14 0C9 0 5 0 4 -2Z'

function Patient() {
  return (
    <g>
      <rect className="st-table" x="-34" y="1" width="410" height="9" rx="4.5" />
      <path className="st-cushion" d="M78 1C88 -18 106 -20 124 1Z" />
      <rect className="st-cushion" x="286" y="-6" width="44" height="7" rx="3.5" />
      <path className="st-body" d={BODY} />
      <ellipse className="st-body" cx="311" cy="-23" rx="22" ry="17" />
      <path className="st-arm" d="M262 -27C240 -19 214 -15 190 -15C172 -15 160 -13 146 -10" />
    </g>
  )
}

/** Scrolling sets three CSS variables; the stylesheet turns them into transforms and opacity. */
export function ScanStory() {
  const root = useRef<HTMLElement>(null)
  const [beat, setBeat] = useState(0)

  useEffect(() => {
    const el = root.current
    if (!el || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let raf = 0
    const update = () => {
      raf = 0
      const r = el.getBoundingClientRect()
      const p = clamp(-r.top / Math.max(1, r.height - innerHeight))
      el.style.setProperty('--in', clamp(p / SLIDE_END).toFixed(4))
      el.style.setProperty('--n', (clamp((p - SLIDE_END) / (SCOUT_END - SLIDE_END)) * demo.images.length).toFixed(3))
      el.style.setProperty('--pick', clamp((p - SCOUT_END) / 0.1).toFixed(3))
      setBeat(p < SLIDE_END ? 0 : p < SCOUT_END ? 1 : 2)
    }
    const on = () => { raf ||= requestAnimationFrame(update) }
    const seen = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) addEventListener('scroll', on, { passive: true })
      else removeEventListener('scroll', on)
      on() // also settles the ends after a fast jump
    })
    seen.observe(el)
    addEventListener('resize', on)
    return () => { seen.disconnect(); removeEventListener('scroll', on); removeEventListener('resize', on); cancelAnimationFrame(raf) }
  }, [])

  return (
    <section className="story" id="how" ref={root} aria-labelledby="h-story">
      <div className="story-pin">
        <div className="story-copy">
          <h2 className="ld-h2" id="h-story">A set of pictures before the real scan</h2>
          <ol>
            {BEATS.map(([t, d], i) => <li key={t} className={i === beat ? 'on' : ''}><h3>{t}</h3><p>{d}</p></li>)}
          </ol>
        </div>
        <div className="story-stage">
          <svg className="st-scanner" viewBox="126 36 740 330" role="img"
               aria-label="A patient on the table moves into the MRI scanner until the heart is at its centre">
            <defs>
              <clipPath id="st-front"><path d="M-400 0H606V400H-400Z" /><ellipse cx="606" cy="196" rx="60" ry="92" /></clipPath>
              <linearGradient id="st-shell" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor="#2a3747" /><stop offset="1" stopColor="#101720" />
              </linearGradient>
            </defs>
            <line className="st-floor" x1="126" x2="866" y1="357" y2="357" />
            <path className="st-base" d="M200 262H350L338 357H212Z" />
            <rect className="st-rail" x="186" y="256" width="420" height="6" rx="3" />
            <path className="st-shell" d="M606 44C700 44 760 46 792 52C832 60 850 124 850 196C850 268 832 332 792 342C760 349 700 350 606 350Z" />
            <ellipse className="st-shell" cx="606" cy="197" rx="102" ry="153" />
            <ellipse className="st-bore" cx="606" cy="196" rx="60" ry="92" />
            <g clipPath="url(#st-front)"><g className="st-move"><Patient /></g></g>
            <ellipse className="st-rim" cx="606" cy="196" rx="60" ry="92" />
            <g className="st-move st-ghost"><Patient /></g>
            <line className="st-iso" x1="716" x2="716" y1="62" y2="336" />
            <g className="st-move st-heart"><circle cx="246" cy="-25" r="15" /><circle cx="246" cy="-25" r="5" /></g>
          </svg>
          <ol className="st-scouts" aria-label="The scout images" style={{ '--count': demo.images.length } as CSSProperties}>
            {demo.images.map((d, i) => (
              <li key={d.no} className={i === PICK ? 'pick' : ''} style={{ '--i': i } as CSSProperties}>
                <span><img src={srcOf(d.no)} alt={`Image ${d.no}, ${fmtHz(d.hz)}`} width={520} height={640} decoding="async" /></span>
                <b className="mono">{d.no}</b>
              </li>
            ))}
          </ol>
          <p className="st-answer">Image {demo.pick}, {fmtHz(demo.images[PICK].hz)}</p>
        </div>
      </div>
    </section>
  )
}
