import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Application, JobListing, Thread } from '../types'

interface DashboardViewProps {
  applications: Application[]
  threads: Thread[]
  loading: boolean
  error: string | null
}

const ACTIVE_STAGES = ['saved', 'applied', 'screen', 'interview', 'offer'] as const
const TERMINAL_STAGES = new Set(['rejected', 'withdrawn'])
const WEEK_MS = 7 * 24 * 3600 * 1000

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

function StatCard({
  href,
  value,
  label,
  highlight,
}: {
  href: string
  value: number | string
  label: string
  highlight?: boolean
}) {
  return (
    <a
      href={href}
      className={`rounded-xl border p-4 transition-colors hover:border-neutral-600 ${
        highlight
          ? 'border-amber-700 bg-amber-950/30'
          : 'border-neutral-800 bg-neutral-900/50'
      }`}
    >
      <p className={`text-2xl font-semibold ${highlight ? 'text-amber-300' : ''}`}>
        {value}
      </p>
      <p className="text-xs text-neutral-400">{label}</p>
    </a>
  )
}

export function DashboardView({ applications, threads, loading, error }: DashboardViewProps) {
  const [listings, setListings] = useState<JobListing[] | null>(null)

  useEffect(() => {
    api.listListings().then(setListings).catch(() => setListings([]))
  }, [])

  if (loading) return <p className="p-6 text-neutral-400">Loading…</p>
  if (error) return <p className="p-6 text-red-400">{error}</p>

  const needsReview = threads.filter((t) => t.needs_review).length
  const newListings = (listings ?? []).filter(
    (l) => Date.now() - new Date(l.first_seen_at).getTime() < WEEK_MS,
  ).length
  const inPlay = applications.filter(
    (a) => a.kind === 'job' && !TERMINAL_STAGES.has(a.stage),
  ).length
  const staffingActive = applications.filter(
    (a) => a.kind === 'staffing' && a.stage === 'active',
  ).length
  const recentThreads = [...threads]
    .sort((a, b) => b.last_message_at.localeCompare(a.last_message_at))
    .slice(0, 6)

  const stageCounts = ACTIVE_STAGES.map((stage) => ({
    stage,
    count: applications.filter((a) => a.stage === stage && a.kind === 'job').length,
  }))

  return (
    <div className="flex flex-col gap-6 p-6">
      <h2 className="text-lg font-semibold">Dashboard</h2>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard
          href="#inbox"
          value={needsReview}
          label="emails need review"
          highlight={needsReview > 0}
        />
        <StatCard href="#jobs" value={newListings} label="new listings this week" />
        <StatCard href="#pipeline" value={inPlay} label="applications in play" />
        <StatCard href="#staffing" value={staffingActive} label="staffing agencies active" />
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-neutral-300">Job pipeline</h3>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {stageCounts.map(({ stage, count }) => (
            <a
              key={stage}
              href="#pipeline"
              className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4 hover:border-neutral-600"
            >
              <p className="text-2xl font-semibold capitalize">{count}</p>
              <p className="text-xs capitalize text-neutral-400">{stage}</p>
            </a>
          ))}
        </div>
      </div>

      {recentThreads.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold text-neutral-300">Recent email</h3>
          <ul className="flex flex-col divide-y divide-neutral-800 rounded-xl border border-neutral-800 bg-neutral-900/50">
            {recentThreads.map((t) => (
              <li key={t.id}>
                <a
                  href="#inbox"
                  className="flex items-center gap-3 px-4 py-2.5 hover:bg-neutral-800/50"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm">{t.subject}</p>
                    <p className="truncate text-xs text-neutral-500">
                      {t.counterpart ?? 'unknown sender'}
                      {t.needs_review && (
                        <span className="ml-2 rounded-full bg-amber-950 px-1.5 py-0.5 text-amber-300">
                          review
                        </span>
                      )}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs text-neutral-500">
                    {timeAgo(t.last_message_at)}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
