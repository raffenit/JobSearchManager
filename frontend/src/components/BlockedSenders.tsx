import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { BlockedSender } from '../types'

export function BlockedSenders() {
  const [senders, setSenders] = useState<BlockedSender[] | null>(null)
  const [pattern, setPattern] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setSenders(await api.listBlockedSenders())
  }, [])

  useEffect(() => {
    load().catch(() => setSenders([]))
  }, [load])

  const add = async () => {
    if (!pattern.trim()) return
    setPending(true)
    setError(null)
    try {
      await api.createBlockedSender(pattern.trim())
      setPattern('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to block sender')
    } finally {
      setPending(false)
    }
  }

  const remove = async (id: number) => {
    setError(null)
    try {
      await api.deleteBlockedSender(id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to unblock')
    }
  }

  return (
    <div className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
      <h3 className="text-sm font-semibold">Blocked senders</h3>
      <p className="mt-1 text-xs text-neutral-500">
        Mail from these domains or addresses is always filtered out.
      </p>
      <div className="mt-3 flex items-center gap-2">
        <input
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && void add()}
          placeholder="domain.com or person@domain.com"
          className="flex-1 rounded-lg bg-neutral-900 px-3 py-1.5 text-sm outline-none focus:ring-1 focus:ring-sky-500"
        />
        <button
          onClick={() => void add()}
          disabled={pending || !pattern.trim()}
          className="rounded-lg bg-red-800 px-3 py-1.5 text-sm font-medium hover:bg-red-700 disabled:opacity-50"
        >
          {pending ? 'Adding…' : 'Block'}
        </button>
      </div>
      {error && <p className="mt-2 text-xs text-red-400">{error}</p>}
      {senders && senders.length > 0 && (
        <ul className="mt-3 flex flex-col gap-1.5">
          {senders.map((s) => (
            <li
              key={s.id}
              className="flex items-center justify-between rounded-lg border border-neutral-800 bg-neutral-950 px-3 py-1.5"
            >
              <span className="font-mono text-xs text-neutral-300">{s.pattern}</span>
              <button
                onClick={() => void remove(s.id)}
                className="text-xs text-neutral-500 hover:text-red-400"
              >
                unblock
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
