export function Wordmark({ size = 22 }: { size?: number }) {
  return (
    <div className="wordmark">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
        <rect x="1" y="1" width="30" height="30" rx="9" fill="var(--surface-3)" />
        <ellipse cx="16" cy="16.5" rx="8" ry="9" fill="none" stroke="var(--contour)" strokeWidth="2.5" />
        <circle cx="16" cy="16.5" r="3.5" fill="var(--accent)" />
      </svg>
      <span>Cine<span>Scout</span></span>
    </div>
  )
}
