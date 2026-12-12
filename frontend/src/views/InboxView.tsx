import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { Application, JunkReason, MailKind, Message, RiskFlag, Thread } from '../types'
import { SourceBadge } from '../components/badges'
import { GmailBar, type GmailStatus } from '../components/GmailBar'

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return 'just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function InboxView({ reviewSignal = 0 }: { reviewSignal?: number }) {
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
  const [activeKind, setActiveKind] = useState<MailKind>('update')

  // Header "Review (N)" button bumps reviewSignal — jump straight into
  // the pending-review queue.
  useEffect(() => {
    if (reviewSignal > 0) setReviewOnly(true)
  }, [reviewSignal])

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

  const reviewThread = async (
    threadId: number,
    verdict: 'relevant' | 'junk',
    reason?: JunkReason,
    blockDomain?: string | null,
  ) => {
    setError(null)
    try {
      await api.updateThread(threadId, {
        review_verdict: verdict,
        junk_reason: verdict === 'junk' ? reason ?? null : null,
      })
      if (blockDomain) await api.createBlockedSender(blockDomain)
      await loadThreads()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save review')
    }
  }

  return (
    <div className="flex flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Email</h2>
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

      {(() => {
        const kinds: { kind: MailKind; title: string; hint: string }[] = [
          { kind: 'outreach', title: 'Recruiter outreach', hint: 'people reaching out directly' },
          { kind: 'update', title: 'Job updates', hint: 'automated notifications' },
          { kind: 'research', title: 'Paid research', hint: 'user studies — not jobs' },
        ]
        const renderRows = (list: Thread[]) => (
          <ul className="flex flex-col gap-2">
            {list.map((thread) => (
              <ThreadRow
                key={thread.id}
                thread={thread}
                applications={applications}
                onLink={(appId) => void linkThread(thread.id, appId)}
                onReview={(verdict, reason, blockDomain) =>
                  reviewThread(thread.id, verdict, reason, blockDomain)
                }
              />
            ))}
          </ul>
        )
        // Review queue is a single flat list — the lane tabs would just
        // fragment an already-small set.
        if (reviewOnly) return threads.length > 0 ? renderRows(threads) : null
        const counts = new Map(
          kinds.map((k) => [k.kind, threads.filter((t) => t.mail_kind === k.kind).length])
        )
        const active =
          kinds.find((k) => k.kind === activeKind && (counts.get(k.kind) ?? 0) > 0) ??
          kinds.find((k) => (counts.get(k.kind) ?? 0) > 0)
        if (!active) return null
        return (
          <>
            <div className="flex gap-1 border-b border-neutral-800">
              {kinds.map((k) => {
                const n = counts.get(k.kind) ?? 0
                const isActive = active.kind === k.kind
                return (
                  <button
                    key={k.kind}
                    onClick={() => setActiveKind(k.kind)}
                    className={`flex items-center gap-1.5 rounded-t-lg px-3 py-1.5 text-sm transition-colors ${
                      isActive
                        ? 'bg-neutral-800/60 text-neutral-100'
                        : 'text-neutral-400 hover:bg-neutral-800/30 hover:text-neutral-200'
                    }`}
                  >
                    {k.title}
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-xs ${
                        isActive ? 'bg-sky-950 text-sky-300' : 'bg-neutral-800 text-neutral-500'
                      }`}
                    >
                      {n}
                    </span>
                  </button>
                )
              })}
            </div>
            <p className="text-xs text-neutral-500">{active.hint}</p>
            {renderRows(threads.filter((t) => t.mail_kind === active.kind))}
          </>
        )
      })()}
    </div>
  )
}

function IconButton({
  label,
  onClick,
  disabled,
  danger,
  children,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  danger?: boolean
  children: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      className={`rounded-md p-1 disabled:opacity-50 ${
        danger
          ? 'text-neutral-500 hover:bg-red-950 hover:text-red-300'
          : 'text-neutral-400 hover:bg-neutral-800 hover:text-neutral-200'
      }`}
    >
      {children}
    </button>
  )
}

const ChevronIcon = ({ open }: { open: boolean }) => (
  <svg
    viewBox="0 0 16 16"
    className={`h-3.5 w-3.5 transition-transform ${open ? 'rotate-180' : ''}`}
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M4 6l4 4 4-4" />
  </svg>
)

const TrashIcon = () => (
  <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d="M2.5 4h11M6.5 4V2.5h3V4M4 4l.7 9.5h6.6L12 4M6.5 6.5v5M9.5 6.5v5" />
  </svg>
)

const CheckIcon = () => (
  <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M3 8.5l3.5 3.5L13 4.5" />
  </svg>
)

const JUNK_REASONS: { value: JunkReason; label: string }[] = [
  { value: 'sender', label: 'Sender' },
  { value: 'topic', label: 'Topic' },
  { value: 'personal', label: 'Personal' },
  { value: 'other', label: 'Other' },
]

const RISK_FLAG_LABELS: Record<RiskFlag, string> = {
  payment_requested: 'asks for payment',
  sensitive_info_requested: 'asks for personal info',
  urgency_pressure: 'pressure tactics',
  free_email_sender: 'personal email sender',
}

const SEVERE_FLAGS: ReadonlySet<RiskFlag> = new Set([
  'payment_requested',
  'sensitive_info_requested',
])

function RiskChips({ flags }: { flags: RiskFlag[] }) {
  if (flags.length === 0) return null
  return (
    <span className="flex flex-wrap gap-1">
      {flags.map((flag) => (
        <span
          key={flag}
          title={flag}
          className={`rounded-full px-2 py-0.5 text-xs ${
            SEVERE_FLAGS.has(flag)
              ? 'bg-red-950 text-red-300'
              : 'bg-amber-950 text-amber-300'
          }`}
        >
          {RISK_FLAG_LABELS[flag] ?? flag}
        </span>
      ))}
    </span>
  )
}

function senderDomain(counterpart: string | null): string | null {
  const match = counterpart?.match(/@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/)
  return match ? match[1].toLowerCase().replace(/^www\./, '') : null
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
  onReview: (verdict: 'relevant' | 'junk', reason?: JunkReason, blockDomain?: string | null) => Promise<void>
}) {
  const [reviewing, setReviewing] = useState(false)
  const [junkMode, setJunkMode] = useState(false)
  const [blockSender, setBlockSender] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [messages, setMessages] = useState<Message[] | null>(null)
  const [msgsLoading, setMsgsLoading] = useState(false)
  const [msgsError, setMsgsError] = useState<string | null>(null)

  const submitReview = async (verdict: 'relevant' | 'junk', reason?: JunkReason) => {
    setReviewing(true)
    try {
      await onReview(
        verdict,
        reason,
        verdict === 'junk' && blockSender ? senderDomain(thread.counterpart) : null,
      )
      setJunkMode(false)
    } finally {
      setReviewing(false)
    }
  }

  const toggleExpand = async () => {
    if (expanded) {
      setExpanded(false)
      return
    }
    setExpanded(true)
    if (messages !== null) return
    setMsgsLoading(true)
    setMsgsError(null)
    try {
      setMessages(await api.listMessages(thread.id))
    } catch (err) {
      setMsgsError(err instanceof Error ? err.message : 'Failed to load messages')
    } finally {
      setMsgsLoading(false)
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
                {a.kind === 'staffing' ? ' · staffing' : ''}
              </option>
            ))}
          </select>
        ) : (
          <span className="rounded-full bg-emerald-950 px-2 py-0.5 text-xs text-emerald-300">
            {linkedApp ? `${linkedApp.company} — ${linkedApp.role}` : `app #${thread.application_id}`}
          </span>
        )}
        <span className="ml-auto flex items-center gap-1">
          {!thread.needs_review && (
            <IconButton
              label="Mark as junk"
              onClick={() => setJunkMode(true)}
              disabled={reviewing}
              danger
            >
              <TrashIcon />
            </IconButton>
          )}
          <IconButton
            label={expanded ? 'Collapse email' : 'Read full email'}
            onClick={() => void toggleExpand()}
          >
            <ChevronIcon open={expanded} />
          </IconButton>
          <span className="ml-1 text-xs text-neutral-500">{timeAgo(thread.last_message_at)}</span>
        </span>
      </div>
      {thread.needs_review && (
        <div className="mt-2 flex items-center gap-1.5">
          <span className="rounded-full bg-amber-950 px-2 py-0.5 text-xs text-amber-300">
            unsure — score {thread.match_score}
          </span>
          <IconButton
            label="Mark relevant"
            onClick={() => void submitReview('relevant')}
            disabled={reviewing}
          >
            <CheckIcon />
          </IconButton>
          <IconButton
            label="Mark junk"
            onClick={() => setJunkMode(true)}
            disabled={reviewing}
            danger
          >
            <TrashIcon />
          </IconButton>
        </div>
      )}
      {junkMode && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-neutral-500">why junk?</span>
          {JUNK_REASONS.map(({ value, label }) => (
            <button
              key={value}
              onClick={() => void submitReview('junk', value)}
              disabled={reviewing}
              className="rounded-md bg-neutral-800 px-2 py-0.5 text-xs text-neutral-300 hover:bg-neutral-700 disabled:opacity-50"
            >
              {label}
            </button>
          ))}
          {senderDomain(thread.counterpart) && (
            <label className="ml-1 flex items-center gap-1 text-xs text-neutral-400">
              <input
                type="checkbox"
                checked={blockSender}
                onChange={(e) => setBlockSender(e.target.checked)}
                className="accent-red-500"
              />
              block sender
            </label>
          )}
        </div>
      )}
      {thread.provider_thread_id ? (
        <a
          href={`https://mail.google.com/mail/u/0/#all/${thread.provider_thread_id}`}
          target="_blank"
          rel="noreferrer"
          className="mt-2 block text-sm font-medium text-sky-300 hover:text-sky-200"
        >
          {thread.subject} ↗
        </a>
      ) : (
        <p className="mt-2 text-sm font-medium">{thread.subject}</p>
      )}
      {thread.risk_flags && thread.risk_flags.length > 0 && (
        <div className="mt-1.5">
          <RiskChips flags={thread.risk_flags} />
        </div>
      )}
      <p className="text-xs text-neutral-400">
        {thread.counterpart ?? 'Unknown sender'}
        {thread.snippet ? ` — ${thread.snippet}` : ''}
      </p>
      {expanded && (
        <div className="mt-3 flex flex-col gap-3 border-t border-neutral-800 pt-3">
          {msgsLoading && <p className="text-xs text-neutral-500">Loading messages…</p>}
          {msgsError && <p className="text-xs text-red-400">{msgsError}</p>}
          {messages?.map((m) => (
            <div key={m.id}>
              <p className="text-xs text-neutral-500">
                {m.sender} · {timeAgo(m.sent_at)}
              </p>
              <pre className="mt-1 max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg bg-neutral-950 p-3 text-xs text-neutral-300">
                {m.body_text ?? '(no text body)'}
              </pre>
            </div>
          ))}
        </div>
      )}
    </li>
  )
}
