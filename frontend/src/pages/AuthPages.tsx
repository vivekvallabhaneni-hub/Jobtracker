import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { authApi, problem } from '../lib/api'
import { useAuth } from '../lib/auth'
import type { ApiProblem, AuthResponse } from '../lib/types'
import GoogleButton, { googleEnabled } from '../components/GoogleButton'
import PasswordField from '../components/PasswordField'
import { Alert, BrandMark } from '../components/ui'

function AuthCard({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="auth-wrap">
      <div className="card auth-card">
        <div className="brand" style={{ padding: 0 }}><BrandMark />Job Tracker</div>
        <div>
          <h1 style={{ fontSize: 24 }}>{title}</h1>
          {subtitle && <p className="muted" style={{ margin: '6px 0 0' }}>{subtitle}</p>}
        </div>
        {children}
        <p className="muted" style={{ margin: 0, fontSize: 13, textAlign: 'center' }}><Link to="/privacy">Privacy policy</Link></p>
      </div>
    </div>
  )
}

/** After sign-in: go back to where the user came from; the extension handoff happens in AuthProvider.signIn. */
function useFinishSignIn() {
  const { signIn } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  return (res: AuthResponse) => {
    signIn(res)
    navigate(params.get('from') === 'extension' ? '/?extension=connected' : (params.get('next') || '/'), { replace: true })
  }
}

function GoogleSection({ onError }: { onError: (p: ApiProblem) => void }) {
  const finish = useFinishSignIn()
  if (!googleEnabled) return null
  return (
    <>
      <GoogleButton onCredential={(idToken) => authApi.google(idToken).then(finish).catch((e) => onError(problem(e)))} />
      <div className="divider">or</div>
    </>
  )
}

/** "Check your inbox" screen with a throttled resend button. */
function CheckInbox({ email }: { email: string }) {
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')
  const [err, setErr] = useState<string | null>(null)
  const resend = async () => {
    setState('sending'); setErr(null)
    try { await authApi.resendVerification(email); setState('sent') } catch (e) { setErr(problem(e).detail ?? null); setState('error') }
  }
  return (
    <AuthCard title="Check your email" subtitle={`We sent a confirmation link to ${email}.`}>
      <Alert kind="ok">Click the link in that email to activate your account. It expires in 24 hours.</Alert>
      <p className="muted" style={{ margin: 0 }}>
        Can't find it? Check your spam folder, or send it again. If you already have an account with this address, the email
        tells you so instead.
      </p>
      {state === 'sent' && <Alert kind="ok">Sent again. It can take a minute to arrive.</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <button type="button" className="btn btn-block" disabled={state === 'sending'} onClick={resend}>
        {state === 'sending' ? 'Sending…' : 'Resend the email'}
      </button>
      <p style={{ margin: 0, textAlign: 'center' }}><Link to="/login">Back to sign in</Link></p>
    </AuthCard>
  )
}

export function LoginPage() {
  const finish = useFinishSignIn()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState<ApiProblem | null>(null)
  const [busy, setBusy] = useState(false)
  const [resent, setResent] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setErr(null); setResent(false)
    try { finish(await authApi.login({ email, password })) } catch (e2) { setErr(problem(e2)) } finally { setBusy(false) }
  }

  const resend = async () => {
    try { await authApi.resendVerification(email); setResent(true) } catch (e) { setErr(problem(e)) }
  }

  return (
    <AuthCard title="Welcome back"
      subtitle={params.get('from') === 'extension' ? 'Sign in to connect the Chrome extension.' : 'Sign in to see all your applications.'}>
      {params.get('verified') === '1' && <Alert kind="ok">Email confirmed. You can sign in now.</Alert>}
      {params.get('reset') === 'done' && <Alert kind="ok">Password updated. Sign in with your new password.</Alert>}
      {err && err.code === 'EMAIL_NOT_VERIFIED' ? (
        <Alert kind="warn">
          <div>
            <strong>Confirm your email first.</strong> We sent a link to {email}; open it, then sign in again.{' '}
            {resent ? <strong>Sent again.</strong> : <button type="button" className="btn btn-ghost" style={{ minHeight: 24, padding: 0 }} onClick={resend}>Resend the email</button>}
          </div>
        </Alert>
      ) : err && <Alert kind="error">{err.detail}</Alert>}
      <GoogleSection onError={setErr} />
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <label className="field">Email
          <input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="field">
          <span style={{ display: 'flex', justifyContent: 'space-between' }}>Password <Link to="/forgot-password" style={{ fontWeight: 500 }}>Forgot?</Link></span>
          <input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      <p className="muted" style={{ margin: 0, textAlign: 'center' }}>
        New here? <Link to={`/signup${params.toString() ? `?${params}` : ''}`}>Create an account</Link>
      </p>
    </AuthCard>
  )
}

