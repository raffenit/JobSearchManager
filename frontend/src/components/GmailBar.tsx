import { api } from '../api'

export interface GmailStatus {
  configured: boolean
  connected: boolean
  email: string | null
  last_sync_at: string | null
}

interface GmailBarProps {
  gmail: GmailStatus | null
  syncing: boolean
  connecting: boolean
  onSyncingChange: (v: boolean) => void
  onConnectingChange: (v: boolean) => void
  onSynced: () => Promise<void>
  onError: (message: string | null) => void
  onNotice: (message: string | null) => void
}

export function GmailBar({
  gmail,
  syncing,
  connecting,
  onSyncingChange,
  onConnectingChange,
  onSynced,
  onError,
  onNotice,
}: GmailBarProps) {
  const connect = async () => {
    onConnectingChange(true)
    onError(null)
    try {
      const { url } = await api.gmailAuthUrl()
      window.location.href = url
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to start Gmail auth')
      onConnectingChange(false)
    }
  }

  const syncNow = async () => {
    onSyncingChange(true)
    onError(null)
    onNotice(null)
    try {
      const stats = await api.gmailSyncNow()
      onNotice(
        `Synced: ${stats.threads_new} new, ${stats.threads_updated} updated, ` +
          `${stats.messages_new} messages, ${stats.linked} linked` +
          (stats.errors.length ? ` (${stats.errors.length} errors)` : ''),
      )
      await onSynced()
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Sync failed')
    } finally {
      onSyncingChange(false)
    }
  }

  if (!gmail) return null
  if (!gmail.connected) {
    if (!gmail.configured) {
      return <span className="text-xs text-neutral-500">Gmail not configured</span>
    }
    return (
      <button
        onClick={() => void connect()}
        disabled={connecting}
        className="rounded-lg bg-sky-600 px-3 py-1.5 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
      >
        {connecting ? 'Redirecting…' : 'Connect Gmail'}
      </button>
    )
  }
  return (
    <div className="flex items-center gap-2">
      <span className="rounded-full bg-emerald-950 px-2 py-0.5 text-xs text-emerald-300">
        {gmail.email ?? 'Gmail connected'}
      </span>
      <button
        onClick={() => void syncNow()}
        disabled={syncing}
        className="rounded-lg bg-neutral-800 px-3 py-1.5 text-sm font-medium hover:bg-neutral-700 disabled:opacity-50"
      >
        {syncing ? 'Syncing…' : 'Sync now'}
      </button>
    </div>
  )
}
