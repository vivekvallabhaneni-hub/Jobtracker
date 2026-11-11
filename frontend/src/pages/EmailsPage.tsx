import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { appsApi, gmailApi, problem } from '../lib/api'
import { STATUS, fmtDateTime } from '../lib/format'
import type { EmailItem } from '../lib/types'
import { Alert, Spinner, StatusPill } from '../components/ui'

function senderLabel(e: EmailItem) {
  return e.senderName ? `${e.senderName} · ${e.senderDomain ?? ''}` : (e.sender ?? 'Unknown sender')
}

/** One email waiting for the user: pick which application it belongs to, or say it's not about one. */
function ReviewCard({ email }: { email: EmailItem }) {
  const qc = useQueryClient()
  const [picked, setPicked] = useState(email.candidates[0]?.applicationId ?? '')
  const [error, setError] = useState<string | null>(null)
  // the whole list of the user's applications, used only when none of the suggestions is right
  const all = useQuery({ queryKey: ['applications', 'for-email-pick'], queryFn: () => appsApi.list({ view: 'all', size: 100 }), enabled: email.candidates.length === 0 })

  const done = () => {
    qc.invalidateQueries({ queryKey: ['gmail'] })
    qc.invalidateQueries({ queryKey: ['applications'] })
    qc.invalidateQueries({ queryKey: ['summary'] })
  }
  const confirm = useMutation({ mutationFn: () => gmailApi.confirm(email.id, picked), onSuccess: done, onError: (e) => setError(problem(e).detail ?? 'Could not save') })
  const dismiss = useMutation({ mutationFn: () => gmailApi.dismiss(email.id), onSuccess: done, onError: (e) => setError(problem(e).detail ?? 'Could not save') })

  const options = email.candidates.length > 0
    ? email.candidates.map((c) => ({ id: c.applicationId, label: `${c.companyName} · ${c.jobTitle} (${STATUS[c.status].label})` }))
    : (all.data?.items ?? []).map((a) => ({ id: a.id, label: `${a.companyName} · ${a.jobTitle} (${STATUS[a.status].label})` }))

  return (
    <li className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
        <strong style={{ overflowWrap: 'anywhere' }}>{email.subject || '(no subject)'}</strong>
        <span className="subtle">{email.receivedAt ? fmtDateTime(email.receivedAt) : ''}</span>
      </div>
      <div className="subtle">{senderLabel(email)}</div>
      {email.snippet && <p className="muted" style={{ margin: 0, overflowWrap: 'anywhere' }}>{email.snippet}</p>}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        {email.suggestedStatus && <><span className="subtle">This email looks like:</span><StatusPill status={email.suggestedStatus} /></>}
        {email.reason && <span className="subtle">{email.reason}</span>}
      </div>
      {error && <Alert kind="error">{error}</Alert>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <label className="field" style={{ flex: '1 1 280px', margin: 0 }}>
          <span className="subtle">{email.candidates.length > 0 ? 'Which application is this about?' : 'No application matched. Link it to one?'}</span>
          <select className="input" value={picked} onChange={(e) => setPicked(e.target.value)}>
            <option value="">Choose an application…</option>
            {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
          </select>
        </label>
        <button type="button" className="btn btn-primary" disabled={!picked || confirm.isPending} onClick={() => confirm.mutate()}>
          {email.suggestedStatus ? `Link and mark ${STATUS[email.suggestedStatus].label}` : 'Link it'}
        </button>
        <button type="button" className="btn" disabled={dismiss.isPending} onClick={() => dismiss.mutate()}>Not about my applications</button>
      </div>
    </li>
  )
}

export default function EmailsPage() {
  const status = useQuery({ queryKey: ['gmail', 'status'], queryFn: gmailApi.status })
  const review = useQuery({ queryKey: ['gmail', 'emails', 'review'], queryFn: () => gmailApi.emails('review'), enabled: !!status.data?.connected })
  const history = useQuery({ queryKey: ['gmail', 'emails', 'all'], queryFn: () => gmailApi.emails('all'), enabled: !!status.data?.connected })

  if (status.isPending) return <Spinner />
  if (!status.data?.connected) {
    return (
      <div style={{ maxWidth: 720, display: 'flex', flexDirection: 'column', gap: 16 }}>
        <h1>Emails</h1>
        <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <h2>Connect Gmail to track replies automatically</h2>
          <p className="muted" style={{ margin: 0 }}>
            When a company writes back (interview, assessment, offer, rejection), Job Tracker can update that application for you.
            It only reads hiring-related mail, can't send or delete anything, and you can disconnect at any time.
          </p>
          <div><Link className="btn btn-primary" to="/settings">Go to Settings to connect</Link></div>
        </section>
      </div>
    )
  }

  const waiting = review.data ?? []
  const handled = (history.data ?? []).filter((e) => e.state === 'MATCHED')
  return (
    <div style={{ maxWidth: 820, width: '100%', display: 'flex', flexDirection: 'column', gap: 24 }}>
      <h1>Emails</h1>
      {status.data.state === 'EXPIRED' && (
        <Alert kind="warn">Gmail access expired or was removed. <Link to="/settings">Connect Gmail again in Settings.</Link></Alert>
      )}

      <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <h2>Needs your check {waiting.length > 0 && <span className="subtle">({waiting.length})</span>}</h2>
        <p className="muted" style={{ margin: 0 }}>Emails that look like replies to a job, but where it isn't certain which application they belong to.</p>
        {review.isPending && <Spinner />}
        {review.data && waiting.length === 0 && <div className="empty">Nothing to check. Everything was either applied automatically or isn't about a job.</div>}
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 12 }}>
          {waiting.map((e) => <ReviewCard key={e.id} email={e} />)}
        </ul>
      </section>

      <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <h2>Already applied to your applications</h2>
        {history.isPending && <Spinner />}
        {history.data && handled.length === 0 && <div className="empty">No emails have updated an application yet.</div>}
        <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {handled.map((e) => (
            <li key={e.id} style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '2px 12px', padding: '10px 0', borderBottom: '1px solid var(--divider)' }}>
              <span style={{ minWidth: 0 }}>
                <span style={{ fontWeight: 500, overflowWrap: 'anywhere' }}>{e.subject}</span>
                <span className="subtle"> · {senderLabel(e)}</span>
                <div className="subtle">
                  {e.application ? <Link to={`/applications/${e.application.id}`}>{e.application.companyName} · {e.application.jobTitle}</Link> : 'Application removed'}
                  {e.suggestedStatus ? <> · email said: {STATUS[e.suggestedStatus].label}</> : null}
                </div>
              </span>
              <span className="subtle">{e.receivedAt ? fmtDateTime(e.receivedAt) : ''}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
