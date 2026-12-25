import { useEffect, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { authApi, gmailApi, problem, tokenStore } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDateTime } from '../lib/format'
import { MIN_EXTENSION_VERSION, isOutdated, onExtensionPresence, shareSessionWithExtension, type ExtensionInfo } from '../lib/extensionBridge'
import PasswordField from '../components/PasswordField'
import { Alert } from '../components/ui'

const EVENT_LABEL: Record<string, string> = {
  SIGNUP: 'Account created',
  EMAIL_VERIFIED: 'Email confirmed',
  LOGIN: 'Signed in',
  LOGIN_GOOGLE: 'Signed in with Google',
  LOGIN_FAILED: 'Failed sign-in attempt',
  PASSWORD_RESET_REQUESTED: 'Password reset requested',
  PASSWORD_RESET: 'Password reset',
  PASSWORD_CHANGED: 'Password changed',
  SESSIONS_REVOKED: 'Logged out of all devices',
  DATA_EXPORTED: 'Data exported',
  GMAIL_CONNECTED: 'Gmail connected',
  GMAIL_DISCONNECTED: 'Gmail disconnected',
}

/** Short, readable browser name from a User-Agent string. */
function deviceName(ua: string | null) {
  if (!ua) return 'Unknown device'
  const browser = /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : /Firefox\//.test(ua) ? 'Firefox' : /Safari\//.test(ua) ? 'Safari' : 'Browser'
  const os = /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'macOS' : /Android/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) ? 'iOS' : /Linux/.test(ua) ? 'Linux' : ''
  return os ? `${browser} on ${os}` : browser
}

function GmailSection() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const result = params.get('gmail')
  const [message, setMessage] = useState<{ kind: 'ok' | 'error' | 'warn'; text: string } | null>(null)
  const status = useQuery({ queryKey: ['gmail', 'status'], queryFn: gmailApi.status })

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['gmail'] })
    qc.invalidateQueries({ queryKey: ['applications'] })
    qc.invalidateQueries({ queryKey: ['summary'] })
    qc.invalidateQueries({ queryKey: ['security-events'] })
  }
  const sync = useMutation({
    mutationFn: gmailApi.sync,
    onSuccess: (r) => {
      refresh()
      setMessage({
        kind: r.failed > 0 ? 'warn' : 'ok',
        text: r.checked === 0 ? 'Checked your inbox: nothing new.'
          : `Read ${r.checked} new email${r.checked === 1 ? '' : 's'}: ${r.created > 0 ? `${r.created} new application${r.created === 1 ? '' : 's'} added, ` : ''}${r.updated} updated your applications, ${r.needsReview} need your check, ${r.ignored} weren't about a job.`
            + (r.moreToCome ? ' There are more to read; run it again.' : ''),
      })
    },
    onError: (e) => { refresh(); setMessage({ kind: 'error', text: problem(e).detail ?? 'Could not check your inbox' }) },
  })
  const connect = useMutation({
    mutationFn: gmailApi.connect,
    onSuccess: (url) => { window.location.assign(url) },
    onError: (e) => setMessage({ kind: 'error', text: problem(e).detail ?? 'Could not start the connection' }),
  })
  const disconnect = useMutation({
    mutationFn: gmailApi.disconnect,
    onSuccess: () => { refresh(); setMessage({ kind: 'ok', text: 'Gmail disconnected. Access was revoked and the emails we kept were deleted.' }) },
  })

  // coming back from Google: tell the user what happened, then read the inbox once
  useEffect(() => {
    if (!result) return
    setParams((p) => { p.delete('gmail'); return p }, { replace: true })
    if (result === 'connected') { setMessage({ kind: 'ok', text: 'Gmail connected. Reading your inbox…' }); sync.mutate() }
    else if (result === 'denied') setMessage({ kind: 'warn', text: 'Gmail was not connected: access was not granted.' })
    else setMessage({ kind: 'error', text: 'Gmail could not be connected. Please try again.' })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result])

  const s = status.data
  return (
    <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h2>Gmail</h2>
      <p className="muted" style={{ margin: 0 }}>
        Reads replies from companies (interview invites, assessments, offers, rejections) and updates the matching application.
        Read-only: it can't send, delete or change any email. Only hiring-related mail is kept, as sender, subject and a short snippet.
      </p>
      {message && <Alert kind={message.kind}>{message.text}</Alert>}
      {s && !s.configured && <Alert kind="warn">Gmail isn't set up on this server yet (the Google client ID and secret are missing). See the README, "Gmail".</Alert>}
      {s?.state === 'EXPIRED' && <Alert kind="warn">Gmail access expired or was removed in your Google account. Connect it again below.</Alert>}
      {s?.connected && s.state === 'ACTIVE' && (
        <div className="muted">
          Connected as <strong>{s.email}</strong>{s.lastSyncedAt ? <> · last checked {fmtDateTime(s.lastSyncedAt)}</> : ' · not checked yet'}.
          {s.needsReview > 0 && <> <Link to="/emails">{s.needsReview} email{s.needsReview === 1 ? '' : 's'} need{s.needsReview === 1 ? 's' : ''} your check.</Link></>}
        </div>
      )}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        {s?.connected && s.state === 'ACTIVE' ? (
          <>
            <button type="button" className="btn btn-primary" disabled={sync.isPending} onClick={() => sync.mutate()}>{sync.isPending ? 'Checking…' : 'Check inbox now'}</button>
            <button type="button" className="btn" disabled={disconnect.isPending}
              onClick={() => { if (window.confirm('Disconnect Gmail? We revoke access at Google and delete the emails we kept. Your applications stay.')) disconnect.mutate() }}>
              Disconnect
            </button>
          </>
        ) : (
          <button type="button" className="btn btn-primary" disabled={!s?.configured || connect.isPending} onClick={() => connect.mutate()}>
            {s?.state === 'EXPIRED' ? 'Connect Gmail again' : 'Connect Gmail'}
          </button>
        )}
      </div>
    </section>
  )
}

