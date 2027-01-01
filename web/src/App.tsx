import { useCallback, useEffect, useRef, useState } from 'react'
import { accessCode, api, ApiError, type AnalysisResult, type Health, type Issue, type JobStatus } from './api/client'
import { TopBar } from './components/TopBar'
import { Upload } from './components/Upload'
import { Analysing } from './components/Analysing'
import { Result } from './components/Result'
import { Landing } from './components/Landing'
import { SignIn } from './components/SignIn'
import { isJunk } from './lib/files'
import { storage } from './lib/storage'

type View =
  | { kind: 'upload' }
  | { kind: 'run'; id: string; status?: JobStatus; lost?: string }
  | { kind: 'result'; id: string; result: AnalysisResult }

type Page = 'landing' | 'signin' | 'app'
const pageFromHash = (): Page => (location.hash === '#/signin' ? 'signin' : location.hash === '#/app' ? 'app' : 'landing')
const NEURAL_KEY = 'cinescout.neuralRanker'
const go = (p: Page) => { location.hash = p === 'landing' ? '#/' : `#/${p}` }

export default function App() {
  const [page, setPage] = useState<Page>(pageFromHash)
  const [health, setHealth] = useState<Health>()
  const [offline, setOffline] = useState(false)
  const [hasCode, setHasCode] = useState(!!accessCode.get())
  const [notice, setNotice] = useState<string>()
  const [view, setView] = useState<View>({ kind: 'upload' })
  const [files, setFiles] = useState<File[]>([])
  const [problem, setProblem] = useState<{ issues?: Issue[]; message?: string; retry?: boolean }>()
  const [submitting, setSubmitting] = useState(false)
  const [neuralChoice, setNeuralChoice] = useState(() => storage.get(NEURAL_KEY)) // null = server default
  const poll = useRef<number | undefined>(undefined)
  const active = useRef<object | undefined>(undefined) // the run the screen is waiting for; replies to any other are ignored
  const live = useRef<HTMLDivElement>(null)
  const needCode = health?.access_code_required ?? true
  const neural = health?.neural_available ? (neuralChoice ? neuralChoice === 'on' : health.neural_default) : undefined
  const setNeural = (on: boolean) => { const v = on ? 'on' : 'off'; storage.set(NEURAL_KEY, v); setNeuralChoice(v) }

  useEffect(() => {
    const on = () => setPage(pageFromHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])

  // Ask again on every screen, so the page never shows an old state, and keep trying while the server is away.
  useEffect(() => {
    let timer: number | undefined
    let left = false
    const ask = () => api.health().then(
      (h) => { if (!left) { setHealth(h); setOffline(false) } },
      () => { if (!left) { setOffline(true); timer = window.setTimeout(ask, 5000) } },
    )
    void ask()
    return () => { left = true; window.clearTimeout(timer) }
  }, [page, view.kind])

  // The workspace needs a code when the server asks for one.
  useEffect(() => {
    if (page === 'app' && health && needCode && !hasCode) go('signin')
  }, [page, health, needCode, hasCode])

  const stopPolling = () => {
    active.current = undefined
    window.clearTimeout(poll.current)
  }

  const expired = useCallback(() => {
    stopPolling()
    accessCode.clear()
    setHasCode(false)
    setNotice("That access code didn't work. Sign in again; your files are kept.")
    setView({ kind: 'upload' })
    go('signin')
  }, [])

  const watch = useCallback((id: string, run: object) => {
    const tick = async () => {
      try {
        const s = await api.status(id)
        if (active.current !== run) return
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
        if (active.current !== run) return
        if (e instanceof ApiError && e.status === 404) {
          setView({ kind: 'run', id, lost: 'The server restarted, so this analysis was lost. Please upload again — your files are kept.' })
        } else if (e instanceof ApiError && e.status === 401) {
          expired()
        } else {
          poll.current = window.setTimeout(tick, 2000) // transient network error: keep trying
        }
      }
    }
    tick()
  }, [expired])

  useEffect(() => stopPolling, [])
  useEffect(() => {
    const onScroll = () => document.documentElement.style.setProperty('--edge', window.scrollY > 4 ? '1' : '0')
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  // A file dropped beside the drop area would make the browser open it and leave the page, losing the result.
  useEffect(() => {
    const stay = (e: DragEvent) => e.preventDefault()
    window.addEventListener('dragover', stay)
    window.addEventListener('drop', stay)
    return () => { window.removeEventListener('dragover', stay); window.removeEventListener('drop', stay) }
  }, [])
  useEffect(() => { window.scrollTo({ top: 0 }) }, [view.kind, page])
  // An analysis takes a while, so the browser tab says when it is done. It never shows the image number or the series.
  useEffect(() => {
    const state = page !== 'app' ? '' : view.kind === 'run' ? (view.lost ? 'Upload again' : 'Analysing…') : view.kind === 'result' ? 'Result ready' : ''
    document.title = state ? `${state} · CineScout` : 'CineScout'
  }, [page, view])

  const analyse = async () => {
    setProblem(undefined)
    setSubmitting(true)
    const run = {}
    active.current = run
    try {
      const { id } = await api.create(files.filter((f) => !isJunk(f)), neural)
      if (active.current !== run) return // signed out while uploading
      setView({ kind: 'run', id })
      watch(id, run)
    } catch (e) {
      if (active.current !== run) return
      if (e instanceof ApiError && e.status === 401) expired()
      else setProblem({ message: e instanceof Error ? e.message : String(e), retry: true })
    } finally {
      setSubmitting(false)
    }
  }

  const reset = () => {
    stopPolling()
    setView({ kind: 'upload' })
  }

  const start = () => go(!needCode || hasCode ? 'app' : 'signin')

  if (page === 'landing') return <Landing needCode={needCode} signedIn={hasCode} health={health} offline={offline} onStart={start} />
  if (page === 'signin')
    return <SignIn notice={notice} onBack={() => go('landing')}
                   onDone={() => { setHasCode(true); setNotice(undefined); go('app') }} />

  const step = view.kind === 'upload' ? 0 : view.kind === 'run' ? 1 : 2
  return (
    <div className="app">
      <TopBar
        step={step}
        onHome={() => go('landing')}
        label={view.kind === 'result' ? `${view.result.series_label} · ${view.result.n_images} images` : undefined}
        onNew={view.kind === 'result' ? () => { setFiles([]); setProblem(undefined); reset() } : undefined}
        onSignOut={needCode ? () => { stopPolling(); accessCode.clear(); setHasCode(false); reset(); go('landing') } : undefined}
      />
      <div ref={live} className="sr-only" aria-live="polite" />
      <main>
        {view.kind === 'upload' && (
          <Upload files={files} setFiles={(f) => { setFiles(f); setProblem(undefined) }} onAnalyse={analyse}
                  submitting={submitting} problem={problem} health={health} offline={offline} neural={neural} setNeural={setNeural} />
        )}
        {view.kind === 'run' && <Analysing status={view.status} lost={view.lost} neural={neural} onCancel={reset} />}
        {view.kind === 'result' && <Result id={view.id} result={view.result} />}
      </main>
      <footer className="caption">
        Research prototype · Not for clinical decisions ·{' '}
        {view.kind === 'result'
          ? <span className="mono">v{view.result.versions.app} · {view.result.versions.selector}</span>
          : <span className="mono">v{health?.version ?? '0.1'}</span>}
      </footer>
    </div>
  )
}
