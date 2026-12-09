import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, type AnalysisResult, type Issue, type JobStatus } from './api/client'
import { TopBar } from './components/TopBar'
import { Upload } from './components/Upload'
import { Analysing } from './components/Analysing'
import { Result } from './components/Result'

type View =
  | { kind: 'upload' }
  | { kind: 'run'; id: string; status?: JobStatus; lost?: string }
  | { kind: 'result'; id: string; result: AnalysisResult }

export default function App() {
  const [view, setView] = useState<View>({ kind: 'upload' })
  const [files, setFiles] = useState<File[]>([])
  const [problem, setProblem] = useState<{ issues?: Issue[]; message?: string; retry?: boolean }>()
  const [submitting, setSubmitting] = useState(false)
  const poll = useRef<number | undefined>(undefined)
  const live = useRef<HTMLDivElement>(null)

  const stopPolling = () => window.clearTimeout(poll.current)

  const watch = useCallback((id: string) => {
    const tick = async () => {
      try {
        const s = await api.status(id)
        if (s.stage === 'done' && s.result) {
          setView({ kind: 'result', id, result: s.result })
          const sel = s.result.selection
          if (live.current)
            live.current.textContent = sel.abstain
              ? 'Analysis finished. Review manually.'
              : `Analysis finished. Recommended image ${sel.image_no}.`
          return
        }
        if (s.stage === 'failed') {
          setProblem({ issues: s.issues })
          setView({ kind: 'upload' })
          return
        }
        setView({ kind: 'run', id, status: s })
        poll.current = window.setTimeout(tick, 1000)
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) {
          setView({ kind: 'run', id, lost: 'The server restarted, so this analysis was lost. Please upload again — your files are kept.' })
        } else if (e instanceof ApiError && e.status === 401) {
          setProblem({ message: e.message })
          setView({ kind: 'upload' })
        } else {
          poll.current = window.setTimeout(tick, 2000) // transient network error: keep trying
        }
      }
    }
    tick()
  }, [])

  useEffect(() => stopPolling, [])
  useEffect(() => {
    const onScroll = () => document.documentElement.style.setProperty('--edge', window.scrollY > 4 ? '1' : '0')
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useEffect(() => { window.scrollTo({ top: 0 }) }, [view.kind])

  const analyse = async () => {
    setProblem(undefined)
    setSubmitting(true)
    try {
      const { id } = await api.create(files)
      setView({ kind: 'run', id })
      watch(id)
    } catch (e) {
      setProblem({ message: e instanceof Error ? e.message : String(e), retry: true })
    } finally {
      setSubmitting(false)
    }
  }

  const reset = () => {
    stopPolling()
    setView({ kind: 'upload' })
  }

  return (
    <>
      <TopBar
        label={view.kind === 'result' ? `${view.result.series_label} · ${view.result.n_images} images` : undefined}
        onNew={view.kind === 'result' ? () => { setFiles([]); setProblem(undefined); reset() } : undefined}
      />
      <div ref={live} className="sr-only" aria-live="polite" />
      <main>
        {view.kind === 'upload' && (
          <Upload files={files} setFiles={(f) => { setFiles(f); setProblem(undefined) }} onAnalyse={analyse}
                  submitting={submitting} problem={problem} />
        )}
        {view.kind === 'run' && <Analysing status={view.status} lost={view.lost} onCancel={reset} />}
        {view.kind === 'result' && <Result id={view.id} result={view.result} />}
      </main>
      <footer className="caption">
        Research prototype · Not for clinical decisions ·{' '}
        {view.kind === 'result'
          ? <span className="num">v{view.result.versions.app} · {view.result.versions.selector}</span>
          : 'v0.1'}
      </footer>
    </>
  )
}
