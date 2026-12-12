import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { TrackedOrg } from '../types'

interface TrackedOrgsProps {
  onChanged: () => Promise<void>
}

function OrgRow({
  org,
  onRemove,
  onDiscover,
  discovering,
}: {
  org: TrackedOrg
  onRemove: () => void
  onDiscover: () => void
  discovering: boolean
}) {
  return (
    <li className="flex flex-wrap items-center gap-2 text-sm">
      <span className="font-medium">{org.name}</span>
      <span className="text-xs text-neutral-500">{org.domain}</span>
      {org.is_staffing && (
        <span className="rounded-full bg-violet-950 px-2 py-0.5 text-xs text-violet-300">
          staffing
        </span>
      )}
      {org.careers_url && (
        <a
          href={org.careers_url}
          target="_blank"
          rel="noreferrer"
          className="text-xs text-sky-400 hover:text-sky-300"
          title={org.careers_url}
        >
          careers ↗
        </a>
      )}
      {org.domain_aliases && (
        <span className="text-xs text-neutral-600" title={org.domain_aliases}>
          +{org.domain_aliases.split(',').filter(Boolean).length} alias
          {org.domain_aliases.split(',').filter(Boolean).length === 1 ? '' : 'es'}
        </span>
      )}
      {!org.careers_url && (
        <button
          onClick={onDiscover}
          disabled={discovering}
          className="rounded px-2 py-0.5 text-xs text-neutral-500 hover:bg-neutral-800 hover:text-sky-400 disabled:opacity-50"
          title="Scan the company website for a supported job board"
        >
          {discovering ? 'finding…' : 'find careers'}
        </button>
      )}
      <button
        onClick={onRemove}
        className="ml-auto rounded px-2 py-0.5 text-xs text-neutral-500 hover:bg-neutral-800 hover:text-red-400"
      >
        remove
      </button>
    </li>
  )
}

export function TrackedOrgs({ onChanged }: TrackedOrgsProps) {
  const [orgs, setOrgs] = useState<TrackedOrg[] | null>(null)
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [domain, setDomain] = useState('')
  const [careersUrl, setCareersUrl] = useState('')
  const [aliases, setAliases] = useState('')
  const [isStaffing, setIsStaffing] = useState(false)
  const [pending, setPending] = useState(false)
  const [discoveringId, setDiscoveringId] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setOrgs(await api.listTrackedOrgs())
  }, [])

  useEffect(() => {
    load().catch(() => setOrgs([]))
  }, [load])

  const add = async () => {
    if (!name.trim() || !domain.trim()) return
    setPending(true)
    setError(null)
    setNotice(null)
    try {
      const org = await api.createTrackedOrg({
        name: name.trim(),
        domain: domain.trim(),
        careers_url: careersUrl.trim() || null,
        domain_aliases: aliases.trim() || null,
        is_staffing: isStaffing,
      })
      if (isStaffing) {
        await api.createApplication({
          company: org.name,
          role: 'Staffing',
          source: 'direct',
          stage: 'saved',
          kind: 'staffing',
        })
      }
      setName('')
      setDomain('')
      setCareersUrl('')
      setAliases('')
      setNotice(`Tracking ${org.name} (${org.domain})`)
      await Promise.all([load(), onChanged()])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add org')
    } finally {
      setPending(false)
    }
  }

  const discover = async (org: TrackedOrg) => {
    setDiscoveringId(org.id)
    setError(null)
    setNotice(null)
    try {
      const result = await api.discoverOrgCareers(org.id)
      if (result.careers_url) {
        await api.updateTrackedOrg(org.id, { careers_url: result.careers_url })
        setNotice(`Found ${result.platform} board for ${org.name} — careers URL saved`)
        await load()
      } else if (result.platform) {
        setNotice(
          `${org.name} uses ${result.platform} — no adapter support yet`,
        )
      } else {
        setNotice(`No supported job board found for ${org.name}`)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Discovery failed')
    } finally {
      setDiscoveringId(null)
    }
  }

  const remove = async (org: TrackedOrg) => {
    setError(null)
    try {
      await api.deleteTrackedOrg(org.id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove org')
    }
  }

  return (
    <div className="rounded-xl border border-neutral-800 bg-neutral-900/50">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm text-neutral-300 hover:text-neutral-100"
      >
        <span>{open ? '▾' : '▸'}</span>
        Companies of interest
        {orgs && orgs.length > 0 && (
          <span className="rounded-full bg-neutral-800 px-2 py-0.5 text-xs text-neutral-400">
            {orgs.length}
          </span>
        )}
        <span className="ml-auto text-right text-xs text-neutral-500">
          mail always ingested · careers sites polled · staffing feeds Staffing tab
        </span>
      </button>

      {open && (
        <div className="flex flex-col gap-3 border-t border-neutral-800 p-4">
          {orgs && orgs.length > 0 && (
            <div className="flex flex-col gap-3">
              {([
                { label: 'Staffing agencies', items: orgs.filter((o) => o.is_staffing) },
                { label: 'Employers', items: orgs.filter((o) => !o.is_staffing) },
              ]).map(
                ({ label, items }) =>
                  items.length > 0 && (
                    <div key={label}>
                      <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-neutral-500">
                        {label}
                      </p>
                      <ul className="flex flex-col gap-1">
                        {items.map((org) => (
                          <OrgRow
                            key={org.id}
                            org={org}
                            discovering={discoveringId === org.id}
                            onDiscover={() => void discover(org)}
                            onRemove={() => void remove(org)}
                          />
                        ))}
                      </ul>
                    </div>
                  ),
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Org name (e.g. Actalent)"
              className="rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
            />
            <input
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              placeholder="domain (e.g. actalent.com)"
              className="rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
            />
            <input
              value={aliases}
              onChange={(e) => setAliases(e.target.value)}
              placeholder="alias domains, comma-sep (optional)"
              className="w-52 rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
            />
            <input
              value={careersUrl}
              onChange={(e) => setCareersUrl(e.target.value)}
              placeholder="careers URL (optional — or use “find careers”)"
              className="w-72 rounded-md bg-neutral-900 px-2 py-1 text-sm outline-none focus:ring-1 focus:ring-sky-500"
            />
            <label className="flex items-center gap-1.5 text-xs text-neutral-400">
              <input
                type="checkbox"
                checked={isStaffing}
                onChange={(e) => setIsStaffing(e.target.checked)}
                className="accent-violet-500"
              />
              staffing agency
            </label>
            <button
              onClick={() => void add()}
              disabled={pending || !name.trim() || !domain.trim()}
              className="rounded-lg bg-sky-600 px-3 py-1 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
            >
              {pending ? 'Adding…' : 'Track org'}
            </button>
          </div>

          {notice && <p className="text-xs text-emerald-400">{notice}</p>}
          {error && <p className="text-xs text-red-400">{error}</p>}
        </div>
      )}
    </div>
  )
}
