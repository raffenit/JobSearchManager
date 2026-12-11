import type { ApplicationStage, MailSource } from '../types'

const STAGE_LABELS: Record<ApplicationStage, string> = {
  saved: 'Saved',
  applied: 'Applied',
  active: 'Active',
  screen: 'Screen',
  interview: 'Interview',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
}

const STAGE_ORDER: ApplicationStage[] = [
  'saved',
  'applied',
  'screen',
  'interview',
  'offer',
  'rejected',
  'withdrawn',
]

// Staffing engagements don't "apply" — an engaged agency relationship is
// Active. Same board otherwise.
const STAFFING_STAGE_ORDER: ApplicationStage[] = [
  'saved',
  'active',
  'screen',
  'interview',
  'offer',
  'rejected',
  'withdrawn',
]

const SOURCE_LABELS: Record<string, string> = {
  indeed: 'Indeed',
  linkedin: 'LinkedIn',
  direct: 'Direct',
  other: 'Other',
  gmail: 'Gmail',
  'indeed-alert': 'Indeed alert',
  'linkedin-alert': 'LinkedIn alert',
  ats: 'ATS',
}

export function StageBadge({ stage }: { stage: ApplicationStage }) {
  return (
    <span className="rounded-full bg-neutral-800 px-2 py-0.5 text-xs font-medium text-neutral-300">
      {STAGE_LABELS[stage]}
    </span>
  )
}

export function SourceBadge({ source, subtle = false }: { source: string; subtle?: boolean }) {
  return (
    <span
      className={
        subtle
          ? 'rounded-full bg-neutral-800 px-2 py-0.5 text-xs text-neutral-500'
          : 'rounded-full bg-sky-950 px-2 py-0.5 text-xs font-medium text-sky-300'
      }
    >
      {SOURCE_LABELS[source] ?? source}
    </span>
  )
}

export { STAGE_LABELS, STAGE_ORDER, STAFFING_STAGE_ORDER }
export type { MailSource }
