import { useState, type ReactNode } from 'react'

const INPUT_CLASS =
  'rounded-md bg-neutral-900 px-2 py-1 text-sm text-neutral-200 outline-none focus:ring-1 focus:ring-sky-500'

export function TextField({
  label,
  value,
  onChange,
  placeholder,
  multiline = false,
  rows = 3,
}: {
  label?: string
  value: string
  onChange: (v: string) => void
  placeholder?: string
  multiline?: boolean
  rows?: number
}) {
  const control = multiline ? (
    <textarea
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      rows={rows}
      className={INPUT_CLASS}
    />
  ) : (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      className={INPUT_CLASS}
    />
  )
  if (!label) return control
  return (
    <label className="flex flex-col gap-1 text-xs text-neutral-400">
      {label}
      {control}
    </label>
  )
}

export function SelectInput({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  options: readonly string[]
}) {
  return (
    <label className="flex flex-col gap-1 text-xs text-neutral-400">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={INPUT_CLASS}
      >
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  )
}

export function CheckGroup({
  legend,
  options,
  selected,
  onToggle,
  columns = 2,
}: {
  legend?: string
  options: readonly string[]
  selected: ReadonlySet<string>
  onToggle: (option: string) => void
  columns?: number
}) {
  const grid =
    columns === 2 ? 'grid-cols-1 sm:grid-cols-2' : 'grid-cols-1 sm:grid-cols-3'
  return (
    <fieldset>
      {legend && (
        <legend className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
          {legend}
        </legend>
      )}
      <div className={`mt-1 grid gap-1 ${grid}`}>
        {options.map((opt) => (
          <label
            key={opt}
            className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm text-neutral-300 hover:bg-neutral-800/50"
          >
            <input
              type="checkbox"
              checked={selected.has(opt)}
              onChange={() => onToggle(opt)}
              className="accent-sky-500"
            />
            {opt}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** Collapsible drawer for dense checkbox groups; shows selected summary when closed. */
export function CollapsibleDrawer({
  title,
  summary,
  count,
  children,
}: {
  title: string
  summary: string
  count?: number
  children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  return (
    <div className="rounded-lg border border-neutral-800 bg-neutral-950/40">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-neutral-800/40"
      >
        <span className="text-neutral-400">{open ? '▾' : '▸'}</span>
        <span className="font-semibold uppercase tracking-wide text-neutral-400">
          {title}
        </span>
        {typeof count === 'number' && count > 0 && (
          <span className="rounded-full bg-neutral-800 px-2 py-0.5 text-neutral-300">
            {count}
          </span>
        )}
        {!open && (
          <span className="ml-auto truncate text-right text-neutral-400">
            {summary || 'None selected'}
          </span>
        )}
      </button>
      {open && (
        <div className="flex flex-col gap-2 border-t border-neutral-800 p-3">
          {children}
        </div>
      )}
    </div>
  )
}

/** Section wrapper matching the profile card's visual rhythm. */
export function Section({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <section className="border-t border-neutral-800 pt-4">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
        {title}
      </h4>
      <div className="mt-2 flex flex-col gap-3">{children}</div>
    </section>
  )
}
