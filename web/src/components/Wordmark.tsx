import '@fontsource-variable/instrument-sans/wght.css'

/** The mark: a C drawn as the ring of heart muscle in a short-axis slice; the dot is the chosen frequency. */
export function Wordmark({ size = 28 }: { size?: number }) {
  return (
    <div className="wordmark">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
        <path d="M23.04 24.41A11.5 11.5 0 1 1 23.04 7.59" fill="none" stroke="var(--contour)" strokeWidth="5" strokeLinecap="round" />
        <circle cx="27" cy="16" r="3.8" fill="var(--accent)" />
      </svg>
      <span>Cine<span>Scout</span></span>
    </div>
  )
}
