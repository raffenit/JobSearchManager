import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { JobListing, ListingStatus } from '../types'
import { SourceBadge } from '../components/badges'

const STATUS_FILTERS: { id: ListingStatus | 'all'; label: string }[] = [
  { id: 'new', label: 'New' },
  { id: 'saved', label: 'Saved' },
  { id: 'dismissed', label: 'Dismissed' },
  { id: 'filtered', label: 'Filtered' },
  { id: 'all', label: 'All' },
]

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

const LEVEL_LABELS: Record<string, string> = {
  intern: 'Intern',
  junior: 'Junior',
  mid: 'Mid',
  senior: 'Senior',
  staff: 'Staff',
  manager: 'Manager',
  director: 'Director',
  vp: 'VP',
  c_level: 'C-Level',
}

function formatSalary(listing: JobListing): string | null {
  if (listing.salary_min == null || listing.salary_max == null) return null
  const fmt = (n: number) =>
    n >= 10000 ? `$${Math.round(n / 1000)}k` : `$${n.toLocaleString()}`
  return `${fmt(listing.salary_min)}–${fmt(listing.salary_max)}`
}

function scoreStyle(score: number | null): string {
  if (score == null) return 'bg-neutral-800 text-neutral-400'
  if (score >= 60) return 'bg-emerald-950 text-emerald-300'
  if (score >= 55) return 'bg-amber-950 text-amber-300'
  return 'bg-neutral-800 text-neutral-400'
}

