import { useEffect, useState } from 'react'
import { useApplications } from './hooks/useApplications'
import { api } from './api'
import type { Thread } from './types'
import { DashboardView } from './views/DashboardView'
import { InboxView } from './views/InboxView'
import { JobsView } from './views/JobsView'
import { PipelineView } from './views/PipelineView'

type Tab = 'dashboard' | 'pipeline' | 'jobs' | 'inbox'

const TABS: { id: Tab; label: string }[] = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'pipeline', label: 'Tracked' },
  { id: 'jobs', label: 'Discover' },
  { id: 'inbox', label: 'Email' },
]

const REVIEW_POLL_MS = 60_000

export default function App() {
  const [tab, setTab] = useState<Tab>('dashboard')
  const [threads, setThreads] = useState<Thread[]>([])
  const [threadsError, setThreadsError] = useState<string | null>(null)
  const [pendingReview, setPendingReview] = useState(0)
  const pipeline = useApplications()

  useEffect(() => {
    api
      .listThreads()
      .then(setThreads)
      .catch((err: unknown) =>
        setThreadsError(err instanceof Error ? err.message : 'Failed to load threads'),
      )
  }, [])

  // Unclassified-email badge on the Email tab — polls so new borderline
  // mail surfaces without a manual refresh.
  useEffect(() => {
    const load = () =>
      api
        .listThreads({ review: 'pending' })
        .then((t) => setPendingReview(t.length))
        .catch(() => {})
    load()
    const id = setInterval(load, REVIEW_POLL_MS)
    return () => clearInterval(id)
  }, [])

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center gap-1 border-b border-neutral-800 px-4 py-3">
        <h1 className="mr-4 text-base font-semibold">Job Search</h1>
        <nav className="flex gap-1">
          {TABS.map(({ id, label }) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`rounded-lg px-3 py-1.5 text-sm transition-colors ${
                tab === id
                  ? 'bg-neutral-800 text-white'
                  : 'text-neutral-400 hover:bg-neutral-900 hover:text-neutral-200'
              }`}
            >
              {label}
              {id === 'inbox' && pendingReview > 0 && (
                <span className="ml-1.5 rounded-full bg-amber-600 px-1.5 py-0.5 text-xs font-medium text-white">
                  {pendingReview}
                </span>
              )}
            </button>
          ))}
        </nav>
      </header>
      <main className="flex-1">
        {tab === 'dashboard' && (
          <DashboardView
            applications={pipeline.applications}
            threads={threads}
            loading={pipeline.loading}
            error={pipeline.error ?? threadsError}
          />
        )}
        {tab === 'pipeline' && (
          <PipelineView
            applications={pipeline.applications}
            loading={pipeline.loading}
            error={pipeline.error}
            onStageChange={pipeline.setStage}
            onDelete={pipeline.remove}
            onCreate={pipeline.create}
          />
        )}
        {tab === 'inbox' && <InboxView />}
        {tab === 'jobs' && <JobsView />}
      </main>
    </div>
  )
}
