import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { Application, Thread } from '../types'
import { SourceBadge } from '../components/badges'
import { GmailBar, type GmailStatus } from '../components/GmailBar'
import { TrackedOrgs } from '../components/TrackedOrgs'

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return 'just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function InboxView() {
  const [threads, setThreads] = useState<Thread[]>([])
  const [applications, setApplications] = useState<Application[]>([])
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [connecting, setConnecting] = useState(false)
  const [unlinkedOnly, setUnlinkedOnly] = useState(false)
  const [reviewOnly, setReviewOnly] = useState(false)

  const loadThreads = useCallback(async () => {
    const [threadData, appData, gmailData] = await Promise.all([
      api.listThreads({ unlinkedOnly, review: reviewOnly ? 'pending' : undefined }),
      api.listApplications(),
      api.gmailStatus(),
    ])
    setThreads(threadData)
    setApplications(appData)
    setGmail(gmailData)
  }, [unlinkedOnly, reviewOnly])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    loadThreads()
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load inbox')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [loadThreads])

  const linkThread = async (threadId: number, applicationId: number | null) => {
    setError(null)
    try {
      await api.updateThread(threadId, { application_id: applicationId })
      await loadThreads()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to link thread')
    }
  }

  const reviewThread = async (threadId: number, verdict: 'relevant' | 'junk') => {
    setError(null)
    try {
      await api.updateThread(threadId, { review_verdict: verdict })
      await loadThreads()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save review')
    }
  }

  return (
    <div className="flex flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Inbox</h2>
        <div className="flex items-center gap-2">
          <GmailBar
            gmail={gmail}
            syncing={syncing}
            connecting={connecting}
            onSyncingChange={setSyncing}
            onConnectingChange={setConnecting}
            onSynced={loadThreads}
            onError={setError}
            onNotice={setNotice}
          />
          <label className="flex items-center gap-2 text-sm text-neutral-400">
            <input
              type="checkbox"
              checked={unlinkedOnly}
              onChange={(e) => setUnlinkedOnly(e.target.checked)}
              className="accent-sky-500"
            />
            Unlinked only
          </label>
          <label className="flex items-center gap-2 text-sm text-neutral-400">
            <input
              type="checkbox"
              checked={reviewOnly}
              onChange={(e) => setReviewOnly(e.target.checked)}
              className="accent-amber-500"
            />
            Needs review
          </label>
        </div>
      </div>

      <TrackedOrgs onChanged={loadThreads} />

      {notice && <p className="text-sm text-emerald-400">{notice}</p>}
      {error && <p className="text-sm text-red-400">{error}</p>}
      {loading && <p className="text-neutral-400">Loading inbox…</p>}
      {!loading && !error && threads.length === 0 && (
        <p className="text-neutral-400">
          {gmail?.connected
            ? 'No job-related threads yet — run Sync now or wait for the next scheduled sync.'
            : 'Connect Gmail above to start syncing job-related mail.'}
        </p>
      )}

      <ul className="flex flex-col gap-2">
        {threads.map((thread) => (
          <ThreadRow
            key={thread.id}
            thread={thread}
            applications={applications}
            onLink={(appId) => void linkThread(thread.id, appId)}
            onReview={(verdict) => reviewThread(thread.id, verdict)}
          />
        ))}
      </ul>
    </div>
  )
}

function ThreadRow({
  thread,
  applications,
  onLink,
  onReview,
}: {
  thread: Thread
  applications: Application[]
  onLink: (applicationId: number | null) => void
  onReview: (verdict: 'relevant' | 'junk') => Promise<void>
}) {
  const [reviewing, setReviewing] = useState(false)

  const submitReview = async (verdict: 'relevant' | 'junk') => {
    setReviewing(true)
    try {
      await onReview(verdict)
    } finally {
      setReviewing(false)
    }
  }
  const linkedApp =
    thread.application_id == null
      ? null
      : applications.find((a) => a.id === thread.application_id)

  return (
    <li className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
      <div className="flex items-center gap-2">
        <SourceBadge source={thread.source} />
        {thread.application_id == null ? (
          <select
            value=""
            onChange={(e) => e.target.value && onLink(Number(e.target.value))}
            className="rounded-md bg-neutral-900 px-2 py-1 text-xs text-amber-300 outline-none focus:ring-1 focus:ring-sky-500"
          >
            <option value="">unlinked — assign…</option>
            {applications.map((a) => (
              <option key={a.id} value={a.id}>
                {a.company} — {a.role}
              </option>
            ))}
          </select>
        ) : (
          <span className="rounded-full bg-emerald-950 px-2 py-0.5 text-xs text-emerald-300">
            {linkedApp ? `${linkedApp.company} — ${linkedApp.role}` : `app #${thread.application_id}`}
          </span>
        )}
        {!thread.needs_review && (
          <button
            onClick={() => void submitReview('junk')}
            disabled={reviewing}
            title="Hide this thread and label it junk for classifier training"
            className="rounded-md px-2 py-0.5 text-xs text-neutral-500 hover:bg-red-950 hover:text-red-300 disabled:opacity-50"
          >
            {reviewing ? 'Saving…' : 'Junk'}
          </button>
        )}
        <span className="ml-auto text-xs text-neutral-500">{timeAgo(thread.last_message_at)}</span>
      </div>
      {thread.needs_review && (
        <div className="mt-2 flex items-center gap-2">
          <span className="rounded-full bg-amber-950 px-2 py-0.5 text-xs text-amber-300">
            unsure — score {thread.match_score}
          </span>
          <button
            onClick={() => void submitReview('relevant')}
            disabled={reviewing}
            className="rounded-md bg-emerald-700 px-2 py-0.5 text-xs font-medium hover:bg-emerald-600 disabled:opacity-50"
          >
            {reviewing ? 'Saving…' : 'Relevant'}
          </button>
          <button
            onClick={() => void submitReview('junk')}
            disabled={reviewing}
            className="rounded-md bg-neutral-800 px-2 py-0.5 text-xs font-medium text-neutral-300 hover:bg-neutral-700 disabled:opacity-50"
          >
            Junk
          </button>
        </div>
      )}
      <p className="mt-2 text-sm font-medium">{thread.subject}</p>
      <p className="text-xs text-neutral-400">
        {thread.counterpart ?? 'Unknown sender'}
        {thread.snippet ? ` — ${thread.snippet}` : ''}
      </p>
    </li>
  )
}
