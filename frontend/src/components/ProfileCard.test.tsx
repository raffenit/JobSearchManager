import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import { ProfileCard } from './ProfileCard'

vi.mock('../api', () => ({
  api: {
    getProfile: vi.fn(),
    saveProfile: vi.fn(),
  },
}))

const mockProfile = {
  id: 1,
  email: 'user@example.com',
  target_locations: null,
  role_domains: 'data science',
  excluded_keywords: 'intern, sales',
  company_size_pref: null,
  employment_types: null,
  notes: null,
  full_name: null,
  phone: null,
  linkedin_url: null,
  portfolio_url: null,
  salary_expectation: null,
  work_authorization: null,
  resume_filename: null,
  resume_uploaded_at: null,
  updated_at: '2026-12-12T00:00:00Z',
}

describe('ProfileCard keyword blacklist', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.getProfile).mockResolvedValue(mockProfile)
    vi.mocked(api.saveProfile).mockResolvedValue({
      ...mockProfile,
      excluded_keywords: 'intern, sales, nurse',
    })
  })

  it('loads and saves excluded_keywords', async () => {
    const user = userEvent.setup()
    render(<ProfileCard />)

    const input = await screen.findByLabelText(/keyword blacklist/i)
    expect(input).toHaveValue('intern, sales')

    await user.clear(input)
    await user.type(input, 'intern, sales, nurse')
    await user.click(screen.getByRole('button', { name: /save profile/i }))

    await waitFor(() => {
      expect(api.saveProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          excluded_keywords: 'intern, sales, nurse',
        }),
      )
    })
  })
})
