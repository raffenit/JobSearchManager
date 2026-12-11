import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { JobListing } from '../types'
import { SourceBadge } from '../components/badges'

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function JobsView() {
  const [listings, setListings] = useState<JobListing[]>([])
  const [loading, setLoading] = useState(true)
  const [polling, setPolling] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setListings(await api.listListings())
  }, [])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    load()
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load listings')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [load])

  const poll = async () => {
    setPolling(true)
    setError(null)
    setNotice(null)
    try {
      const stats = await api.pollListings()
      setNotice(
        `Polled ${stats.orgs} orgs: ${stats.fetched} fetched, ${stats.new} new` +
          (stats.errors.length ? ` (${stats.errors.length} errors)` : ''),
      )
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Poll failed')
    } finally {
      setPolling(false)
    }
  }

  return (
    <div className="flex flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Job listings</h2>
        <button
          onClick={() => void poll()}
          disabled={polling}
          className="rounded-lg bg-sky-600 px-3 py-1.5 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
        >
          {polling ? 'Polling…' : 'Poll career sites'}
        </button>
      </div>

      {notice && <p className="text-sm text-emerald-400">{notice}</p>}
      {error && <p className="text-sm text-red-400">{error}</p>}
      {loading && <p className="text-neutral-400">Loading listings…</p>}
      {!loading && !error && listings.length === 0 && (
        <div className="rounded-xl border border-dashed border-neutral-800 p-8 text-center text-neutral-400">
          <p>No listings yet.</p>
          <p className="mt-1 text-xs">
            Add a careers URL to a tracked org in the Inbox, then hit “Poll career sites”.
          </p>
        </div>
      )}

      <ul className="flex flex-col gap-2">
        {listings.map((listing) => (
          <ListingRow key={listing.id} listing={listing} />
        ))}
      </ul>
    </div>
  )
}

function ListingRow({ listing }: { listing: JobListing }) {
  return (
    <li className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
      <div className="flex items-center gap-2">
        <SourceBadge source={listing.source} />
        <span className="text-xs text-neutral-500">{listing.company}</span>
        <span className="ml-auto text-xs text-neutral-500">seen {timeAgo(listing.last_seen_at)}</span>
      </div>
      <a
        href={listing.url}
        target="_blank"
        rel="noreferrer"
        className="mt-2 block text-sm font-medium text-sky-300 hover:text-sky-200"
      >
        {listing.title}
      </a>
      <p className="text-xs text-neutral-400">
        {listing.location ?? 'Location not listed'}
        {listing.status !== 'new' ? ` — ${listing.status}` : ''}
      </p>
    </li>
  )
}
