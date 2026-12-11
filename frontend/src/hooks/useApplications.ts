import { useCallback, useEffect, useState } from 'react'
import { api, type ApplicationInput } from '../api'
import type { Application, ApplicationStage } from '../types'

interface UseApplicationsResult {
  applications: Application[]
  loading: boolean
  error: string | null
  refresh: () => Promise<void>
  create: (input: ApplicationInput) => Promise<void>
  setStage: (id: number, stage: ApplicationStage) => Promise<void>
  remove: (id: number) => Promise<void>
}

export function useApplications(): UseApplicationsResult {
  const [applications, setApplications] = useState<Application[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setApplications(await api.listApplications())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load applications')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const create = useCallback(
    async (input: ApplicationInput) => {
      await api.createApplication(input)
      await refresh()
    },
    [refresh],
  )

  const setStage = useCallback(
    async (id: number, stage: ApplicationStage) => {
      await api.updateApplication(id, { stage })
      await refresh()
    },
    [refresh],
  )

  const remove = useCallback(
    async (id: number) => {
      await api.deleteApplication(id)
      await refresh()
    },
    [refresh],
  )

  return { applications, loading, error, refresh, create, setStage, remove }
}
