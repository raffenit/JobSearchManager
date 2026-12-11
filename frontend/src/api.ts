import type { Application, ApplicationStage, MailSource, Message, Thread } from './types'

const BASE = '/api'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(`Request failed (${response.status}): ${detail}`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export interface ApplicationInput {
  company: string
  role: string
  source?: string
  stage?: ApplicationStage
  url?: string | null
  location?: string | null
  notes?: string | null
}

export const api = {
  listApplications: (stage?: ApplicationStage, q?: string) => {
    const params = new URLSearchParams()
    if (stage) params.set('stage', stage)
    if (q) params.set('q', q)
    const suffix = params.size ? `?${params}` : ''
    return request<Application[]>(`/applications${suffix}`)
  },
  createApplication: (input: ApplicationInput) =>
    request<Application>('/applications', { method: 'POST', body: JSON.stringify(input) }),
  updateApplication: (id: number, patch: Partial<ApplicationInput>) =>
    request<Application>(`/applications/${id}`, { method: 'PATCH', body: JSON.stringify(patch) }),
  deleteApplication: (id: number) =>
    request<void>(`/applications/${id}`, { method: 'DELETE' }),

  listThreads: (opts?: { source?: MailSource; unlinkedOnly?: boolean }) => {
    const params = new URLSearchParams()
    if (opts?.source) params.set('source', opts.source)
    if (opts?.unlinkedOnly) params.set('unlinked_only', 'true')
    const suffix = params.size ? `?${params}` : ''
    return request<Thread[]>(`/threads${suffix}`)
  },
  listMessages: (threadId: number) => request<Message[]>(`/threads/${threadId}/messages`),
  updateThread: (threadId: number, patch: { application_id: number | null }) =>
    request<Thread>(`/threads/${threadId}`, { method: 'PATCH', body: JSON.stringify(patch) }),

  gmailStatus: () =>
    request<{ configured: boolean; connected: boolean; email: string | null; last_sync_at: string | null }>(
      '/gmail/status',
    ),
  gmailAuthUrl: () => request<{ url: string }>('/gmail/auth-url'),
  gmailSyncNow: () =>
    request<{
      threads_new: number
      threads_updated: number
      messages_new: number
      skipped_unrelated: number
      linked: number
      errors: string[]
    }>('/gmail/sync', { method: 'POST' }),
}
