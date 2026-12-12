import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { Application, MatchVerdict, ResumeItem } from '../types'

const POLL_MS = 5_000
const MAX_POLLS = 72 // ~6 min ceiling for slow local models

const VERDICT_STYLES: Record<MatchVerdict, string> = {
  matched: 'bg-emerald-950 text-emerald-300',
  partial: 'bg-amber-950 text-amber-300',
  missing: 'bg-red-950 text-red-300',
}

const ITEM_STYLES: Record<ResumeItem['verdict'], string> = {
  used: 'bg-sky-950 text-sky-300',
  partial: 'bg-neutral-800 text-neutral-300',
  unused: 'bg-neutral-900 text-neutral-500',
}

function Chip({ label, className }: { label: string; className: string }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${className}`}>
      {label}
    </span>
  )
}

interface MatchReportProps {
  app: Application
  onClose: () => void
  onChanged: () => void
}

export function MatchReport({ app: initial, onClose, onChanged }: MatchReportProps) {
  const [app, setApp] = useState(initial)
  const [polls, setPolls] = useState(0)
  const [actionError, setActionError] = useState<string | null>(null)
  const notified = useRef(false)

  const analysis = app.match_analysis

  // Poll while the backend analysis is running; notify parent once when
  // it settles so pipeline cards pick up the result.
  useEffect(() => {
    if (analysis?.status !== 'running' || polls >= MAX_POLLS) return
    const id = setInterval(() => {
      setPolls((n) => n + 1)
      api
        .getApplication(app.id)
        .then((fresh) => {
          setApp(fresh)
          const status = fresh.match_analysis?.status
          if (status && status !== 'running' && !notified.current) {
            notified.current = true
            onChanged()
          }
        })
        .catch(() => {})
    }, POLL_MS)
    return () => clearInterval(id)
  }, [analysis?.status, app.id, polls, onChanged])

  const rerun = useCallback(async () => {
    setPolls(0)
    notified.current = false
    setActionError(null)
    try {
      // force bypasses the backend's fresh-running guard — a stuck "running"
      // status (e.g. from a restart) must not block a manual retry.
      setApp(await api.analyzeApplication(app.id, true))
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to start analysis')
    }
  }, [app.id])

  const requirements = analysis?.requirements ?? []
  const resumeItems = analysis?.resume_items ?? []
  const counts = requirements.reduce<Record<string, number>>((acc, r) => {
    acc[r.verdict] = (acc[r.verdict] ?? 0) + 1
    return acc
  }, {})

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
    >
      <div
        className="flex max-h-[85dvh] w-full max-w-3xl flex-col rounded-xl border border-neutral-700 bg-neutral-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex items-start justify-between gap-3 border-b border-neutral-800 px-5 py-3">
          <div>
            <h3 className="font-semibold">
              {app.kind === 'staffing' ? app.company : `${app.role} · ${app.company}`}
            </h3>
            <p className="text-xs text-neutral-500">
              {analysis?.status === 'done' && analysis.analyzed_at
                ? `analyzed ${new Date(analysis.analyzed_at).toLocaleString()}`
                : 'resume match analysis'}
              {analysis?.description_source === 'fetch' && ' · description fetched live'}
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-md px-2 py-1 text-neutral-400 hover:bg-neutral-800 hover:text-neutral-100"
            aria-label="Close"
          >
            ✕
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {analysis?.status === 'running' && (
            <div className="flex flex-col items-center gap-2 py-10 text-center">
              <div className="h-6 w-6 animate-spin rounded-full border-2 border-sky-500 border-t-transparent" />
              <p className="text-sm text-neutral-300">Analyzing with LLM…</p>
              <p className="text-xs text-neutral-500">
                Local models can take a couple of minutes per pass.
              </p>
              {polls >= MAX_POLLS && (
                <p className="text-xs text-amber-400">
                  This is taking longer than expected — the analysis may have
                  been interrupted. You can re-run it below.
                </p>
              )}
            </div>
          )}

          {analysis?.status === 'error' && (
            <div className="rounded-lg border border-red-900 bg-red-950/40 p-4 text-sm text-red-300">
              {analysis.error}
            </div>
          )}

          {analysis?.status === 'done' && (
            <div className="flex flex-col gap-4">
              {analysis.summary && (
                <p className="rounded-lg bg-neutral-800/60 p-3 text-sm text-neutral-200">
                  {analysis.summary}
                </p>
              )}
              <div className="flex gap-3 text-xs">
                <Chip label={`${counts.matched ?? 0} matched`} className={VERDICT_STYLES.matched} />
                <Chip label={`${counts.partial ?? 0} partial`} className={VERDICT_STYLES.partial} />
                <Chip label={`${counts.missing ?? 0} missing`} className={VERDICT_STYLES.missing} />
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <section>
                  <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">
                    Job requirements
                  </h4>
                  <ul className="flex flex-col gap-2">
                    {requirements.map((req, i) => (
                      <li
                        key={i}
                        className="rounded-lg border border-neutral-800 bg-neutral-950 p-2.5"
                      >
                        <div className="flex items-start gap-2">
                          <Chip
                            label={req.verdict}
                            className={VERDICT_STYLES[req.verdict] ?? VERDICT_STYLES.missing}
                          />
                          <div className="min-w-0">
                            <p className="text-sm">{req.text}</p>
                            <p className="text-xs text-neutral-500">
                              {req.kind} · {req.category}
                            </p>
                            {req.evidence && (
                              <p className="mt-1 text-xs italic text-neutral-400">
                                “{req.evidence}”
                              </p>
                            )}
                          </div>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
                <section>
                  <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">
                    Resume items
                  </h4>
                  <ul className="flex flex-col gap-1.5">
                    {resumeItems.map((item, i) => (
                      <li
                        key={i}
                        className="flex items-center gap-2 rounded-lg border border-neutral-800 bg-neutral-950 px-2.5 py-1.5"
                      >
                        <Chip label={item.verdict} className={ITEM_STYLES[item.verdict]} />
                        <span className="text-sm text-neutral-300">{item.text}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            </div>
          )}

          {!analysis && (
            <p className="py-6 text-center text-sm text-neutral-400">
              No analysis yet.
            </p>
          )}
        </div>

        <footer className="flex items-center justify-between gap-3 border-t border-neutral-800 px-5 py-3">
          <div className="min-w-0">
            {actionError && <p className="text-xs text-red-400">{actionError}</p>}
            {!actionError && (
              <p className="text-xs text-neutral-500">
                {analysis?.status === 'done'
                  ? 'Verdicts are advisory — review before tailoring.'
                  : ''}
              </p>
            )}
          </div>
          <button
            onClick={() => void rerun()}
            disabled={analysis?.status === 'running' && polls < MAX_POLLS}
            className="rounded-lg bg-sky-600 px-3 py-1.5 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
          >
            {analysis?.status === 'done' ? 'Re-run analysis' : 'Run analysis'}
          </button>
        </footer>
      </div>
    </div>
  )
}
