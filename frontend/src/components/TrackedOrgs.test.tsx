import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import { TrackedOrgs } from './TrackedOrgs'

vi.mock('../api', () => ({
  api: {
    listTrackedOrgs: vi.fn(),
    createTrackedOrg: vi.fn(),
    updateTrackedOrg: vi.fn(),
    deleteTrackedOrg: vi.fn(),
    createApplication: vi.fn(),
  },
}))

const initialOrg = {
  id: 7,
  name: 'ECS',
  domain: 'ecstech.com',
  domain_aliases: null,
  careers_url: null,
  is_staffing: false,
  created_at: '2026-12-12T00:00:00Z',
}

describe('TrackedOrgs inline editing', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.listTrackedOrgs).mockResolvedValue([initialOrg])
    vi.mocked(api.updateTrackedOrg).mockResolvedValue({
      ...initialOrg,
      name: 'Everforth (ECS)',
      domain: 'everforth.com',
      domain_aliases: 'ecstech.com',
    })
  })

  it('edits an existing company of interest and saves changes', async () => {
    const user = userEvent.setup()
    const onChanged = vi.fn().mockResolvedValue(undefined)
    render(<TrackedOrgs onChanged={onChanged} />)

    await user.click(screen.getByRole('button', { name: /companies of interest/i }))
    await user.click(await screen.findByRole('button', { name: /^edit$/i }))

    const nameInput = screen.getByLabelText(/edit org name/i)
    const domainInput = screen.getByLabelText(/edit domain/i)
    const aliasInput = screen.getByLabelText(/edit alias domains/i)

    await user.clear(nameInput)
    await user.type(nameInput, 'Everforth (ECS)')
    await user.clear(domainInput)
    await user.type(domainInput, 'everforth.com')
    await user.type(aliasInput, 'ecstech.com')
    await user.click(screen.getByRole('button', { name: /^save$/i }))

    await waitFor(() => {
      expect(api.updateTrackedOrg).toHaveBeenCalledWith(7, {
        name: 'Everforth (ECS)',
        domain: 'everforth.com',
        domain_aliases: 'ecstech.com',
        careers_url: null,
        is_staffing: false,
      })
    })
    expect(onChanged).toHaveBeenCalled()
  })

  it('creates a staffing entry when toggling an employer to staffing agency', async () => {
    const user = userEvent.setup()
    vi.mocked(api.updateTrackedOrg).mockResolvedValue({
      ...initialOrg,
      is_staffing: true,
    })
    render(<TrackedOrgs onChanged={vi.fn().mockResolvedValue(undefined)} />)

    await user.click(screen.getByRole('button', { name: /companies of interest/i }))
    await user.click(await screen.findByRole('button', { name: /^edit$/i }))
    await user.click(screen.getAllByRole('checkbox', { name: /staffing agency/i })[0])
    await user.click(screen.getByRole('button', { name: /^save$/i }))

    await waitFor(() => {
      expect(api.createApplication).toHaveBeenCalledWith({
        company: 'ECS',
        role: 'Staffing',
        source: 'direct',
        stage: 'saved',
        kind: 'staffing',
      })
    })
  })

  it('cancels editing without saving', async () => {
    const user = userEvent.setup()
    render(<TrackedOrgs onChanged={vi.fn().mockResolvedValue(undefined)} />)

    await user.click(screen.getByRole('button', { name: /companies of interest/i }))
    await user.click(await screen.findByRole('button', { name: /^edit$/i }))
    await user.click(screen.getByRole('button', { name: /^cancel$/i }))

    expect(api.updateTrackedOrg).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: /^edit$/i })).toBeInTheDocument()
  })
})
