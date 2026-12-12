import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SourceBadge, StageBadge } from './badges'

describe('StageBadge', () => {
  it('renders the human-readable label for a stage', () => {
    render(<StageBadge stage="interview" />)
    expect(screen.getByText('Interview')).toBeInTheDocument()
  })

  it('renders the staffing active stage label', () => {
    render(<StageBadge stage="active" />)
    expect(screen.getByText('Active')).toBeInTheDocument()
  })
})

describe('SourceBadge', () => {
  it('maps known sources to display labels', () => {
    render(<SourceBadge source="linkedin-alert" />)
    expect(screen.getByText('LinkedIn alert')).toBeInTheDocument()
  })

  it('falls back to raw source string for unknown sources', () => {
    render(<SourceBadge source="referral" />)
    expect(screen.getByText('referral')).toBeInTheDocument()
  })

  it('applies subtle styling when requested', () => {
    render(<SourceBadge source="ats" subtle />)
    expect(screen.getByText('ATS').className).toContain('text-neutral-500')
  })
})
