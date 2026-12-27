import { describe, expect, it } from 'vitest'
import { filesFromDrop, isJunk } from './files'

const leaf = (name: string) => ({ isFile: true, isDirectory: false, name, file: (ok: (f: File) => void) => ok(new File(['x'], name)) })
/** Browsers hand out folder entries in batches; an empty batch means the end. */
const folder = (name: string, children: unknown[], batch = 100) => ({
  isFile: false, isDirectory: true, name,
  createReader: () => {
    let at = 0
    return { readEntries: (ok: (e: unknown[]) => void) => { const part = children.slice(at, at + batch); at += batch; ok(part) } }
  },
})
const drop = (...entries: unknown[]) =>
  ({ items: entries.map((e) => ({ webkitGetAsEntry: () => e })), files: [] }) as unknown as DataTransfer
const paths = (files: File[]) => files.map((f) => (f as File & { relPath: string }).relPath)

describe('dropped files', () => {
  it('reads nested folders and keeps their paths', async () => {
    const files = await filesFromDrop(drop(folder('scout', [leaf('1.dcm'), folder('more', [leaf('2.dcm')])]), leaf('3.dcm')))
    expect(paths(files)).toEqual(['scout/1.dcm', 'scout/more/2.dcm', '3.dcm'])
  })

  it('reads every batch of a large folder', async () => {
    const many = Array.from({ length: 13 }, (_, i) => leaf(`${i}.dcm`))
    expect(await filesFromDrop(drop(folder('scout', many, 5)))).toHaveLength(13)
  })

  it('falls back to the plain file list where folders are not supported', async () => {
    const f = new File(['x'], 'a.zip')
    expect(await filesFromDrop({ items: [], files: [f] } as unknown as DataTransfer)).toEqual([f])
  })

  it('knows the files that are never images', () => {
    expect(['.DS_Store', 'DICOMDIR', 'dicomdir', 'img1.dcm'].map((n) => isJunk(new File([], n)))).toEqual([true, true, true, false])
  })
})
