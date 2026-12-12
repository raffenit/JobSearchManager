import { useEffect, useState } from 'react'
import { api } from '../api'
import {
  CheckGroup,
  CollapsibleDrawer,
  Section,
  SelectInput,
  TextField,
} from './profile-fields'
import { LocationTargets, summarizeTargeting } from './location-targets'

interface ProfileForm {
  target_locations: string
  role_domains: string
  excluded_keywords: string
  notes: string
  full_name: string
  phone: string
  linkedin_url: string
  portfolio_url: string
}

const EMPTY: ProfileForm = {
  target_locations: '',
  role_domains: '',
  excluded_keywords: '',
  notes: '',
  full_name: '',
  phone: '',
  linkedin_url: '',
  portfolio_url: '',
}

// ── Structured targeting options ──────────────────────────────────────────
// Role domains: preset checkboxes for common domains plus a free-text field
// for anything else — the backend takes comma-separated phrases.

interface Preset {
  key: string
  label: string
  /** Text appended to the stored profile value when checked. */
  text: string
  /** True when the custom text already covers this preset (dedupe on save). */
  match: RegExp
}

const ROLE_PRESETS: Preset[] = [
  { key: 'data-science', label: 'Data science / scientist', text: 'data science, data scientist', match: /data scien/i },
  { key: 'data-eng', label: 'Data engineer', text: 'data engineer', match: /data engineer/i },
  { key: 'ml-eng', label: 'ML / AI engineer', text: 'machine learning, ml engineer, ai engineer', match: /machine learning|\bml\b|\bai\b/i },
  { key: 'bioinf', label: 'Bioinformatics / comp bio', text: 'bioinformatics, computational biology', match: /bioinformatic|computational biolog/i },
  { key: 'genomics', label: 'Genomics', text: 'genomics', match: /genom/i },
  { key: 'med-device', label: 'Medical device', text: 'medical device', match: /medical device/i },
  { key: 'med-imaging', label: 'Medical imaging', text: 'medical imaging, image analysis', match: /medical imaging|image analysis/i },
  { key: 'med-informatics', label: 'Medical informatics', text: 'medical informatics', match: /medical informatic/i },
  { key: 'health-data', label: 'Healthcare data', text: 'healthcare data, health data', match: /health ?care data|health data/i },
  { key: 'clin-research', label: 'Clinical research', text: 'clinical research, clinical trial, cra', match: /clinical research|clinical trial|\bcra\b/i },
  { key: 'clin-data', label: 'Clinical data', text: 'clinical data', match: /clinical data/i },
  { key: 'lab-director', label: 'Lab director', text: 'lab director, laboratory director', match: /lab(?:oratory)? director/i },
  { key: 'lab-systems', label: 'Lab systems', text: 'lab systems, laboratory systems', match: /lab(?:oratory)? systems/i },
  { key: 'diag-products', label: 'Diagnostic products', text: 'diagnostic products', match: /diagnostic products/i },
  { key: 'pm', label: 'Project / program manager', text: 'project manager, program manager', match: /project manager|program manager/i },
  { key: 'prod-mgr', label: 'Product manager', text: 'product manager', match: /product manager/i },
  { key: 'swe', label: 'Software engineer', text: 'software engineer', match: /software engineer/i },
  { key: 'scientist', label: 'Scientist (general)', text: 'scientist', match: /scientist/i },
  { key: 'research-sci', label: 'Research scientist', text: 'research scientist', match: /research scientist/i },
  { key: 'biotech', label: 'Biotech / biopharma', text: 'biotech, biopharmaceutical, biopharma', match: /biotech|biopharma/i },
  { key: 'pharma', label: 'Pharma / drug development', text: 'pharma, pharmaceutical, drug development', match: /pharma|drug development/i },
  { key: 'clin-ops', label: 'Clinical operations', text: 'clinical operations, clinical ops', match: /clinical (?:operations|ops)/i },
  { key: 'reg-affairs', label: 'Regulatory affairs', text: 'regulatory affairs, regulatory compliance', match: /regulatory/i },
  { key: 'quality', label: 'Quality assurance', text: 'quality assurance, quality engineer', match: /quality (?:assurance|engineer)/i },
  { key: 'lab-ops', label: 'Lab operations', text: 'lab operations, laboratory operations', match: /lab(?:oratory)? operations/i },
  { key: 'biostat', label: 'Biostatistics', text: 'biostatistics, biostatistician', match: /biostat/i },
  { key: 'real-world', label: 'Real-world data', text: 'real-world data, real world data, rwd', match: /real[- ]world|\brwd\b/i },
  { key: 'digital-health', label: 'Digital health', text: 'digital health', match: /digital health/i },
  { key: 'medtech', label: 'Medtech / device R&D', text: 'medtech, medical device r&d, device development', match: /medtech|device (?:r&d|development)/i },
  { key: 'bioinf-pipe', label: 'Bioinformatics pipelines', text: 'bioinformatics pipeline, ngs, sequencing analysis', match: /bioinformatic|\bngs\b|sequencing/i },
]

