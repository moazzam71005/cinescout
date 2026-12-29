import { useEffect, useRef } from 'react'
import { AnimatePresence, motion, useReducedMotion, type PanInfo } from 'motion/react'
import { CaretLeft, CaretRight, X } from '@phosphor-icons/react'
import type { ImageRow } from '../api/client'
import { altFor, fmtHz, num3, pct } from '../lib/format'
import { Layered } from './Layered'

// Apple momentum projection (WWDC 2018 "Designing Fluid Interfaces"), d = 0.99 for a snappier sheet.
const project = (v: number, d = 0.99) => ((v / 1000) * d) / (1 - d)

type Props = { rows: ImageRow[]; index: number | null; recommended: number | null; onIndex: (n: number | null) => void }

export function Sheet({ rows, index, recommended, onIndex }: Props) {
  const reduce = useReducedMotion()
  const closeBtn = useRef<HTMLButtonElement>(null)
  const ref = useRef<HTMLDivElement>(null)
  const opener = useRef<HTMLElement | null>(null)
  const pos = rows.findIndex((r) => r.image_no === index)
  const row = pos >= 0 ? rows[pos] : null

  useEffect(() => {
    if (index == null) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onIndex(null)
      if (e.key === 'ArrowRight' && pos < rows.length - 1) onIndex(rows[pos + 1].image_no)
      if (e.key === 'ArrowLeft' && pos > 0) onIndex(rows[pos - 1].image_no)
      if (e.key === 'Tab' && ref.current) {
        const f = Array.from(ref.current.querySelectorAll<HTMLElement>('button:not(:disabled)'))
        const i = f.indexOf(document.activeElement as HTMLElement)
        if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus() }
        else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus() }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [index, pos, rows, onIndex])

  // Focus moves in once and back out once. Stepping between images must leave it on the arrow that was pressed.
  const isOpen = row != null
  useEffect(() => {
    if (isOpen) {
      opener.current = document.activeElement as HTMLElement
      closeBtn.current?.focus()
    } else if (opener.current) {
      opener.current.focus()
      opener.current = null
    }
  }, [isOpen])

  // At either end the arrow is switched off, which would drop the focus out of the dialog.
  useEffect(() => {
    if (isOpen && !ref.current?.contains(document.activeElement)) closeBtn.current?.focus()
  }, [isOpen, index])

  const onDragEnd = (_: unknown, info: PanInfo) => {
    const h = ref.current?.offsetHeight ?? 500
    const end = info.offset.y + project(info.velocity.y)
    if (end > h * 0.3 || info.velocity.y > 800) onIndex(null)
  }

  const spring = reduce ? { duration: 0.15 } : { type: 'spring' as const, bounce: 0, duration: 0.3 }

  return (
    <AnimatePresence>
      {row && (
        <>
          <motion.div key="scrim" className="scrim" onClick={() => onIndex(null)}
                      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} />
          <div key="pos" className="sheet-pos">
          <motion.div ref={ref} className="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-t"
                      initial={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.92 }}
                      animate={{ opacity: 1, scale: 1 }}
                      exit={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.92, transition: { type: 'spring', bounce: 0.15, duration: 0.3 } }}
                      transition={spring}
                      drag={reduce ? false : 'y'} dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: 0.08, bottom: 0.9 }}
                      dragSnapToOrigin onDragEnd={onDragEnd}>
            <div className="grab" aria-hidden="true" />
            <Layered row={row} overlay alt={altFor(row, row.image_no === recommended)} />
            <div className="row spread" style={{ marginTop: '.75rem' }}>
              <div>
                <div className="title num" id="sheet-t">Image {row.image_no} · {fmtHz(row.offset_hz)}</div>
                <div className="caption num">
                  {row.homogeneity == null ? 'No heart muscle found'
                    : `Homogeneity ${num3(row.homogeneity)} · ${pct(row.banded_fraction)} in a dark band`}
                  {row.image_no === recommended ? ' · recommended' : ''}
                </div>
              </div>
              <div className="row" style={{ gap: '.5rem' }}>
                <button className="btn btn-plain" aria-label="Previous image" disabled={pos <= 0}
                        onClick={() => onIndex(rows[pos - 1].image_no)}><CaretLeft size={18} aria-hidden="true" /></button>
                <button className="btn btn-plain" aria-label="Next image" disabled={pos >= rows.length - 1}
                        onClick={() => onIndex(rows[pos + 1].image_no)}><CaretRight size={18} aria-hidden="true" /></button>
                <button ref={closeBtn} className="btn btn-plain" onClick={() => onIndex(null)}>
                  <X size={16} aria-hidden="true" /> Close
                </button>
              </div>
            </div>
          </motion.div>
          </div>
        </>
      )}
    </AnimatePresence>
  )
}
