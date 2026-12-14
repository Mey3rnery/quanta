import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, type ReactNode } from 'react'
import { api, ApiError, type Role, type User } from './api'
import { setLocale } from './i18n'

interface AuthState {
  user: User
  can: (role: Role) => boolean
  refresh: () => Promise<void>
  logout: () => Promise<void>
}

const ROLES: Role[] = ['admin', 'manager', 'member', 'guest']
const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}

/** Fetches the current user; `null` when not logged in. */
export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await api<User>('/auth/me')
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: Infinity,
  })
}

export function AuthProvider({ user, children }: { user: User; children: ReactNode }) {
  const qc = useQueryClient()

  useEffect(() => {
    setLocale(user.locale)
  }, [user.locale])

  const value: AuthState = {
    user,
    can: (role) => ROLES.indexOf(user.role) <= ROLES.indexOf(role),
    refresh: () => qc.invalidateQueries({ queryKey: ['me'] }),
    logout: async () => {
      await api('/auth/logout', { method: 'POST' })
      qc.clear()
      qc.setQueryData(['me'], null)
    },
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
