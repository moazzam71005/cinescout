// Collect files from a drop (folders included) or a file input. Nothing is parsed client-side.
type Entry = FileSystemEntry

function readAll(reader: FileSystemDirectoryReader): Promise<Entry[]> {
  return new Promise((resolve, reject) => {
    const all: Entry[] = []
    const next = () =>
      reader.readEntries((batch) => {
        if (!batch.length) return resolve(all)
        all.push(...batch)
        next()
      }, reject)
    next()
  })
}

async function walk(entry: Entry, prefix: string, out: File[]) {
  if (entry.isFile) {
    const file = await new Promise<File>((res, rej) => (entry as FileSystemFileEntry).file(res, rej))
    Object.defineProperty(file, 'relPath', { value: prefix + file.name })
    out.push(file)
  } else if (entry.isDirectory) {
    const children = await readAll((entry as FileSystemDirectoryEntry).createReader())
    for (const c of children) await walk(c, `${prefix}${entry.name}/`, out)
  }
}

export async function filesFromDrop(dt: DataTransfer): Promise<File[]> {
  const items = Array.from(dt.items ?? [])
  const entries = items.map((i) => i.webkitGetAsEntry?.()).filter(Boolean) as Entry[]
  if (!entries.length) return Array.from(dt.files)
  const out: File[] = []
  for (const e of entries) await walk(e, '', out)
  return out
}

export const isJunk = (f: File) => f.name.startsWith('.') || f.name.toUpperCase() === 'DICOMDIR'
