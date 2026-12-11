import { useEffect, useState } from 'react'
import { api } from '../api'

interface ProfileForm {
  target_locations: string
  role_domains: string
  company_size_pref: string
  employment_types: string
  notes: string
  full_name: string
  phone: string
  linkedin_url: string
  portfolio_url: string
  salary_expectation: string
  work_authorization: string
}

const EMPTY: ProfileForm = {
  target_locations: '',
  role_domains: '',
  company_size_pref: '',
  employment_types: '',
  notes: '',
  full_name: '',
  phone: '',
  linkedin_url: '',
  portfolio_url: '',
  salary_expectation: '',
  work_authorization: '',
}

export function ProfileCard() {
  const [form, setForm] = useState<ProfileForm>(EMPTY)
  const [email, setEmail] = useState<string | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .getProfile()
      .then((profile) => {
        if (profile) {
          setEmail(profile.email)
          setForm({
            target_locations: profile.target_locations ?? '',
            role_domains: profile.role_domains ?? '',
            company_size_pref: profile.company_size_pref ?? '',
            employment_types: profile.employment_types ?? '',
            notes: profile.notes ?? '',
            full_name: profile.full_name ?? '',
            phone: profile.phone ?? '',
            linkedin_url: profile.linkedin_url ?? '',
            portfolio_url: profile.portfolio_url ?? '',
            salary_expectation: profile.salary_expectation ?? '',
            work_authorization: profile.work_authorization ?? '',
          })
        }
      })
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : 'Failed to load profile'),
      )
      .finally(() => setLoaded(true))
  }, [])

  const save = async () => {
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const profile = await api.saveProfile({
        target_locations: form.target_locations || null,
        role_domains: form.role_domains || null,
        company_size_pref: form.company_size_pref || null,
        employment_types: form.employment_types || null,
        notes: form.notes || null,
        full_name: form.full_name || null,
        phone: form.phone || null,
        linkedin_url: form.linkedin_url || null,
        portfolio_url: form.portfolio_url || null,
        salary_expectation: form.salary_expectation || null,
        work_authorization: form.work_authorization || null,
      })
      setEmail(profile.email)
      setNotice('Profile saved')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save profile')
    } finally {
      setSaving(false)
    }
  }

  const field = (
    key: keyof ProfileForm,
    label: string,
    placeholder: string,
    multiline = false,
  ) => (
    <label className="flex flex-col gap-1 text-xs text-neutral-400">
      {label}
      {multiline ? (
        <textarea
          value={form[key]}
          onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
          placeholder={placeholder}
          rows={3}
          className="rounded-md bg-neutral-900 px-2 py-1 text-sm text-neutral-200 outline-none focus:ring-1 focus:ring-sky-500"
        />
      ) : (
        <input
          value={form[key]}
          onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
          placeholder={placeholder}
          className="rounded-md bg-neutral-900 px-2 py-1 text-sm text-neutral-200 outline-none focus:ring-1 focus:ring-sky-500"
        />
      )}
    </label>
  )

  return (
    <div className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Your profile</h3>
        {email && <span className="text-xs text-neutral-500">{email}</span>}
      </div>
      {!loaded ? (
        <p className="mt-3 text-xs text-neutral-500">Loading…</p>
      ) : (
        <div className="mt-4 flex flex-col gap-5">
          <section>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
              Contact
            </h4>
            <div className="mt-2 grid gap-3 md:grid-cols-3">
              {field('full_name', 'Full name', 'as it should appear on applications')}
              {field('phone', 'Phone', 'optional')}
              {field('salary_expectation', 'Salary expectation', 'e.g. $120k+, contract rate')}
            </div>
            <div className="mt-3 grid gap-3 md:grid-cols-3">
              {field('linkedin_url', 'LinkedIn URL', 'https://linkedin.com/in/…')}
              {field('portfolio_url', 'Portfolio / linktree', 'optional')}
              {field('work_authorization', 'Work authorization', 'e.g. US citizen, no sponsorship needed')}
            </div>
          </section>

          <section className="border-t border-neutral-800 pt-4">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
              Targeting
            </h4>
            <div className="mt-2 grid gap-3 md:grid-cols-2">
              {field('target_locations', 'Target locations', 'e.g. DFW / North Texas')}
              {field('role_domains', 'Role domains', 'e.g. medical device, med informatics, image analysis')}
            </div>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              {field('company_size_pref', 'Company size', 'e.g. small to medium')}
              {field('employment_types', 'Employment types', 'e.g. contract, contract-to-hire, part-time, full-time')}
            </div>
          </section>

          <section className="border-t border-neutral-800 pt-4">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
              Notes
            </h4>
            <div className="mt-2">
              {field('notes', '', 'anything else the matcher should know', true)}
            </div>
          </section>

          <div className="flex items-center gap-3 border-t border-neutral-800 pt-4">
            <button
              onClick={() => void save()}
              disabled={saving}
              className="rounded-lg bg-sky-600 px-3 py-1.5 text-sm font-medium hover:bg-sky-500 disabled:opacity-50"
            >
              {saving ? 'Saving…' : 'Save profile'}
            </button>
            {notice && <span className="text-xs text-emerald-400">{notice}</span>}
            {error && <span className="text-xs text-red-400">{error}</span>}
          </div>
        </div>
      )}
    </div>
  )
}
