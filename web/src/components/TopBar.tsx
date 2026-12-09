import { Plus } from '@phosphor-icons/react'

export function TopBar({ label, onNew }: { label?: string; onNew?: () => void }) {
  return (
    <header className="bar">
      <div className="wordmark">
        <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
          <ellipse cx="16" cy="16" rx="9" ry="10" fill="none" stroke="var(--contour)" strokeWidth="3" />
          <circle cx="16" cy="16" r="4" fill="var(--accent)" />
        </svg>
        <span>Cine<span>Scout</span></span>
      </div>
      {label && <div className="callout muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</div>}
      {onNew ? (
        <button className="link row" style={{ gap: '.3rem' }} onClick={onNew}>
          <Plus size={16} aria-hidden="true" /> New analysis
        </button>
      ) : <span />}
    </header>
  )
}
