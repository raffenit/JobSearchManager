import { useMemo, useState } from 'react'

// ── US states ──────────────────────────────────────────────────────────────

const US_STATES: readonly { code: string; name: string }[] = [
  { code: 'AL', name: 'Alabama' }, { code: 'AK', name: 'Alaska' },
  { code: 'AZ', name: 'Arizona' }, { code: 'AR', name: 'Arkansas' },
  { code: 'CA', name: 'California' }, { code: 'CO', name: 'Colorado' },
  { code: 'CT', name: 'Connecticut' }, { code: 'DE', name: 'Delaware' },
  { code: 'DC', name: 'District of Columbia' }, { code: 'FL', name: 'Florida' },
  { code: 'GA', name: 'Georgia' }, { code: 'HI', name: 'Hawaii' },
  { code: 'ID', name: 'Idaho' }, { code: 'IL', name: 'Illinois' },
  { code: 'IN', name: 'Indiana' }, { code: 'IA', name: 'Iowa' },
  { code: 'KS', name: 'Kansas' }, { code: 'KY', name: 'Kentucky' },
  { code: 'LA', name: 'Louisiana' }, { code: 'ME', name: 'Maine' },
  { code: 'MD', name: 'Maryland' }, { code: 'MA', name: 'Massachusetts' },
  { code: 'MI', name: 'Michigan' }, { code: 'MN', name: 'Minnesota' },
  { code: 'MS', name: 'Mississippi' }, { code: 'MO', name: 'Missouri' },
  { code: 'MT', name: 'Montana' }, { code: 'NE', name: 'Nebraska' },
  { code: 'NV', name: 'Nevada' }, { code: 'NH', name: 'New Hampshire' },
  { code: 'NJ', name: 'New Jersey' }, { code: 'NM', name: 'New Mexico' },
  { code: 'NY', name: 'New York' }, { code: 'NC', name: 'North Carolina' },
  { code: 'ND', name: 'North Dakota' }, { code: 'OH', name: 'Ohio' },
  { code: 'OK', name: 'Oklahoma' }, { code: 'OR', name: 'Oregon' },
  { code: 'PA', name: 'Pennsylvania' }, { code: 'RI', name: 'Rhode Island' },
  { code: 'SC', name: 'South Carolina' }, { code: 'SD', name: 'South Dakota' },
  { code: 'TN', name: 'Tennessee' }, { code: 'TX', name: 'Texas' },
  { code: 'UT', name: 'Utah' }, { code: 'VT', name: 'Vermont' },
  { code: 'VA', name: 'Virginia' }, { code: 'WA', name: 'Washington' },
  { code: 'WV', name: 'West Virginia' }, { code: 'WI', name: 'Wisconsin' },
  { code: 'WY', name: 'Wyoming' },
]

const NAME_TO_CODE = new Map(US_STATES.map((s) => [s.name.toLowerCase(), s.code]))
const CODE_SET = new Set(US_STATES.map((s) => s.code))
// Codes that collide with English words only count when capitalized.
const AMBIGUOUS_CODES = new Set([
  'AL', 'DE', 'HI', 'ID', 'IL', 'IN', 'LA', 'MA', 'ME', 'MO', 'MS',
  'NE', 'OH', 'OK', 'OR', 'PA',
])

const SECTION_RE = /^\s*(remote|hybrid|in[-\s]?person|onsite|on[-\s]?site)\s*[:：]\s*(.*)$/i
const US_WIDE_RE = /^(?:us|usa|u\.s\.?a?\.?|united states|nationwide|us[-\s]?wide|anywhere(?:\s+in\s+(?:the\s+)?(?:us|usa|united states))?)$/i
const REGION_SEP_RE = /\s+[—–]\s+|\s+-\s+|\s*:\s*/

interface Tier {
  usWide: boolean
  states: Set<string>
  /** Raw place entries, "; "-separated ("Dallas, TX; Denver, CO"). */
  places: string
}

interface Targeting {
  remote: Tier
  hybrid: Tier
  onsite: Tier
  /** Lines that aren't structured sections — passed through verbatim. */
  custom: string
}

const emptyTier = (): Tier => ({ usWide: false, states: new Set(), places: '' })

