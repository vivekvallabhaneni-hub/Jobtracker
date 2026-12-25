import axios, { AxiosError } from 'axios'
import type {
  ApiProblem, ApplicationDetail, EnrichResponse, SecurityEvent, ApplicationInput, ApplicationSummary, AuthResponse, EmailItem, GmailStatus, GmailSyncSummary, Page, Platform, Status, Summary, User, View,
} from './types'

export const TOKEN_KEY = 'jt.token'

export const tokenStore = {
  get: () => {
    try { return localStorage.getItem(TOKEN_KEY) } catch { return null }
  },
  set: (t: string) => {
    try { localStorage.setItem(TOKEN_KEY, t) } catch { /* storage blocked: session-only login */ }
  },
  clear: () => {
    try { localStorage.removeItem(TOKEN_KEY) } catch { /* ignore */ }
  },
}

/**
 * Shared API client. In dev, Vite proxies /api to the Python backend (see vite.config.ts).
 * Set VITE_API_BASE_URL for other environments.
 */
export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '/api/v1',
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.request.use((config) => {
  const t = tokenStore.get()
  if (t) config.headers.Authorization = `Bearer ${t}`
  return config
})

let onUnauthorized: (() => void) | null = null
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn }

api.interceptors.response.use(
  (r) => r,
  (err: AxiosError) => {
    const isAuthCall = err.config?.url?.startsWith('/auth/')
    if (err.response?.status === 401 && !isAuthCall) onUnauthorized?.()
    return Promise.reject(err)
  },
)

/** Normalizes any error into the API's problem shape so screens can show `detail` and switch on `code`. */
export function problem(err: unknown): ApiProblem {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as Partial<ApiProblem> | undefined
    if (!err.response) return { status: 0, code: 'NETWORK', detail: "Can't reach the server. Check your connection." }
    return { status: err.response.status, ...data, detail: data?.detail ?? 'Something went wrong. Please try again.' }
  }
  return { status: 0, detail: 'Something went wrong. Please try again.' }
}

// ---- auth & profile
export const authApi = {
  /** Always answers "verification sent"; the account only works after the emailed link is opened. */
  signup: (b: { name: string; email: string; password: string }) => api.post<{ status: string }>('/auth/signup', b).then((r) => r.data),
  verifyEmail: (token: string) => api.post('/auth/verify-email', { token }),
  resendVerification: (email: string) => api.post('/auth/resend-verification', { email }),
  login: (b: { email: string; password: string }) => api.post<AuthResponse>('/auth/login', b).then((r) => r.data),
  google: (idToken: string) => api.post<AuthResponse>('/auth/google', { idToken }).then((r) => r.data),
  forgot: (email: string) => api.post('/auth/forgot-password', { email }),
  reset: (token: string, password: string) => api.post('/auth/reset-password', { token, password }),
  me: () => api.get<User>('/me').then((r) => r.data),
  updateMe: (b: { name?: string }) => api.patch<User>('/me', b).then((r) => r.data),
  /** Cancels every other session and returns a fresh token for this one. */
  changePassword: (b: { currentPassword?: string; newPassword: string }) => api.post<AuthResponse>('/me/password', b).then((r) => r.data),
  revokeSessions: () => api.post('/me/sessions/revoke'),
  securityEvents: () => api.get<SecurityEvent[]>('/me/security-events').then((r) => r.data),
  exportData: () => api.get('/me/export', { responseType: 'blob' }).then((r) => r.data as Blob),
  deleteAccount: () => api.delete('/me'),
}

// ---- applications
export interface ListParams {
  view: View
  q?: string
  platform?: Platform | ''
  from?: string
  sort?: 'latest' | 'updated' | 'company'
  page?: number
  size?: number
}

export const appsApi = {
  list: (p: ListParams) =>
    api.get<Page<ApplicationSummary>>('/applications', {
      params: { ...p, platform: p.platform || undefined, q: p.q?.trim() || undefined, from: p.from || undefined },
    }).then((r) => r.data),
  summary: () => api.get<Summary>('/applications/summary').then((r) => r.data),
  get: (id: string) => api.get<ApplicationDetail>(`/applications/${id}`).then((r) => r.data),
  create: (b: ApplicationInput, allowDuplicate = false) =>
    api.post<ApplicationDetail>('/applications', b, { params: allowDuplicate ? { allowDuplicate: true } : undefined }).then((r) => r.data),
  update: (id: string, b: Partial<ApplicationInput>) => api.patch<ApplicationDetail>(`/applications/${id}`, b).then((r) => r.data),
  setStatus: (id: string, status: Status, note?: string) =>
    api.patch<ApplicationDetail>(`/applications/${id}/status`, { status, note }).then((r) => r.data),
  addEvent: (id: string, description: string) =>
    api.post<ApplicationDetail>(`/applications/${id}/events`, { description }).then((r) => r.data),
  archive: (id: string, archived: boolean) =>
    api.post<ApplicationDetail>(`/applications/${id}/${archived ? 'archive' : 'unarchive'}`).then((r) => r.data),
  remove: (id: string) => api.delete(`/applications/${id}`),
  /** Ask the server to read the company / role from the job link. */
  enrich: (id: string) => api.post<EnrichResponse>(`/applications/${id}/enrich`).then((r) => r.data),
}

// ---- Gmail (read-only inbox reading)
export const gmailApi = {
  status: () => api.get<GmailStatus>('/gmail/status').then((r) => r.data),
  /** Address of Google's consent screen; the caller sends the browser there. */
  connect: () => api.post<{ url: string }>('/gmail/connect').then((r) => r.data.url),
  sync: () => api.post<GmailSyncSummary>('/gmail/sync').then((r) => r.data),
  disconnect: () => api.delete('/gmail'),
  emails: (state: 'review' | 'all') => api.get<EmailItem[]>('/gmail/emails', { params: { state } }).then((r) => r.data),
  confirm: (id: string, applicationId: string, status?: Status) => api.post(`/gmail/emails/${id}/confirm`, { applicationId, status }),
  dismiss: (id: string) => api.post(`/gmail/emails/${id}/dismiss`),
  createFrom: (id: string, body: { companyName: string; jobTitle?: string; platform: Platform }) =>
    api.post<{ applicationId: string }>(`/gmail/emails/${id}/create`, body).then((r) => r.data),
}

export const ping = () => api.get<{ status: string; time: string }>('/ping').then((r) => r.data)
