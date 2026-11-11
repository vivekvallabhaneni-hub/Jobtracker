import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../lib/auth'
import { gmailApi, tokenStore } from '../lib/api'
import { MIN_EXTENSION_VERSION, isOutdated, onExtensionPresence, shareSessionWithExtension, type ExtensionInfo } from '../lib/extensionBridge'
import { BrandMark } from './ui'

export default function AppLayout() {
  const { user, signOut } = useAuth()
  const gmail = useQuery({ queryKey: ['gmail', 'status'], queryFn: gmailApi.status, refetchInterval: 60_000 })
  const [extension, setExtension] = useState<ExtensionInfo>({ present: false, account: null, version: null })
  useEffect(() => onExtensionPresence(setExtension), [])

  // 'ok' = the extension saves to this same account; 'other' = it is signed in as someone else; 'out' = signed out
  const sameAccount = !!extension.account && !!user && extension.account.toLowerCase() === user.email.toLowerCase()
  const outdated = isOutdated(extension)
  const state = !extension.present ? 'missing' : outdated ? 'outdated' : sameAccount ? 'ok' : extension.account ? 'other' : 'out'
  const resync = () => {
    const token = tokenStore.get()
    if (token && user) shareSessionWithExtension(token, user)
  }

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <div className="brand"><BrandMark />Job Tracker</div>
        <div className="nav">
          <NavLink to="/" end>Applications</NavLink>
          <NavLink to="/emails">Emails{gmail.data?.needsReview ? <span className="pill" style={{ marginLeft: 8, background: 'var(--accent-soft)', color: 'var(--accent-ink)' }}>{gmail.data.needsReview}</span> : null}</NavLink>
          <NavLink to="/settings">Settings</NavLink>
        </div>
        <div className="sidebar-foot">
          <div className="card" style={{ padding: 14, display: 'flex', flexDirection: 'column', gap: 10, background: 'var(--surface-2)' }}>
            <div className="subtle" style={{ fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em' }}>Connections</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: '50%', background: state === 'ok' ? '#12B76A' : state === 'missing' ? '#98A2B3' : '#DC6803' }} />
              <span style={{ fontWeight: 500 }}>Extension</span>
              <span className="subtle" style={{ marginLeft: 'auto' }}>
                {state === 'ok' ? 'connected' : state === 'missing' ? 'not detected' : state === 'outdated' ? 'update needed' : state === 'other' ? 'other account' : 'signed out'}
              </span>
            </div>
            {state === 'outdated' && (
              <div role="alert" style={{ color: 'var(--warn-ink)', fontSize: 12 }}>
                <strong>Your extension is out of date{extension.version ? ` (v${extension.version})` : ''}</strong> and may miss applications.
                Open <code>chrome://extensions</code>, click the reload icon on Job Tracker (it should then say v{MIN_EXTENSION_VERSION}),
                then close and reopen your job-site tabs.
              </div>
            )}
            {state === 'other' && (
              <div role="alert" style={{ color: 'var(--warn-ink)', fontSize: 12 }}>
                The extension is signed in as <strong style={{ wordBreak: 'break-all' }}>{extension.account}</strong>, so its applications go to that account.{' '}
                <button type="button" className="btn btn-ghost" style={{ minHeight: 28, padding: 0 }} onClick={resync}>Switch it to {user?.email}</button>
              </div>
            )}
            {state === 'out' && (
              <div role="alert" style={{ color: 'var(--warn-ink)', fontSize: 12 }}>
                The extension isn't signed in. <button type="button" className="btn btn-ghost" style={{ minHeight: 28, padding: 0 }} onClick={resync}>Connect it</button>
              </div>
            )}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: '50%', background: gmail.data?.connected && gmail.data.state === 'ACTIVE' ? '#12B76A' : gmail.data?.state === 'EXPIRED' ? '#DC6803' : '#98A2B3' }} />
              <span style={{ fontWeight: 500 }}>Gmail</span>
              <NavLink to="/settings" className="subtle" style={{ marginLeft: 'auto' }}>
                {gmail.data?.connected ? (gmail.data.state === 'ACTIVE' ? 'connected' : 'reconnect') : 'connect'}
              </NavLink>
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '0 4px' }}>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user?.name || 'You'}</div>
              <div className="subtle" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user?.email}</div>
            </div>
            <button type="button" className="btn btn-ghost" onClick={signOut}>Log out</button>
          </div>
        </div>
      </nav>
      <main className="main">
        <Outlet />
      </main>
    </div>
  )
}