export function JobsView() {
  const [listings, setListings] = useState<JobListing[]>([])
  const [status, setStatus] = useState<ListingStatus | 'all'>('new')
  const [loading, setLoading] = useState(true)
  const [polling, setPolling] = useState(false)
  const [scoring, setScoring] = useState(false)
  const [enriching, setEnriching] = useState<{ done: number; total: number } | null>(null)
  const [pendingId, setPendingId] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setListings(await api.listListings(status === 'all' ? {} : { status }))
  }, [status])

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

  const rescore = async (force = false) => {
    setScoring(true)
    setError(null)
    try {
      const result = await api.scoreListings(force)
      setNotice(
        result.stale === 0
          ? 'All scores current — nothing to rescore'
          : `Scored ${result.scored} of ${result.total} listings (${result.method ?? 'semantic'})`,
      )
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Scoring failed')
    } finally {
      setScoring(false)
    }
  }

  // Poll enrich progress while a backfill is running.
  useEffect(() => {
    if (!enriching) return
    const timer = setInterval(async () => {
      try {
        const s = await api.enrichStatus()
        setEnriching({ done: s.done, total: s.total })
        if (!s.running) {
          setEnriching(null)
          setNotice(`Enriched ${s.done} listings`)
          await load()
        }
      } catch {
        setEnriching(null)
      }
    }, 3000)
    return () => clearInterval(timer)
  }, [enriching !== null]) // eslint-disable-line react-hooks/exhaustive-deps

  const enrich = async () => {
    setError(null)
    try {
      const result = await api.enrichListings()
      if (result.started) setEnriching({ done: 0, total: 0 })
      else setNotice('Enrichment already running')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Enrich failed')
    }
  }

  const act = async (id: number, action: 'save' | 'dismiss' | 'restore') => {
    setPendingId(id)
    setError(null)
    setNotice(null)
    try {
      if (action === 'save') {
        await api.saveListing(id)
        setNotice('Saved to Tracked pipeline')
      } else if (action === 'dismiss') {
        await api.dismissListing(id)
        setNotice('Dismissed')
      } else {
        await api.restoreListing(id)
        setNotice('Restored to new listings')
      }
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : `${action} failed`)
    } finally {
      setPendingId(null)
    }
  }

  return (
    <div className="flex flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Discover</h2>
        <div className="flex items-center gap-2">
          <button
            onClick={() => void rescore()}
            disabled={scoring}
            title="Rescore listings with stale or missing scores"
            className="rounded-lg border border-neutral-700 px-3 py-1.5 text-sm text-neutral-300 hover:bg-neutral-800 disabled:opacity-50"
          >
            {scoring ? 'Scoring…' : 'Rescore'}
          </button>
          <button
            onClick={() => void rescore(true)}
            disabled={scoring}
            title="Force-rescore every listing (reuses cached embeddings)"
            className="rounded-lg border border-neutral-700 px-3 py-1.5 text-sm text-neutral-400 hover:bg-neutral-800 disabled:opacity-50"
          >
            Rescore all
          </button>
          <button
            onClick={() => void enrich()}
            disabled={enriching !== null}
            className="rounded-lg border border-neutral-700 px-3 py-1.5 text-sm text-neutral-300 hover:bg-neutral-800 disabled:opacity-50"
          >
            {enriching ? `Enriching ${enriching.done}/${enriching.total}…` : 'Fetch descriptions'}
          </button>
          <button
            onClick={() => void poll()}
            disabled={polling}
            className="rounded-lg bg-sky-600 px-3 py-1.5 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
          >
            {polling ? 'Polling…' : 'Poll career sites'}
          </button>
        </div>
      </div>

      <div className="flex gap-1">
        {STATUS_FILTERS.map((f) => (
          <button
            key={f.id}
            onClick={() => setStatus(f.id)}
            className={`rounded-full px-3 py-1 text-xs font-medium ${
              status === f.id
                ? 'bg-sky-600 text-white'
                : 'bg-neutral-800 text-neutral-400 hover:bg-neutral-700'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {notice && <p className="text-sm text-emerald-400">{notice}</p>}
      {error && <p className="text-sm text-red-400">{error}</p>}
      {loading && <p className="text-neutral-400">Loading listings…</p>}
      {!loading && !error && listings.length === 0 && (
        <div className="rounded-xl border border-dashed border-neutral-800 p-8 text-center text-neutral-400">
          <p>No {status === 'all' ? '' : `${status} `}listings{status === 'new' ? ' — check back after the next poll' : ''}.</p>
          <p className="mt-1 text-xs">
            Add a careers URL to a tracked org in Profile, then hit “Poll career sites”.
          </p>
        </div>
      )}

      <ul className="flex flex-col gap-2">
        {listings.map((listing) => (
          <ListingRow
            key={listing.id}
            listing={listing}
            pending={pendingId === listing.id}
            onSave={() => void act(listing.id, 'save')}
            onDismiss={() => void act(listing.id, 'dismiss')}
            onRestore={() => void act(listing.id, 'restore')}
          />
        ))}
      </ul>
    </div>
  )
}

function ListingRow({
  listing,
  pending,
  onSave,
  onDismiss,
  onRestore,
}: {
  listing: JobListing
  pending: boolean
  onSave: () => void
  onDismiss: () => void
  onRestore: () => void
}) {
  return (
    <li className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
      <div className="flex items-baseline gap-2">
        <span className="text-base font-semibold text-neutral-100">{listing.company}</span>
        <SourceBadge source={listing.source} subtle />
        {listing.match_score != null && (
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${scoreStyle(listing.match_score)}`}
            title="Semantic similarity of this posting's job content to your resume"
          >
            {listing.match_score}% match
          </span>
        )}
        {listing.seniority && (
          <span className="rounded-full bg-neutral-800 px-2 py-0.5 text-xs text-neutral-400">
            {LEVEL_LABELS[listing.seniority] ?? listing.seniority}
          </span>
        )}
        {formatSalary(listing) && (
          <span className="rounded-full bg-emerald-950 px-2 py-0.5 text-xs font-medium text-emerald-300">
            {formatSalary(listing)}
          </span>
        )}
        <span className="ml-auto text-xs text-neutral-500">seen {timeAgo(listing.last_seen_at)}</span>
      </div>
      <a
        href={listing.url}
        target="_blank"
        rel="noreferrer"
        className="mt-1 block text-sm text-sky-300 hover:text-sky-200"
      >
        {listing.title}
      </a>
      <p className="text-xs text-neutral-400">
        {listing.location ?? 'Location not listed'}
        {listing.status !== 'new' ? ` — ${listing.status}` : ''}
      </p>

      {listing.description && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-neutral-500 hover:text-neutral-300">
            job description
          </summary>
          <p className="mt-2 max-h-64 overflow-y-auto whitespace-pre-wrap rounded-lg bg-neutral-950 p-3 text-xs leading-relaxed text-neutral-300">
            {listing.description}
          </p>
        </details>
      )}

      <div className="mt-3 flex items-center gap-2">
        <button
          onClick={onSave}
          disabled={pending || listing.status === 'saved'}
          className="rounded-lg bg-emerald-700 px-3 py-1 text-xs font-medium hover:bg-emerald-600 disabled:opacity-50"
        >
          {listing.status === 'saved' ? 'In pipeline ✓' : 'Save to pipeline'}
        </button>
        {listing.status === 'new' && (
          <button
            onClick={onDismiss}
            disabled={pending}
            className="rounded-lg px-3 py-1 text-xs text-neutral-400 hover:bg-neutral-800 hover:text-red-400 disabled:opacity-50"
          >
            Dismiss
          </button>
        )}
        {(listing.status === 'filtered' || listing.status === 'dismissed') && (
          <button
            onClick={onRestore}
            disabled={pending}
            className="rounded-lg px-3 py-1 text-xs text-neutral-400 hover:bg-neutral-800 hover:text-sky-300 disabled:opacity-50"
          >
            Restore
          </button>
        )}
      </div>
    </li>
  )
}
