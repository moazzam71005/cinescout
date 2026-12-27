// Thin API client over the server-owned contract (types generated from OpenAPI, D7).
import { storage } from '../lib/storage'
import type { components } from './schema'

export type Schemas = components['schemas']
export type AnalysisResult = Schemas['AnalysisResult']
export type JobStatus = Schemas['JobStatus']
export type Issue = Schemas['Issue']
export type ImageRow = Schemas['ImageRow']
export type Fact = Schemas['FactOut']
export type Health = Schemas['Health']
export type Decision = Schemas['DecisionOut']
export type Advice = Schemas['AdviceOut']
export type Segmentation = Schemas['SegmentationOut']

const CODE_KEY = 'cinescout.accessCode'
export const accessCode = {
  get: () => storage.get(CODE_KEY) ?? '',
  set: (v: string) => storage.set(CODE_KEY, v),
  clear: () => storage.remove(CODE_KEY),
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, { ...init, headers: { 'x-access-code': accessCode.get(), ...(init.headers ?? {}) } })
  } catch {
    throw new ApiError(0, "Can't reach CineScout. Check your connection; your files are kept.")
  }
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : 'Something went wrong. Please try again.'
    throw new ApiError(res.status, detail)
  }
  return body as T
}

export const api = {
  health: () => call<Health>('/api/health'),
  /** 204 if the stored access code is accepted, ApiError(401) if not. */
  session: () => call<void>('/api/session'),
  create: (files: File[], neural?: boolean) => {
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f, (f as File & { relPath?: string }).relPath ?? f.name))
    if (neural !== undefined) fd.append('neural', String(neural))
    return call<Schemas['JobCreated']>('/api/analyses', { method: 'POST', body: fd })
  },
  status: (id: string) => call<JobStatus>(`/api/analyses/${id}`),
  feedback: (body: Schemas['FeedbackIn']) =>
    call<void>('/api/feedback', { method: 'POST', body: JSON.stringify(body), headers: { 'content-type': 'application/json' } }),
}