const EMPLOYMENT_TYPES = [
  'Full-time',
  'Part-time',
  'Contract',
  'Contract-to-hire',
  'Internship',
  'Temporary',
] as const

const COMPANY_SIZES = [
  'Startup (<50)',
  'Small (50–200)',
  'Medium (200–1,000)',
  'Large (1,000–10,000)',
  'Enterprise (10,000+)',
] as const

const WORK_AUTH = [
  'No preference',
  'US citizen',
  'Permanent resident',
  'Requires visa sponsorship',
  'Other',
] as const

const SALARY_PRESETS = [
  'No preference',
  '$80k+',
  '$100k+',
  '$120k+',
  '$150k+',
  '$200k+',
  'Custom…',
] as const

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

function presetKeys(presets: Preset[], stored: string | null | undefined): Set<string> {
  const text = stored ?? ''
  return new Set(presets.filter((p) => p.match.test(text)).map((p) => p.key))
}

/** Selected presets not already covered by the custom text, as fragments. */
function presetAdditions(presets: Preset[], selected: Set<string>, custom: string): string[] {
  return presets
    .filter((p) => selected.has(p.key) && !p.match.test(custom))
    .map((p) => p.text)
}

export function ProfileCard() {
  const [form, setForm] = useState<ProfileForm>(EMPTY)
  const [employmentTypes, setEmploymentTypes] = useState<Set<string>>(new Set())
  const [employmentExtra, setEmploymentExtra] = useState('')
  const [companySizes, setCompanySizes] = useState<Set<string>>(new Set())
  const [companyExtra, setCompanyExtra] = useState('')
  const [workAuth, setWorkAuth] = useState<string>('No preference')
  const [salaryPreset, setSalaryPreset] = useState<string>('No preference')
  const [salaryCustom, setSalaryCustom] = useState('')
  const [rolePresets, setRolePresets] = useState<Set<string>>(new Set())
  const [email, setEmail] = useState<string | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const set = (key: keyof ProfileForm) => (v: string) =>
    setForm((f) => ({ ...f, [key]: v }))

  useEffect(() => {
    api
      .getProfile()
      .then((profile) => {
        if (!profile) return
        setEmail(profile.email)
        setForm({
          target_locations: profile.target_locations ?? '',
          role_domains: profile.role_domains ?? '',
          excluded_keywords: profile.excluded_keywords ?? '',
          notes: profile.notes ?? '',
          full_name: profile.full_name ?? '',
          phone: profile.phone ?? '',
          linkedin_url: profile.linkedin_url ?? '',
          portfolio_url: profile.portfolio_url ?? '',
        })
        // Employment types: canonical options → checkboxes; anything else
        // is preserved in the "other" text field.
        const storedTypes = (profile.employment_types ?? '')
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean)
        const matched = new Set(
          EMPLOYMENT_TYPES.filter((o) =>
            storedTypes.some((t) => norm(t).includes(norm(o)) || norm(o).includes(norm(t))),
          ),
        )
        setEmploymentTypes(new Set(matched))
        setEmploymentExtra(
          storedTypes.filter((t) => !EMPLOYMENT_TYPES.some((o) => norm(t).includes(norm(o)) || norm(o).includes(norm(t)))).join(', '),
        )
        // Company sizes: canonical options → checkboxes; anything else
        // (e.g. legacy "small to medium") is preserved as custom text.
        const storedSizes = (profile.company_size_pref ?? '')
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean)
        const sizeMatched = new Set(
          COMPANY_SIZES.filter((o) =>
            storedSizes.some((t) => norm(t) === norm(o) || norm(o).includes(norm(t))),
          ),
        )
        setCompanySizes(new Set(sizeMatched))
        setCompanyExtra(
          storedSizes
            .filter((t) => !COMPANY_SIZES.some((o) => norm(t) === norm(o) || norm(o).includes(norm(t))))
            .join(', '),
        )
        setWorkAuth(profile.work_authorization || 'No preference')
        const sal = profile.salary_expectation ?? ''
        if ((SALARY_PRESETS as readonly string[]).includes(sal)) {
          setSalaryPreset(sal)
        } else if (sal) {
          setSalaryPreset('Custom…')
          setSalaryCustom(sal)
        }
        setRolePresets(presetKeys(ROLE_PRESETS, profile.role_domains))
      })
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : 'Failed to load profile'),
      )
      .finally(() => setLoaded(true))
  }, [])

  const toggle = (set: Set<string>, setter: (s: Set<string>) => void) => (opt: string) => {
    const next = new Set(set)
    if (next.has(opt)) next.delete(opt)
    else next.add(opt)
    setter(next)
  }

  const save = async () => {
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const employment = [
        ...EMPLOYMENT_TYPES.filter((o) => employmentTypes.has(o)),
        ...employmentExtra.split(',').map((t) => t.trim()).filter(Boolean),
      ]
      const companySizesAll = [
        ...COMPANY_SIZES.filter((o) => companySizes.has(o)),
        ...companyExtra.split(',').map((t) => t.trim()).filter(Boolean),
      ]
      const roles = [
        ...presetAdditions(ROLE_PRESETS, rolePresets, form.role_domains),
        form.role_domains,
      ]
        .filter(Boolean)
        .join(', ')
      const profile = await api.saveProfile({
        target_locations: form.target_locations || null,
        role_domains: roles || null,
        excluded_keywords: form.excluded_keywords || null,
        company_size_pref: companySizesAll.length ? companySizesAll.join(', ') : null,
        employment_types: employment.length ? employment.join(', ') : null,
        notes: form.notes || null,
        full_name: form.full_name || null,
        phone: form.phone || null,
        linkedin_url: form.linkedin_url || null,
        portfolio_url: form.portfolio_url || null,
        salary_expectation:
          salaryPreset === 'Custom…' ? salaryCustom || null : salaryPreset === 'No preference' ? null : salaryPreset,
        work_authorization: workAuth === 'No preference' ? null : workAuth,
      })
      setEmail(profile.email)
      setNotice('Profile saved')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save profile')
    } finally {
      setSaving(false)
    }
  }

  const selectedEmployment = [
    ...EMPLOYMENT_TYPES.filter((o) => employmentTypes.has(o)),
    ...employmentExtra.split(',').map((t) => t.trim()).filter(Boolean),
  ]
  const selectedCompanySizes = [
    ...COMPANY_SIZES.filter((o) => companySizes.has(o)),
    ...companyExtra.split(',').map((t) => t.trim()).filter(Boolean),
  ]
  const selectedRoleLabels = [
    ...ROLE_PRESETS.filter((p) => rolePresets.has(p.key)).map((p) => p.label),
    ...form.role_domains
      .split(',')
      .map((t) => t.trim())
      .filter((t) => t && !ROLE_PRESETS.some((p) => rolePresets.has(p.key) && p.match.test(t))),
  ]
  const locationSummary = summarizeTargeting(form.target_locations)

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
          <Section title="Contact">
            <div className="grid gap-3 md:grid-cols-3">
              <TextField label="Full name" value={form.full_name} onChange={set('full_name')} placeholder="as it should appear on applications" />
              <TextField label="Phone" value={form.phone} onChange={set('phone')} placeholder="optional" />
              <SelectInput label="Work authorization" value={workAuth} onChange={setWorkAuth} options={workAuthOptions(workAuth)} />
            </div>
            <div className="grid gap-3 md:grid-cols-3">
              <TextField label="LinkedIn URL" value={form.linkedin_url} onChange={set('linkedin_url')} placeholder="https://linkedin.com/in/…" />
              <TextField label="Portfolio / linktree" value={form.portfolio_url} onChange={set('portfolio_url')} placeholder="optional" />
            </div>
          </Section>

          <Section title="Targeting">
            <div className="grid gap-3 md:grid-cols-3">
              <SelectInput
                label="Salary floor"
                value={salaryPreset}
                onChange={(v) => {
                  setSalaryPreset(v)
                  if (v !== 'Custom…') setSalaryCustom('')
                }}
                options={[...SALARY_PRESETS]}
              />
              {salaryPreset === 'Custom…' && (
                <TextField
                  label="Custom salary"
                  value={salaryCustom}
                  onChange={setSalaryCustom}
                  placeholder="e.g. $140k+, $85/hr contract"
                />
              )}
            </div>
            <CollapsibleDrawer
              title="Employment types"
              count={selectedEmployment.length}
              summary={selectedEmployment.join(', ')}
            >
              <CheckGroup
                options={EMPLOYMENT_TYPES}
                selected={employmentTypes}
                onToggle={toggle(employmentTypes, setEmploymentTypes)}
              />
              <TextField
                label="Other employment types"
                value={employmentExtra}
                onChange={setEmploymentExtra}
                placeholder="comma-separated, e.g. seasonal"
              />
            </CollapsibleDrawer>
            <CollapsibleDrawer
              title="Company size"
              count={selectedCompanySizes.length}
              summary={selectedCompanySizes.join(', ')}
            >
              <CheckGroup
                options={COMPANY_SIZES}
                selected={companySizes}
                onToggle={toggle(companySizes, setCompanySizes)}
                columns={3}
              />
              <TextField
                label="Other company sizes"
                value={companyExtra}
                onChange={setCompanyExtra}
                placeholder="comma-separated, e.g. boutique consulting"
              />
            </CollapsibleDrawer>
            <CollapsibleDrawer
              title="Locations"
              count={locationSummary.count}
              summary={locationSummary.summary}
            >
              <p className="text-xs text-neutral-500">
                Pick a work modality, then the states (and cities for
                hybrid/in-person) you want. Custom text covers anything else.
              </p>
              <LocationTargets
                value={form.target_locations}
                onChange={set('target_locations')}
              />
            </CollapsibleDrawer>
            <CollapsibleDrawer
              title="Role domains"
              count={selectedRoleLabels.length}
              summary={selectedRoleLabels.join(', ')}
            >
              <CheckGroup
                options={ROLE_PRESETS.map((p) => p.label)}
                selected={new Set(
                  ROLE_PRESETS.filter((p) => rolePresets.has(p.key)).map((p) => p.label),
                )}
                onToggle={(label) => {
                  const p = ROLE_PRESETS.find((x) => x.label === label)
                  if (p) toggle(rolePresets, setRolePresets)(p.key)
                }}
                columns={3}
              />
              <TextField
                label="Custom keywords"
                value={form.role_domains}
                onChange={set('role_domains')}
                placeholder="comma-separated phrases the matcher should know"
              />
            </CollapsibleDrawer>
            <TextField
              label="Keyword blacklist (exclude from discovery)"
              value={form.excluded_keywords}
              onChange={set('excluded_keywords')}
              placeholder="comma-separated title keywords to skip, e.g. intern, sales, nurse, clearance"
            />
          </Section>

          <Section title="Notes">
            <TextField
              label=""
              value={form.notes}
              onChange={set('notes')}
              placeholder="anything else the matcher should know"
              multiline
            />
          </Section>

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

function workAuthOptions(current: string): string[] {
  return current && !(WORK_AUTH as readonly string[]).includes(current)
    ? [...WORK_AUTH, current]
    : [...WORK_AUTH]
}
