import { Check, Plus, SignOut } from '@phosphor-icons/react'
import { Wordmark } from './Wordmark'

const STEPS = ['Upload', 'Analyse', 'Review'] as const

type Props = { step: 0 | 1 | 2; label?: string; onNew?: () => void; onSignOut?: () => void; onHome: () => void }

export function TopBar({ step, label, onNew, onSignOut, onHome }: Props) {
  return (
    <header className="bar">
      <button className="home" onClick={onHome} aria-label="CineScout home"><Wordmark /></button>
      <ol className="stepper" aria-label="Steps">
        {STEPS.map((s, i) => (
          <li key={s} className={i < step ? 'done' : i === step ? 'now' : ''} aria-current={i === step ? 'step' : undefined}>
            <span className="step-dot mono">{i < step ? <Check size={11} weight="bold" aria-hidden="true" /> : i + 1}</span>
            <span className="step-lbl">{s}</span>
          </li>
        ))}
      </ol>
      <div className="bar-end">
        {label && <span className="caption mono bar-label">{label}</span>}
        {onNew && (
          <button className="btn btn-glass btn-sm" onClick={onNew}>
            <Plus size={15} aria-hidden="true" /> New analysis
          </button>
        )}
        {onSignOut && (
          <button className="icon-btn" onClick={onSignOut} aria-label="Sign out" title="Sign out">
            <SignOut size={18} aria-hidden="true" />
          </button>
        )}
      </div>
    </header>
  )
}
