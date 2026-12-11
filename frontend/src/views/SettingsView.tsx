import { useEffect, useState } from 'react'
import { api } from '../api'
import { BlockedSenders } from '../components/BlockedSenders'
import { LlmProviders } from '../components/LlmProviders'
import type { GmailStatus } from '../components/GmailBar'

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function SettingsView() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)

  useEffect(() => {
    api.gmailStatus().then(setGmail).catch(() => setGmail(null))
  }, [])

  return (
    <div className="flex flex-col gap-4 p-6">
      <h2 className="text-lg font-semibold">Settings</h2>

      <div className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
        <h3 className="text-sm font-semibold">Email account</h3>
        <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1 text-sm">
          <span className="text-neutral-300">{gmail?.email ?? 'Not connected'}</span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs ${
              gmail?.connected
                ? 'bg-emerald-950 text-emerald-300'
                : 'bg-neutral-800 text-neutral-400'
            }`}
          >
            {gmail?.connected ? 'connected' : 'not connected'}
          </span>
          {gmail?.last_sync_at && (
            <span className="text-xs text-neutral-500">
              last sync {timeAgo(gmail.last_sync_at)}
            </span>
          )}
        </div>
        <p className="mt-2 text-xs text-neutral-500">
          Sync runs automatically; use the Email tab to trigger a manual sync
          or reconnect Gmail.
        </p>
      </div>

      <LlmProviders />

      <BlockedSenders />
    </div>
  )
}
