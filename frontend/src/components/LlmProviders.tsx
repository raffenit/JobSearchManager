import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { LLMProviderSetting, LLMSettings } from '../types'

interface DraftProvider {
  name: string
  base_url: string
  model: string
  api_key: string
}

function toDraft(p: LLMProviderSetting): DraftProvider {
  return { name: p.name, base_url: p.base_url, model: p.model, api_key: '' }
}

export function LlmProviders() {
  const [settings, setSettings] = useState<LLMSettings | null>(null)
  const [draft, setDraft] = useState<DraftProvider[] | null>(null)
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    const s = await api.getLlmSettings()
    setSettings(s)
    setDraft(s.providers.map(toDraft))
  }, [])

  useEffect(() => {
    load().catch(() => setSettings({ source: 'env', providers: [] }))
  }, [load])

  const dirty =
    draft !== null &&
    settings !== null &&
    JSON.stringify(draft.map((d) => ({ ...d, api_key: '' }))) !==
      JSON.stringify(settings.providers.map(toDraft))

  const update = (i: number, patch: Partial<DraftProvider>) =>
    setDraft((rows) => rows!.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  const save = async () => {
    if (!draft) return
    setPending(true)
    setError(null)
    setNotice(null)
    try {
      const result = await api.saveLlmSettings(draft)
      setSettings(result)
      setDraft(result.providers.map(toDraft))
      setNotice('LLM providers saved')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save')
    } finally {
      setPending(false)
    }
  }

  const resetToEnv = async () => {
    setPending(true)
    setError(null)
    setNotice(null)
    try {
      const result = await api.saveLlmSettings([])
      setSettings(result)
      setDraft(result.providers.map(toDraft))
      setNotice('Reverted to environment configuration')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset')
    } finally {
      setPending(false)
    }
  }

  if (!settings || !draft) {
    return <p className="text-sm text-neutral-500">Loading LLM settings…</p>
  }

  return (
    <div className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
      <div className="flex items-center gap-2">
        <h3 className="text-sm font-semibold">LLM providers</h3>
        <span
          className={`rounded-full px-2 py-0.5 text-xs ${
            settings.source === 'custom'
              ? 'bg-sky-950 text-sky-300'
              : 'bg-neutral-800 text-neutral-400'
          }`}
        >
          {settings.source === 'custom' ? 'custom' : 'from .env'}
        </span>
      </div>
      <p className="mt-1 text-xs text-neutral-500">
        Ordered failover chain for match analysis — first healthy provider
        wins. Works with any OpenAI-compatible endpoint (Gemini, local
        llama.cpp/LM Studio, OpenRouter…). API keys are stored write-only;
        leave the key field empty to keep the saved one.
      </p>

      <div className="mt-3 flex flex-col gap-2">
        {draft.map((p, i) => {
          const saved = settings.providers[i]
          return (
            <div
              key={i}
              className="grid grid-cols-[auto_1fr] items-center gap-2 rounded-lg border border-neutral-800 bg-neutral-950 p-2 md:grid-cols-[2rem_8rem_1fr_1fr_10rem_auto]"
            >
              <span className="text-xs text-neutral-500">{i + 1}.</span>
              <input
                value={p.name}
                onChange={(e) => update(i, { name: e.target.value })}
                placeholder="name"
                className="rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
              />
              <input
                value={p.base_url}
                onChange={(e) => update(i, { base_url: e.target.value })}
                placeholder="base URL (…/v1)"
                className="rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
              />
              <input
                value={p.model}
                onChange={(e) => update(i, { model: e.target.value })}
                placeholder="model"
                className="rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
              />
              <input
                type="password"
                value={p.api_key}
                onChange={(e) => update(i, { api_key: e.target.value })}
                placeholder={saved?.key_set ? 'key saved — enter to replace' : 'api key (optional)'}
                autoComplete="off"
                className="rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
              />
              <button
                onClick={() => setDraft((rows) => rows!.filter((_, j) => j !== i))}
                className="rounded-md px-2 py-1 text-xs text-neutral-500 hover:bg-neutral-800 hover:text-red-400"
              >
                remove
              </button>
            </div>
          )
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          onClick={() =>
            setDraft((rows) => [
              ...(rows ?? []),
              { name: '', base_url: '', model: '', api_key: '' },
            ])
          }
          className="rounded-lg border border-neutral-700 px-3 py-1.5 text-sm text-neutral-300 hover:bg-neutral-800"
        >
          + Add provider
        </button>
        <button
          onClick={() => void save()}
          disabled={pending || !dirty}
          className="rounded-lg bg-sky-600 px-3 py-1.5 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
        >
          {pending ? 'Saving…' : 'Save providers'}
        </button>
        {settings.source === 'custom' && (
          <button
            onClick={() => void resetToEnv()}
            disabled={pending}
            className="rounded-lg px-3 py-1.5 text-sm text-neutral-400 hover:bg-neutral-800 hover:text-neutral-200 disabled:opacity-50"
          >
            Use .env config
          </button>
        )}
      </div>

      {notice && <p className="mt-2 text-xs text-emerald-400">{notice}</p>}
      {error && <p className="mt-2 text-xs text-red-400">{error}</p>}
    </div>
  )
}
