import type { JobListing } from '../types'

/** Shared card chrome + metric displays so Discover, Tracked, and Staffing
 * cards read as one design system. */

export function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export const CARD_CLASS =
  'rounded-xl border border-neutral-800 bg-neutral-900/50 p-4'

export const LEVEL_LABELS: Record<string, string> = {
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

export function formatSalary(listing: JobListing): string | null {
  if (listing.salary_min == null || listing.salary_max == null) return null
  const fmt = (n: number) =>
    n >= 10000 ? `$${Math.round(n / 1000)}k` : `$${n.toLocaleString()}`
  return `${fmt(listing.salary_min)}–${fmt(listing.salary_max)}`
}

export function scoreStyle(score: number): string {
  if (score >= 60) return 'text-emerald-300'
  if (score >= 55) return 'text-amber-300'
  return 'text-neutral-400'
}

export type LocationType = 'remote' | 'hybrid' | 'onsite'

export function locationType(location: string | null | undefined): LocationType | null {
  if (!location) return null
  const loc = location.toLowerCase()
  if (/\bremote\b/.test(loc)) return 'remote'
  if (/\bhybrid\b/.test(loc)) return 'hybrid'
  return 'onsite'
}

const TYPE_BADGE: Record<LocationType, string> = {
  remote: 'bg-sky-950 text-sky-300',
  hybrid: 'bg-amber-950 text-amber-300',
  onsite: 'bg-neutral-800 text-neutral-400',
}

const TYPE_LABEL: Record<LocationType, string> = {
  remote: 'Remote',
  hybrid: 'Hybrid',
  onsite: 'On-site',
}

/** Location text + work-mode badge, e.g. "Irving, TX" [On-site]. */
export function LocationMeta({ location }: { location: string | null | undefined }) {
  const type = locationType(location)
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-neutral-300">
      <span>{location ?? 'Location not listed'}</span>
      {type && (
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${TYPE_BADGE[type]}`}>
          {TYPE_LABEL[type]}
        </span>
      )}
    </span>
  )
}

/** Large resume-match readout — the headline metric on Discover cards. */
export function ScoreStat({ score }: { score: number }) {
  return (
    <span
      className={`text-lg font-bold leading-none ${scoreStyle(score)}`}
      title="Semantic similarity of this posting's job content to your resume"
    >
      {score}%
      <span className="ml-1 text-xs font-normal text-neutral-500">match</span>
    </span>
  )
}

/** Salary readout — shown only when a range was parsed. */
export function SalaryStat({ listing }: { listing: JobListing }) {
  const salary = formatSalary(listing)
  if (!salary) return null
  return (
    <span className="text-base font-semibold text-emerald-300">{salary}</span>
  )
}
