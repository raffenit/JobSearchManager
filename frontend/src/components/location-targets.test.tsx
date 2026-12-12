import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { LocationTargets } from './location-targets'

describe('LocationTargets', () => {
  it('hydrates tiers and custom lines from serialized value', () => {
    render(
      <LocationTargets
        value={'Remote: US; TX\nHybrid: CO; Denver\nCustom note line'}
        onChange={() => {}}
      />,
    )

    const remoteGroup = screen.getByRole('group', { name: 'Remote' })
    expect(within(remoteGroup).getByLabelText('US — anywhere')).toBeChecked()
    expect(within(remoteGroup).getByLabelText('Texas')).toBeChecked()

    const hybridGroup = screen.getByRole('group', { name: 'Hybrid' })
    expect(within(hybridGroup).getByLabelText('Colorado')).toBeChecked()
    expect(within(hybridGroup).getByDisplayValue('Denver')).toBeInTheDocument()

    expect(screen.getByLabelText('Custom locations')).toHaveValue('Custom note line')
  })

  it('emits updated serialized targeting when toggling Remote US-anywhere', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<LocationTargets value="" onChange={onChange} />)

    const remoteGroup = screen.getByRole('group', { name: 'Remote' })
    await user.click(within(remoteGroup).getByLabelText('US — anywhere'))

    expect(onChange).toHaveBeenCalledWith('Remote: US')
  })

  it('filters state checkboxes by name or code', async () => {
    const user = userEvent.setup()
    render(<LocationTargets value="" onChange={() => {}} />)

    const remoteGroup = screen.getByRole('group', { name: 'Remote' })
    const filterInput = within(remoteGroup).getByPlaceholderText('Filter states…')
    await user.type(filterInput, 'TX')

    expect(within(remoteGroup).getByLabelText('Texas')).toBeInTheDocument()
    expect(within(remoteGroup).queryByLabelText('California')).not.toBeInTheDocument()
  })
})

describe('summarizeTargeting', () => {
  it('summarizes tiers, custom text, and counts selections', async () => {
    const { summarizeTargeting } = await import('./location-targets')
    const { summary, count } = summarizeTargeting(
      'Remote: US; TX\nHybrid: CO; Denver\nIn-Person: Austin\nOther note',
    )
    expect(summary).toContain('Remote: US, TX')
    expect(summary).toContain('Hybrid: CO, Denver')
    expect(summary).toContain('In-Person: Austin')
    expect(summary).toContain('Custom')
    expect(count).toBe(6)
  })

  it('returns empty summary for blank input', async () => {
    const { summarizeTargeting } = await import('./location-targets')
    expect(summarizeTargeting('')).toEqual({ summary: '', count: 0 })
  })
})
