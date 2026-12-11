import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Thread } from '../types'
import { SourceBadge } from '../components/badges'

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return 'just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function InboxView() {
  const [threads, setThreads] = useState<Thread[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unlinkedOnly, setUnlinkedOnly] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    api
      .listThreads({ unlinkedOnly })
      .then((data) => {
        if (!cancelled) setThreads(data)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load inbox')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [unlinkedOnly])

  return (
    <div className="flex flex-col gap-4 p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">Inbox</h2>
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

      {loading && <p className="text-neutral-400">Loading inbox…</p>}
      {error && <p className="text-red-400">{error}</p>}
      {!loading && !error && threads.length === 0 && (
        <p className="text-neutral-400">
          No threads yet — Gmail sync and board alerts land here once integrations are wired up.
        </p>
      )}

      <ul className="flex flex-col gap-2">
        {threads.map((thread) => (
          <li key={thread.id} className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
            <div className="flex items-center gap-2">
              <SourceBadge source={thread.source} />
              {thread.application_id == null && (
                <span className="rounded-full bg-amber-950 px-2 py-0.5 text-xs text-amber-300">unlinked</span>
              )}
              <span className="ml-auto text-xs text-neutral-500">{timeAgo(thread.last_message_at)}</span>
            </div>
            <p className="mt-2 text-sm font-medium">{thread.subject}</p>
            <p className="text-xs text-neutral-400">
              {thread.counterpart ?? 'Unknown sender'}
              {thread.snippet ? ` — ${thread.snippet}` : ''}
            </p>
          </li>
        ))}
      </ul>
    </div>
  )
}
