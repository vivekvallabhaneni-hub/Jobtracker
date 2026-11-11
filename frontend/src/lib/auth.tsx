import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { authApi, setUnauthorizedHandler, tokenStore, TOKEN_KEY } from './api'
import { shareSessionWithExtension, signOutExtension } from './extensionBridge'
import type { AuthResponse, User } from './types'

interface AuthState {
  user: User | null
  /** true until the stored token has been checked against /me */
  loading: boolean
  signIn: (res: AuthResponse) => void
  signOut: () => void
  setUser: (u: User) => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(() => !!tokenStore.get())

  const signOut = useCallback(() => {
    tokenStore.clear()
    signOutExtension()
    setUser(null)
    qc.clear()
  }, [qc])

  const signIn = useCallback((res: AuthResponse) => {
    tokenStore.set(res.token)
    setUser(res.user)
    shareSessionWithExtension(res.token, res.user)
  }, [])

  useEffect(() => setUnauthorizedHandler(signOut), [signOut])

  // The token lives in localStorage, which all dashboard tabs share. If another tab signs in as a different
  // account (or signs out), follow it, so this tab never shows one account's name over another account's data.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key !== TOKEN_KEY) return
      qc.clear()
      if (!e.newValue) { setUser(null); return }
      authApi.me().then(setUser).catch(() => setUser(null))
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [qc])

  // Restore the session on load, and re-share it with the extension (it may have been installed since).
  useEffect(() => {
    const token = tokenStore.get()
    if (!token) return
    authApi.me()
      .then((u) => { setUser(u); shareSessionWithExtension(token, u) })
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false))
  }, [])

  const value = useMemo(() => ({ user, loading, signIn, signOut, setUser }), [user, loading, signIn, signOut])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