export function SignupPage() {
  const [params] = useSearchParams()
  const [form, setForm] = useState({ name: '', email: '', password: '' })
  const [err, setErr] = useState<ApiProblem | null>(null)
  const [busy, setBusy] = useState(false)
  const [sentTo, setSentTo] = useState<string | null>(null)
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value })
  const { signIn } = useAuth()
  const navigate = useNavigate()

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setErr(null)
    try { await authApi.signup(form); setSentTo(form.email.trim()) } catch (e2) { setErr(problem(e2)) } finally { setBusy(false) }
  }

  if (sentTo) return <CheckInbox email={sentTo} />

  return (
    <AuthCard title="Create your account" subtitle="Track every application in one place. No spreadsheets.">
      {err && <Alert kind="error">{err.errors ? Object.values(err.errors).join(' ') : err.detail}</Alert>}
      {googleEnabled && (
        <>
          <GoogleButton onCredential={(idToken) => authApi.google(idToken)
            .then((res) => { signIn(res); navigate(params.get('from') === 'extension' ? '/?extension=connected' : '/', { replace: true }) })
            .catch((e) => setErr(problem(e)))} />
          <div className="divider">or</div>
        </>
      )}
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <label className="field">Name
          <input className="input" autoComplete="name" required value={form.name} onChange={set('name')} />
        </label>
        <label className="field">Email
          <input className="input" type="email" autoComplete="email" required value={form.email} onChange={set('email')} />
        </label>
        <PasswordField label="Password" value={form.password} onChange={(password) => setForm({ ...form, password })} email={form.email} name={form.name} />
        <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
      </form>
      <p className="muted" style={{ margin: 0, textAlign: 'center' }}>
        Already have an account? <Link to={`/login${params.toString() ? `?${params}` : ''}`}>Sign in</Link>
      </p>
    </AuthCard>
  )
}

/** Opened from the link in the confirmation email. */
export function VerifyEmailPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const navigate = useNavigate()
  const [state, setState] = useState<'working' | 'failed'>(token ? 'working' : 'failed')
  const [msg, setMsg] = useState<string | null>(token ? null : 'This confirmation link is incomplete.')
  const started = useRef(false) // StrictMode runs effects twice in dev; the token is single-use

  useEffect(() => {
    if (!token || started.current) return
    started.current = true
    authApi.verifyEmail(token)
      .then(() => navigate('/login?verified=1', { replace: true }))
      .catch((e) => { setMsg(problem(e).detail ?? 'Could not confirm your email.'); setState('failed') })
  }, [token, navigate])

  return (
    <AuthCard title={state === 'working' ? 'Confirming your email…' : "We couldn't confirm your email"}>
      {state === 'failed' && (
        <>
          <Alert kind="error">{msg}</Alert>
          <p className="muted" style={{ margin: 0 }}>
            The link may have expired or already been used. If you've already confirmed, just sign in. Otherwise sign in and we'll send you a new link.
          </p>
          <Link className="btn btn-primary btn-lg btn-block" to="/login">Go to sign in</Link>
        </>
      )}
    </AuthCard>
  )
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [err, setErr] = useState<ApiProblem | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setErr(null)
    try { await authApi.forgot(email); setSent(true) } catch (e2) { setErr(problem(e2)) } finally { setBusy(false) }
  }

  return (
    <AuthCard title="Reset your password" subtitle="We'll email you a link to choose a new password.">
      {sent ? (
        <Alert kind="ok">If an account exists for {email}, a reset link is on its way. It expires in 30 minutes.</Alert>
      ) : (
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {err && <Alert kind="error">{err.detail}</Alert>}
          <label className="field">Email
            <input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy ? 'Sending…' : 'Send reset link'}</button>
        </form>
      )}
      <p style={{ margin: 0, textAlign: 'center' }}><Link to="/login">Back to sign in</Link></p>
    </AuthCard>
  )
}

export function ResetPasswordPage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const token = params.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (password !== confirm) { setErr("Passwords don't match"); return }
    setBusy(true); setErr(null)
    try {
      await authApi.reset(token, password)
      navigate('/login?reset=done', { replace: true })
    } catch (e2) { setErr(problem(e2).detail ?? null) } finally { setBusy(false) }
  }

  return (
    <AuthCard title="Choose a new password" subtitle="You'll be signed out on all your devices.">
      {!token && <Alert kind="error">This reset link is incomplete. Request a new one.</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <PasswordField label="New password" value={password} onChange={setPassword} email="" name="" />
        <label className="field">Confirm new password
          <input className="input" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </label>
        <button className="btn btn-primary btn-lg btn-block" disabled={busy || !token}>{busy ? 'Saving…' : 'Update password'}</button>
      </form>
      <p style={{ margin: 0, textAlign: 'center' }}><Link to="/forgot-password">Request a new link</Link></p>
    </AuthCard>
  )
}
