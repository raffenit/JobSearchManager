import type { Application } from '../types'
import type { Thread } from '../types'
import { ProfileCard } from '../components/ProfileCard'

interface DashboardViewProps {
  applications: Application[]
  threads: Thread[]
  loading: boolean
  error: string | null
}

const ACTIVE_STAGES = ['saved', 'applied', 'screen', 'interview', 'offer'] as const

export function DashboardView({ applications, threads, loading, error }: DashboardViewProps) {
  if (loading) return <p className="p-6 text-neutral-400">Loading…</p>
  if (error) return <p className="p-6 text-red-400">{error}</p>

  const active = ACTIVE_STAGES.reduce(
    (counts, stage) => ({ ...counts, [stage]: applications.filter((a) => a.stage === stage).length }),
    {} as Record<string, number>,
  )
  const unlinkedThreads = threads.filter((t) => t.application_id == null).length

  return (
    <div className="flex flex-col gap-6 p-6">
      <h2 className="text-lg font-semibold">Dashboard</h2>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {ACTIVE_STAGES.map((stage) => (
          <div key={stage} className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
            <p className="text-2xl font-semibold capitalize">{active[stage]}</p>
            <p className="text-xs capitalize text-neutral-400">{stage}</p>
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
        <p className="text-2xl font-semibold">{unlinkedThreads}</p>
        <p className="text-xs text-neutral-400">unlinked inbox threads</p>
      </div>
      <ProfileCard />
    </div>
  )
}