function SecurityActivity() {
  const events = useQuery({ queryKey: ['security-events'], queryFn: authApi.securityEvents })
  return (
    <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h2>Recent security activity</h2>
      <p className="muted" style={{ margin: 0 }}>Sign-ins and account changes. If something here isn't you, change your password and log out of all devices.</p>
      {events.isPending && <span className="muted">Loading…</span>}
      {events.data?.length === 0 && <span className="muted">Nothing yet.</span>}
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column' }}>
        {events.data?.slice(0, 12).map((e) => (
          <li key={e.id} style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 12px', justifyContent: 'space-between', padding: '8px 0', borderBottom: '1px solid var(--divider)' }}>
            <span style={{ fontWeight: 500, color: e.type === 'LOGIN_FAILED' ? 'var(--danger)' : undefined }}>{EVENT_LABEL[e.type] ?? e.type}</span>
            <span className="subtle">{fmtDateTime(e.at)} · {deviceName(e.device)}{e.ip ? ` · ${e.ip}` : ''}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function SettingsPage() {
  const { user, setUser, signIn, signOut } = useAuth()
  const qc = useQueryClient()
  const [name, setName] = useState(user?.name ?? '')
  const [profileMsg, setProfileMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [pw, setPw] = useState({ current: '', next: '' })
  const [pwMsg, setPwMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [sessionMsg, setSessionMsg] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState('')
  const [deleteErr, setDeleteErr] = useState<string | null>(null)
  const [extension, setExtension] = useState<ExtensionInfo>({ present: false, account: null, version: null })
  useEffect(() => onExtensionPresence(setExtension), [])

  if (!user) return null

  const saveProfile = async (e: FormEvent) => {
    e.preventDefault()
    try { setUser(await authApi.updateMe({ name })); setProfileMsg({ kind: 'ok', text: 'Profile saved.' }) }
    catch (err) { setProfileMsg({ kind: 'error', text: problem(err).detail ?? 'Could not save' }) }
  }

  const changePassword = async (e: FormEvent) => {
    e.preventDefault()
    try {
      // the server cancels every other session and hands back a fresh token for this one (and the extension)
      const res = await authApi.changePassword({ currentPassword: user.hasPassword ? pw.current : undefined, newPassword: pw.next })
      signIn(res)
      setPw({ current: '', next: '' })
      setPwMsg({ kind: 'ok', text: 'Password updated. You were signed out of your other devices, and we emailed you a confirmation.' })
      qc.invalidateQueries({ queryKey: ['security-events'] })
    } catch (err) {
      const p = problem(err)
      setPwMsg({ kind: 'error', text: p.detail ?? 'Could not update' })
    }
  }

  const logOutEverywhere = async () => {
    if (!window.confirm('Sign out of every device, including the Chrome extension? You will need to sign in again here.')) return
    try { await authApi.revokeSessions(); signOut() } catch (err) { setSessionMsg(problem(err).detail ?? 'Could not sign out other devices') }
  }

  const exportData = async () => {
    const blob = await authApi.exportData()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'job-tracker-export.json'
    a.click()
    URL.revokeObjectURL(url)
    qc.invalidateQueries({ queryKey: ['security-events'] })
  }

  const deleteAccount = async () => {
    try { await authApi.deleteAccount(); signOut() } catch (err) { setDeleteErr(problem(err).detail ?? 'Could not delete') }
  }

  const resync = () => { const t = tokenStore.get(); if (t) shareSessionWithExtension(t, user) }

  return (
    <div style={{ maxWidth: 720, width: '100%', display: 'flex', flexDirection: 'column', gap: 24 }}>
      <h1>Settings</h1>

      <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <h2>Profile</h2>
        {profileMsg && <Alert kind={profileMsg.kind}>{profileMsg.text}</Alert>}
        <form onSubmit={saveProfile} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <label className="field">Name
            <input className="input" maxLength={255} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <div className="field">Email
            <div className="muted" style={{ fontWeight: 400 }}>
              {user.email} · {user.emailVerified ? 'confirmed' : 'not confirmed'}{user.googleLinked ? ' · linked to Google' : ''}
            </div>
          </div>
          <div><button className="btn btn-primary">Save profile</button></div>
        </form>
      </section>

      <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <h2>{user.hasPassword ? 'Change password' : 'Set a password'}</h2>
        {!user.hasPassword && <p className="muted" style={{ margin: 0 }}>You sign in with Google. Add a password to also sign in with your email.</p>}
        {pwMsg && <Alert kind={pwMsg.kind}>{pwMsg.text}</Alert>}
        <form onSubmit={changePassword} className="form-grid">
          {user.hasPassword && (
            <label className="field">Current password
              <input className="input" type="password" autoComplete="current-password" required value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} />
            </label>
          )}
          <PasswordField label="New password" value={pw.next} onChange={(next) => setPw({ ...pw, next })} email={user.email} name={user.name ?? ''} />
          <div className="span-2"><button className="btn btn-primary">Update password</button></div>
        </form>
      </section>

      <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <h2>Devices</h2>
        <p className="muted" style={{ margin: 0 }}>
          Lost a device, used a shared computer, or noticed something odd? This signs out every browser and the Chrome extension at once.
        </p>
        {sessionMsg && <Alert kind="error">{sessionMsg}</Alert>}
        <div><button type="button" className="btn" onClick={logOutEverywhere}>Log out of all devices</button></div>
      </section>

      <SecurityActivity />

      <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <h2>Chrome extension</h2>
        {isOutdated(extension) ? (
          <Alert kind="warn">
            <div>
              <strong>Your extension is out of date{extension.version ? ` (v${extension.version})` : ''}</strong>, so it can miss applications
              (for example on Naukri). Open <code>chrome://extensions</code>, click the reload icon on Job Tracker (it should then say
              v{MIN_EXTENSION_VERSION}), then close and reopen your job-site tabs.
            </div>
          </Alert>
        ) : extension.present && extension.account?.toLowerCase() === user.email.toLowerCase() ? (
          <Alert kind="ok">The extension is installed and saves applications to {user.email}.</Alert>
        ) : extension.present ? (
          <Alert kind="warn">
            <div>
              The extension {extension.account ? <>is signed in as <strong>{extension.account}</strong>, so applications you capture go to that account, not {user.email}.</> : "isn't signed in."}{' '}
              <button type="button" className="btn btn-ghost" style={{ minHeight: 28, padding: 0 }} onClick={resync}>Use {user.email}</button>
            </div>
          </Alert>
        ) : (
          <p className="muted" style={{ margin: 0 }}>
            Not detected in this browser. Install the Job Tracker extension, then reload this page. It signs in automatically with this account.
          </p>
        )}
      </section>

      <GmailSection />

      <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <h2>Your data</h2>
        <p className="muted" style={{ margin: 0 }}>Download everything we store about you: your profile, applications and timelines, as JSON.</p>
        <div><button type="button" className="btn" onClick={exportData}>Export my data</button></div>
      </section>

      <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 12, borderColor: '#fecdca' }}>
        <h2 style={{ color: 'var(--danger)' }}>Delete account</h2>
        <p className="muted" style={{ margin: 0 }}>Permanently deletes your account and all your applications. This can't be undone.</p>
        {deleteErr && <Alert kind="error">{deleteErr}</Alert>}
        <label className="field">Type DELETE to confirm
          <input className="input" style={{ maxWidth: 240 }} value={confirmDelete} onChange={(e) => setConfirmDelete(e.target.value)} />
        </label>
        <div><button type="button" className="btn btn-danger" disabled={confirmDelete !== 'DELETE'} onClick={deleteAccount}>Delete my account</button></div>
      </section>
    </div>
  )
}
