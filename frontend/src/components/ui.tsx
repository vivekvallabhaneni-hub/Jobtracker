import type { ReactNode } from 'react'
import { STATUS, tileColors } from '../lib/format'
import type { Status } from '../lib/types'

export function StatusPill({ status }: { status: Status }) {
  const s = STATUS[status]
  return (
    <span className="pill" style={{ background: s.bg, color: s.fg }}>
      <span className="pill-dot" aria-hidden="true" style={{ background: s.dot }} />
      {s.label}
    </span>
  )
}

export function CompanyTile({ name, size = 36 }: { name: string; size?: number }) {
  return (
    <span className="logo-tile" aria-hidden="true"
      style={{ ...tileColors(name), width: size, height: size, fontSize: size > 40 ? 24 : 15, borderRadius: size > 40 ? 12 : 8 }}>
      {name.trim().charAt(0).toUpperCase() || '?'}
    </span>
  )
}

export function Alert({ kind, children }: { kind: 'error' | 'ok' | 'warn'; children: ReactNode }) {
  return <div className={`alert alert-${kind}`} role={kind === 'error' ? 'alert' : 'status'}>{children}</div>
}

export function BrandMark() {
  return (
    <span className="brand-mark">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="7" width="18" height="13" rx="2" />
        <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
      </svg>
    </span>
  )
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return <div className="empty" role="status">{label}</div>
}
