import type {
  Application,
  ApplicationKind,
  BlockedSender,
  ApplicationStage,
  JobListing,
  JunkReason,
  LLMSettings,
  ListingStatus,
  MailSource,
  Message,
  ResumeInfo,
  Thread,
  TrackedOrg,
  UserProfile,
} from './types'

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
  kind?: ApplicationKind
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
  getApplication: (id: number) => request<Application>(`/applications/${id}`),
  analyzeApplication: (id: number, force = false) =>
    request<Application>(`/applications/${id}/analyze${force ? '?force=true' : ''}`, {
      method: 'POST',
    }),

  listThreads: (opts?: {
    source?: MailSource
    unlinkedOnly?: boolean
    review?: 'pending'
  }) => {
    const params = new URLSearchParams()
    if (opts?.source) params.set('source', opts.source)
    if (opts?.unlinkedOnly) params.set('unlinked_only', 'true')
    if (opts?.review) params.set('review', opts.review)
    const suffix = params.size ? `?${params}` : ''
    return request<Thread[]>(`/threads${suffix}`)
  },
  listMessages: (threadId: number) => request<Message[]>(`/threads/${threadId}/messages`),
  updateThread: (
    threadId: number,
    patch: {
      application_id?: number | null
      review_verdict?: 'relevant' | 'junk' | null
      junk_reason?: JunkReason | null
    },
  ) => request<Thread>(`/threads/${threadId}`, { method: 'PATCH', body: JSON.stringify(patch) }),
  listBlockedSenders: () => request<BlockedSender[]>('/blocked-senders'),
  createBlockedSender: (pattern: string) =>
    request<BlockedSender>('/blocked-senders', { method: 'POST', body: JSON.stringify({ pattern }) }),
  deleteBlockedSender: (id: number) =>
    request<void>(`/blocked-senders/${id}`, { method: 'DELETE' }),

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

  listTrackedOrgs: () => request<TrackedOrg[]>('/tracked-orgs'),
  createTrackedOrg: (input: {
    name: string
    domain: string
    domain_aliases?: string | null
    careers_url?: string | null
    is_staffing?: boolean
  }) =>
    request<TrackedOrg>('/tracked-orgs', { method: 'POST', body: JSON.stringify(input) }),
  updateTrackedOrg: (id: number, patch: {
    name?: string
    domain?: string
    domain_aliases?: string | null
    careers_url?: string | null
    is_staffing?: boolean
  }) =>
    request<TrackedOrg>(`/tracked-orgs/${id}`, { method: 'PATCH', body: JSON.stringify(patch) }),
  deleteTrackedOrg: (id: number) =>
    request<void>(`/tracked-orgs/${id}`, { method: 'DELETE' }),
  discoverOrgCareers: (id: number) =>
    request<{ careers_url: string | null; platform: string | null; adapter: string | null; pages_checked: number }>(
      `/tracked-orgs/${id}/discover-careers`,
      { method: 'POST' },
    ),

  listListings: (opts?: { status?: ListingStatus; source?: string; q?: string }) => {
    const params = new URLSearchParams()
    if (opts?.status) params.set('status', opts.status)
    if (opts?.source) params.set('source', opts.source)
    if (opts?.q) params.set('q', opts.q)
    const suffix = params.size ? `?${params}` : ''
    return request<JobListing[]>(`/listings${suffix}`)
  },
  pollListings: () =>
    request<{ orgs: number; fetched: number; new: number; updated: number; errors: string[] }>(
      '/listings/poll',
      { method: 'POST' },
    ),
  scoreListings: (force = false) =>
    request<{ scored: number; total: number; stale?: number; method?: string }>(
      `/listings/score${force ? '?force=true' : ''}`,
      { method: 'POST' },
    ),
  enrichListings: () => request<{ started: boolean }>('/listings/enrich', { method: 'POST' }),
  enrichStatus: () =>
    request<{ running: boolean; done: number; total: number; errors: number }>('/listings/enrich/status'),
  saveListing: (id: number) =>
    request<Application>(`/listings/${id}/save`, { method: 'POST' }),
  dismissListing: (id: number) =>
    request<JobListing>(`/listings/${id}/dismiss`, { method: 'POST' }),
  restoreListing: (id: number) =>
    request<JobListing>(`/listings/${id}/restore`, { method: 'POST' }),

  getProfile: () => request<UserProfile | null>('/profile'),
  saveProfile: (input: Partial<Omit<UserProfile, 'id' | 'updated_at'>>) =>
    request<UserProfile>('/profile', { method: 'PUT', body: JSON.stringify(input) }),
  uploadResume: async (file: File): Promise<UserProfile> => {
    const form = new FormData()
    form.append('file', file)
    const response = await fetch(`${BASE}/profile/resume`, { method: 'POST', body: form })
    if (!response.ok) {
      throw new Error(`Request failed (${response.status}): ${await response.text()}`)
    }
    return response.json() as Promise<UserProfile>
  },
  getResume: () => request<ResumeInfo>('/profile/resume'),
  getLlmSettings: () => request<LLMSettings>('/profile/llm'),
  saveLlmSettings: (providers: {
    name: string
    base_url: string
    api_key: string
    model: string
    embedding_model?: string
    embedding_batch?: boolean
  }[]) =>
    request<LLMSettings>('/profile/llm', { method: 'PUT', body: JSON.stringify({ providers }) }),
}
