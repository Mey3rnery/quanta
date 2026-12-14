// The plan of one project: every change goes to the server, which answers with the whole plan already recalculated.
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useRef } from 'react'
import { api } from '../../api'
import type { Plan, Settings, Simulation } from './model'

export const fail = (e: unknown) => { notifications.show({ color: 'red', message: (e as Error).message }) }

/** Run something and show what went wrong; gives back undefined then. */
export async function attempt<T>(p: Promise<T>): Promise<T | undefined> {
  try { return await p } catch (e) { fail(e) }
}

type Opts = { method?: string; json?: unknown }
export interface PlanStore {
  plan: Plan
  id: number
  send: (path: string, opts: Opts) => Promise<Plan | undefined>
  patch: (task: number, change: Record<string, unknown>) => Promise<Plan | undefined>
  add: (task: Record<string, unknown>) => Promise<Plan | undefined>
  settings: (change: Partial<Settings>) => void
}

export const usePlanQuery = (id: number) => useQuery({ queryKey: ['plan', id], queryFn: () => api<Plan>(`/research/projects/${id}/plan`), refetchInterval: 60_000 })

/** Everything that shows tasks somewhere else has to look again. */
export function useStale() {
  const qc = useQueryClient()
  return useCallback(() => { for (const k of ['projects-list', 'project', 'tasks', 'home', 'agenda', 'page-tasks', 'mentorship', 'mentorships', 'simulation']) qc.invalidateQueries({ queryKey: [k] }) }, [qc])
}

export function usePlanStore(plan: Plan): PlanStore {
  const qc = useQueryClient(), stale = useStale(), id = plan.project.id
  const waiting = useRef<{ timer: number; settings: Settings } | null>(null)
  return useMemo(() => {
    const key = ['plan', id]
    const send = async (path: string, opts: Opts) => {
      await qc.cancelQueries({ queryKey: key })
      const out = await attempt(api<Plan>(path, opts))
      if (out) { qc.setQueryData(key, (old: Plan | undefined) => ({ ...out, settings: waiting.current && old ? old.settings : out.settings })); stale() } else qc.invalidateQueries({ queryKey: key })
      return out
    }
    return {
      plan, id, send,
      patch: (task, change) => send(`/research/tasks/${task}?plan=true`, { method: 'PATCH', json: change }),
      add: (task) => send('/research/tasks?plan=true', { json: { project_id: id, ...task } }),
      // what is chosen shows at once; it is kept half a second after the last change
      settings: (change) => {
        const now = qc.getQueryData<Plan>(key) ?? plan
        const settings = { ...now.settings, ...change }
        qc.setQueryData(key, { ...now, settings })
        if (waiting.current) clearTimeout(waiting.current.timer)
        waiting.current = { settings, timer: window.setTimeout(() => { waiting.current = null; send(`/research/projects/${id}/settings`, { method: 'PUT', json: settings }) }, 500) }
      },
    }
  }, [plan, id, qc, stale])
}

export const useSimulation = (id: number, on = true) => useQuery({ queryKey: ['simulation', id], queryFn: () => api<Simulation>(`/research/projects/${id}/simulate`), enabled: on })
