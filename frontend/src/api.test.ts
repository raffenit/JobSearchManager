import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('api', () => {
  it('builds query parameters for listApplications', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await api.listApplications('interview', 'acme')

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/applications?stage=interview&q=acme',
      expect.objectContaining({ headers: { 'Content-Type': 'application/json' } }),
    )
  })

  it('returns undefined on 204 No Content', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(null, { status: 204 })),
    )

    const result = await api.deleteApplication(42)
    expect(result).toBeUndefined()
  })

  it('throws a descriptive error on non-OK responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response('not found', { status: 404 })),
    )

    await expect(api.getApplication(999)).rejects.toThrow('Request failed (404): not found')
  })
})
