import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { Application, Thread } from '../types'
import { SourceBadge } from '../components/badges'
import { GmailBar, type GmailStatus } from '../components/GmailBar'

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

  const loadThreads = useCallback(async () => {
    const [threadData, appData, gmailData] = await Promise.all([
      api.listThreads({ unlinkedOnly }),
      api.listApplications(),
      api.gmailStatus(),
    ])
    setThreads(threadData)
    setApplications(appData)
    setGmail(gmailData)
  }, [unlinkedOnly])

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
        </div>
      </div>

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
}: {
  thread: Thread
  applications: Application[]
  onLink: (applicationId: number | null) => void
}) {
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
        <span className="ml-auto text-xs text-neutral-500">{timeAgo(thread.last_message_at)}</span>
      </div>
      <p className="mt-2 text-sm font-medium">{thread.subject}</p>
      <p className="text-xs text-neutral-400">
        {thread.counterpart ?? 'Unknown sender'}
        {thread.snippet ? ` — ${thread.snippet}` : ''}
      </p>
    </li>
  )
}
