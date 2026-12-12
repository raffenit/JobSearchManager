import type { ReactNode } from 'react'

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