function stateCode(token: string): string | null {
  const t = token.trim()
  const upper = t.toUpperCase()
  if (CODE_SET.has(upper)) {
    if (AMBIGUOUS_CODES.has(upper) && t !== upper) return null
    return upper
  }
  return NAME_TO_CODE.get(t.toLowerCase()) ?? null
}

/** Split one section item into (stateCode | null, placeRemainder | null). */
function parseItem(item: string): { code: string | null; place: string | null } {
  const s = item.trim()
  if (!s) return { code: null, place: null }
  const parts = s.split(REGION_SEP_RE)
  if (parts.length === 2) {
    const head = stateCode(parts[0])
    if (head) return { code: head, place: parts[1].trim() || null }
    const tail = stateCode(parts[1])
    if (tail) return { code: tail, place: parts[0].trim() || null }
    return { code: null, place: s }
  }
  const comps = s.split(',').map((c) => c.trim()).filter(Boolean)
  if (comps.length > 1) {
    const tail = stateCode(comps[comps.length - 1])
    const headsAreStates = comps.slice(0, -1).every((c) => stateCode(c) !== null)
    if (tail && !headsAreStates) {
      return { code: tail, place: comps.slice(0, -1).join(', ') }
    }
    const first = stateCode(comps[0])
    if (first) return { code: first, place: comps.slice(1).join(', ') || null }
    return { code: null, place: s }
  }
  const code = stateCode(s)
  return code ? { code, place: null } : { code: null, place: s }
}

function parseTargeting(value: string): Targeting {
  const model: Targeting = {
    remote: emptyTier(),
    hybrid: emptyTier(),
    onsite: emptyTier(),
    custom: '',
  }
  const customLines: string[] = []
  const placeLists: Record<'remote' | 'hybrid' | 'onsite', string[]> = {
    remote: [],
    hybrid: [],
    onsite: [],
  }
  for (const line of value.split('\n')) {
    const m = SECTION_RE.exec(line)
    if (!m) {
      if (line.trim()) customLines.push(line)
      continue
    }
    const kind = m[1].toLowerCase().replace(/[-\s]/g, '')
    const key = kind === 'remote' ? 'remote' : kind === 'hybrid' ? 'hybrid' : 'onsite'
    const tier = model[key]
    for (const raw of m[2].split(';')) {
      const item = raw.trim()
      if (!item) continue
      if (key === 'remote' && US_WIDE_RE.test(item)) {
        tier.usWide = true
        continue
      }
      const { code, place } = parseItem(item)
      if (code) tier.states.add(code)
      if (place) placeLists[key].push(place)
    }
  }
  for (const key of ['remote', 'hybrid', 'onsite'] as const) {
    model[key].places = placeLists[key].join('; ')
  }
  model.custom = customLines.join('\n')
  return model
}

function serializeTargeting(model: Targeting): string {
  const lines: string[] = []
  const emit = (header: string, tier: Tier) => {
    const items: string[] = []
    if (tier.usWide) items.push('US')
    items.push(...[...tier.states].sort())
    for (const p of tier.places.split(';')) {
      const place = p.trim()
      if (place) items.push(place)
    }
    if (items.length) lines.push(`${header}: ${items.join('; ')}`)
  }
  emit('Remote', model.remote)
  emit('Hybrid', model.hybrid)
  emit('In-Person', model.onsite)
  if (model.custom.trim()) lines.push(model.custom.trim())
  return lines.join('\n')
}

/** One-line summary of a targeting string for collapsed UI. */
export function summarizeTargeting(value: string): { summary: string; count: number } {
  const model = parseTargeting(value)
  const parts: string[] = []
  let count = 0
  const emit = (label: string, tier: Tier) => {
    const items = [
      ...(tier.usWide ? ['US'] : []),
      ...[...tier.states].sort(),
      ...tier.places.split(';').map((p) => p.trim()).filter(Boolean),
    ]
    if (items.length) {
      parts.push(`${label}: ${items.join(', ')}`)
      count += items.length
    }
  }
  emit('Remote', model.remote)
  emit('Hybrid', model.hybrid)
  emit('In-Person', model.onsite)
  if (model.custom.trim()) {
    parts.push('Custom')
    count += 1
  }
  return { summary: parts.join(' · '), count }
}

// ── UI ─────────────────────────────────────────────────────────────────────

const INPUT_CLASS =
  'w-full rounded-md bg-neutral-900 px-2 py-1 text-sm text-neutral-200 outline-none focus:ring-1 focus:ring-sky-500'

function StateGrid({
  selected,
  onToggle,
}: {
  selected: ReadonlySet<string>
  onToggle: (code: string) => void
}) {
  const [filter, setFilter] = useState('')
  const needle = filter.trim().toLowerCase()
  const shown = needle
    ? US_STATES.filter(
        (s) =>
          s.name.toLowerCase().includes(needle) ||
          s.code.toLowerCase() === needle,
      )
    : US_STATES
  return (
    <div>
      <input
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        placeholder="Filter states…"
        className={`${INPUT_CLASS} mb-1`}
      />
      <div className="grid max-h-36 grid-cols-2 gap-0.5 overflow-y-auto rounded-md border border-neutral-800 p-1 sm:grid-cols-3">
        {shown.map((s) => (
          <label
            key={s.code}
            className="flex cursor-pointer items-center gap-1.5 rounded px-1.5 py-0.5 text-xs text-neutral-300 hover:bg-neutral-800/50"
          >
            <input
              type="checkbox"
              checked={selected.has(s.code)}
              onChange={() => onToggle(s.code)}
              className="accent-sky-500"
            />
            {s.name}
          </label>
        ))}
        {shown.length === 0 && (
          <span className="px-1.5 py-0.5 text-xs text-neutral-500">No matches</span>
        )}
      </div>
    </div>
  )
}

function TierEditor({
  legend,
  tier,
  showUsWide,
  showPlaces,
  onChange,
}: {
  legend: string
  tier: Tier
  showUsWide: boolean
  showPlaces: boolean
  onChange: (next: Tier) => void
}) {
  const patch = (p: Partial<Tier>) => onChange({ ...tier, ...p })
  const toggleState = (code: string) => {
    const next = new Set(tier.states)
    if (next.has(code)) next.delete(code)
    else next.add(code)
    patch({ states: next })
  }
  return (
    <fieldset className="rounded-lg border border-neutral-800 p-3">
      <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-neutral-500">
        {legend}
      </legend>
      <div className="flex flex-col gap-2">
        {showUsWide && (
          <label className="flex cursor-pointer items-center gap-2 text-sm text-neutral-300">
            <input
              type="checkbox"
              checked={tier.usWide}
              onChange={(e) => patch({ usWide: e.target.checked })}
              className="accent-sky-500"
            />
            US — anywhere
          </label>
        )}
        <StateGrid selected={tier.states} onToggle={toggleState} />
        {showPlaces && (
          <input
            value={tier.places}
            onChange={(e) => patch({ places: e.target.value })}
            placeholder="Cities / metro areas — e.g. Dallas, TX; Denver, CO"
            className={INPUT_CLASS}
          />
        )}
      </div>
    </fieldset>
  )
}

export function LocationTargets({
  value,
  onChange,
}: {
  value: string
  onChange: (v: string) => void
}) {
  const model = useMemo(() => parseTargeting(value), [value])
  const update = (patch: Partial<Targeting>) =>
    onChange(serializeTargeting({ ...model, ...patch }))

  return (
    <div className="flex flex-col gap-3">
      <TierEditor
        legend="Remote"
        tier={model.remote}
        showUsWide
        showPlaces={false}
        onChange={(t) => update({ remote: t })}
      />
      <TierEditor
        legend="Hybrid"
        tier={model.hybrid}
        showUsWide={false}
        showPlaces
        onChange={(t) => update({ hybrid: t })}
      />
      <TierEditor
        legend="In-Person"
        tier={model.onsite}
        showUsWide={false}
        showPlaces
        onChange={(t) => update({ onsite: t })}
      />
      <div>
        <label className="flex flex-col gap-1 text-xs text-neutral-400">
          Custom locations
          <textarea
            value={model.custom}
            onChange={(e) => update({ custom: e.target.value })}
            placeholder={
              'Anything else — e.g. "Remote - US; Flower Mound TX + ~45 min drive radius"\n(one section per line)'
            }
            rows={2}
            className={INPUT_CLASS}
          />
        </label>
        <p className="mt-1 text-xs text-neutral-600">
          Custom text uses the same parsing rules as before — use it for
          anything the tiers don't cover.
        </p>
      </div>
    </div>
  )
}
