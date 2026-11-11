import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { appsApi, problem } from '../lib/api'
import { EVENT_SOURCE, JOB_TYPE, PLATFORM, STATUS, STATUSES, fmtDate, fmtDateTime, isAutoSource, toLocalInput, safeHref, whereApplied } from '../lib/format'
import type { ApiProblem, AppEvent, ApplicationDetail, Status } from '../lib/types'
import ApplicationForm, { toInput, type FormValues } from '../components/ApplicationForm'
import Modal from '../components/Modal'
import { Alert, CompanyTile, Spinner, StatusPill } from '../components/ui'

function eventTitle(e: AppEvent) {
  switch (e.type) {
    case 'APPLIED': return 'Application submitted'
    case 'SAVED': return 'Saved to apply later'
    case 'STATUS_CHANGED': return e.toStatus ? `Moved to ${STATUS[e.toStatus].label}` : 'Status changed'
    case 'NOTE': return e.description ?? 'Note'
    case 'ARCHIVED': return 'Archived'
    case 'UNARCHIVED': return 'Restored from archive'
    case 'EMAIL_RECEIVED': return 'Email received'
    case 'DETAILS_UPDATED': return 'Details filled in'
  }
}

function sourceLabel(e: AppEvent) {
  const base = EVENT_SOURCE[e.source]
  return e.confidence != null ? `${base} · ${Math.round(e.confidence * 100)}% match` : base
}

function toForm(a: ApplicationDetail): FormValues {
  return {
    companyName: a.needsCompany && a.companyName === 'Unknown company' ? '' : a.companyName,
    jobTitle: a.needsTitle ? '' : a.jobTitle,
    platform: a.platform, jobUrl: a.jobUrl ?? '', location: a.location ?? '',
    jobType: a.jobType ?? '', externalJobId: a.externalJobId ?? '', applicationDate: toLocalInput(a.applicationDate),
    status: a.status, jobDescription: a.jobDescription ?? '', notes: a.notes ?? '',
  }
}

const ENRICH_NOTES: Record<string, { kind: 'ok' | 'warn'; text: string }> = {
  UPDATED: { kind: 'ok', text: 'Found them! The details were read from the job link.' },
  NOTHING_FOUND: { kind: 'warn', text: "We opened the job link but couldn't find the role or company on the page." },
  LOGIN_REQUIRED: { kind: 'warn', text: "That site needs you to be signed in, so we can't read the page for you." },
  BLOCKED: { kind: 'warn', text: "We can't open that kind of link from our servers." },
  FETCH_FAILED: { kind: 'warn', text: "We couldn't open the job link (the page may have been removed or is blocking us)." },
  TOO_MANY_ATTEMPTS: { kind: 'warn', text: "We've already tried several times. Please add the details yourself." },
  NOT_NEEDED: { kind: 'ok', text: 'Nothing left to fill in.' },
}

/** Remounted (via key) whenever the saved notes change, so the draft always starts from the server value. */
function NotesCard({ saved, busy, onSave }: { saved: string; busy: boolean; onSave: (notes: string) => void }) {
  const [notes, setNotes] = useState(saved)
  return (
    <section className="card card-pad" aria-label="Notes" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <label htmlFor="notes"><h2>Notes</h2></label>
      <textarea id="notes" className="textarea" maxLength={10000} value={notes} onChange={(e) => setNotes(e.target.value)}
        placeholder="Referrals, contacts, prep notes…" />
      {notes !== saved && (
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="btn" onClick={() => setNotes(saved)}>Discard</button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onSave(notes)}>Save notes</button>
        </div>
      )}
    </section>
  )
}

export default function ApplicationDetailPage() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const query = useQuery({ queryKey: ['application', id], queryFn: () => appsApi.get(id) })
  const [editing, setEditing] = useState(false)
  const [editError, setEditError] = useState<ApiProblem | null>(null)
  const [newEvent, setNewEvent] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)

  const app = query.data

  const refresh = (updated: ApplicationDetail) => {
    qc.setQueryData(['application', id], updated)
    qc.invalidateQueries({ queryKey: ['applications'] })
    qc.invalidateQueries({ queryKey: ['summary'] })
    setActionError(null)
  }
  const onFail = (e: unknown) => setActionError(problem(e).detail ?? 'Something went wrong')

  const status = useMutation({ mutationFn: (s: Status) => appsApi.setStatus(id, s), onSuccess: refresh, onError: onFail })
  const saveNotes = useMutation({ mutationFn: (notes: string) => appsApi.update(id, { notes }), onSuccess: refresh, onError: onFail })
  const addEvent = useMutation({
    mutationFn: () => appsApi.addEvent(id, newEvent.trim()),
    onSuccess: (a) => { refresh(a); setNewEvent('') },
    onError: onFail,
  })
  const [enrichNote, setEnrichNote] = useState<{ kind: 'ok' | 'warn'; text: string } | null>(null)
  const enrich = useMutation({
    mutationFn: () => appsApi.enrich(id),
    onSuccess: (r) => {
      refresh(r.application)
      setEnrichNote(ENRICH_NOTES[r.outcome] ?? ENRICH_NOTES.FETCH_FAILED)
    },
    onError: onFail,
  })
  const archive = useMutation({ mutationFn: (v: boolean) => appsApi.archive(id, v), onSuccess: refresh, onError: onFail })
  const remove = useMutation({
    mutationFn: () => appsApi.remove(id),
    onSuccess: () => {
      qc.removeQueries({ queryKey: ['application', id] })
      qc.invalidateQueries({ queryKey: ['applications'] })
      qc.invalidateQueries({ queryKey: ['summary'] })
      navigate('/', { replace: true })
    },
    onError: onFail,
  })
  const edit = useMutation({
    mutationFn: (v: FormValues) => {
      const input = toInput(v)
      // empty strings clear optional fields on the server (it treats blank as "remove")
      return appsApi.update(id, { ...input, jobUrl: input.jobUrl ?? '', location: input.location ?? '', externalJobId: input.externalJobId ?? '',
        jobDescription: input.jobDescription ?? '', notes: input.notes ?? '', jobType: input.jobType ?? undefined, status: undefined })
    },
    onSuccess: (a) => { refresh(a); setEditing(false) },
    onError: (e) => setEditError(problem(e)),
  })

  if (query.isPending) return <Spinner />
  if (query.isError || !app) {
    const p = problem(query.error)
    return (
      <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
        <h1 style={{ fontSize: 22 }}>{p.status === 404 ? 'Application not found' : "Couldn't load this application"}</h1>
        <p className="muted" style={{ margin: 0 }}>{p.status === 404 ? 'It may have been deleted.' : p.detail}</p>
        <Link to="/" className="btn">Back to applications</Link>
      </div>
    )
  }

  const timeline = [...app.events].reverse()

  return (
    <div style={{ maxWidth: 1200, width: '100%', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 24 }}>
      <Link to="/" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 500, alignSelf: 'flex-start' }}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
        All applications
      </Link>

      {app.archived && <Alert kind="warn">This application is archived. It's hidden from your main list.</Alert>}
      {actionError && <Alert kind="error">{actionError}</Alert>}
      {(app.needsCompany || app.needsTitle) && (
        <section className="alert alert-warn" style={{ flexDirection: 'column', gap: 10 }} aria-label="Needs details">
          <div>
            <strong>We couldn't read the {[app.needsTitle && 'role', app.needsCompany && 'company'].filter(Boolean).join(' or ')} for this application.</strong>{' '}
            We saved the job link, so nothing is lost.{app.jobUrl ? ' Open the job page to check, or let us try reading it again.' : ''}
          </div>
          {enrichNote && <div role="status" style={{ fontWeight: 600 }}>{enrichNote.text}</div>}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            {safeHref(app.jobUrl) && <a className="btn" href={safeHref(app.jobUrl)} target="_blank" rel="noreferrer noopener">Open job page</a>}
            {app.jobUrl && <button type="button" className="btn" disabled={enrich.isPending} onClick={() => enrich.mutate()}>{enrich.isPending ? 'Reading…' : 'Try reading it again'}</button>}
            <button type="button" className="btn btn-primary" onClick={() => { setEditError(null); setEditing(true) }}>Fill in details</button>
          </div>
        </section>
      )}

      <header className="card card-pad detail-head">
        <CompanyTile name={app.companyName} size={56} />
        <div style={{ flex: '1 1 320px', display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
            <h1 style={{ fontSize: 26 }}>{app.jobTitle}</h1>
            <StatusPill status={app.status} />
          </div>
          <div className="muted">
            {[app.companyName, app.location, app.jobType && JOB_TYPE[app.jobType]].filter(Boolean).join(' · ')}
            {' · '}Applied via {whereApplied(app)} on {fmtDate(app.applicationDate)}
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--muted)', fontWeight: 500 }}>
            Status
            <select className="select" style={{ width: 'auto' }} value={app.status} disabled={status.isPending}
              onChange={(e) => status.mutate(e.target.value as Status)}>
              {STATUSES.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
            </select>
          </label>
          <button type="button" className="btn" onClick={() => { setEditError(null); setEditing(true) }}>Edit</button>
          <button type="button" className="btn" disabled={archive.isPending} onClick={() => archive.mutate(!app.archived)}>
            {app.archived ? 'Restore' : 'Archive'}
          </button>
          <button type="button" className="btn btn-danger" disabled={remove.isPending}
            onClick={() => { if (window.confirm(`Delete ${app.companyName} · ${app.jobTitle}? This removes its timeline too and can't be undone.`)) remove.mutate() }}>
            Delete
          </button>
        </div>
      </header>

      <div className="detail-cols">
        <div className="col-main">
          <section className="card card-pad" aria-label="Timeline">
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 16 }}>
              <h2>Timeline</h2>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14 }} className="subtle">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span className="tl-dot auto" style={{ width: 10, height: 10, margin: 0, boxShadow: 'none' }} />Detected automatically</span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span className="tl-dot manual" style={{ width: 10, height: 10, margin: 0 }} />Added by you</span>
              </div>
            </div>
            <ol className="timeline">
              {timeline.map((e, i) => {
                const auto = isAutoSource(e.source)
                return (
                  <li key={e.id}>
                    <div className="tl-rail">
                      <span className={`tl-dot ${auto ? 'auto' : 'manual'}`} aria-hidden="true" />
                      {i < timeline.length - 1 && <span className="tl-line" aria-hidden="true" />}
                    </div>
                    <div className="tl-body">
                      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
                        <span style={{ fontWeight: 600 }}>{eventTitle(e)}</span>
                        <span className={`src ${auto ? 'auto' : 'manual'}`}>{sourceLabel(e)}</span>
                        {e.type === 'STATUS_CHANGED' && e.fromStatus && e.toStatus && (
                          <span className="subtle">{STATUS[e.fromStatus].label} → {STATUS[e.toStatus].label}</span>
                        )}
                      </div>
                      {e.type !== 'NOTE' && e.description && e.description !== 'Status changed' && <div className="muted">{e.description}</div>}
                      <div className="subtle">{fmtDateTime(e.eventDate)}</div>
                    </div>
                  </li>
                )
              })}
            </ol>
            <form style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}
              onSubmit={(e: FormEvent) => { e.preventDefault(); if (newEvent.trim()) addEvent.mutate() }}>
              <label style={{ flex: '1 1 260px' }}>
                <span className="sr-only">Add an event</span>
                <input className="input" maxLength={1000} placeholder="Add an event, e.g. “Assessment completed”" value={newEvent} onChange={(e) => setNewEvent(e.target.value)} />
              </label>
              <button className="btn" disabled={!newEvent.trim() || addEvent.isPending}>Add event</button>
            </form>
          </section>
        </div>

        <aside className="col-side">
          <section className="card card-pad" aria-label="Job details">
            <h2 style={{ marginBottom: 14 }}>Job details</h2>
            <dl className="dl">
              <dt>Company</dt><dd>{app.companyName}</dd>
              <dt>Platform</dt><dd>{PLATFORM[app.platform]}</dd>
              {app.sourceSite && <><dt>Website</dt><dd>{app.sourceSite}</dd></>}
              <dt>Location</dt><dd>{app.location ?? '—'}</dd>
              <dt>Job type</dt><dd>{app.jobType ? JOB_TYPE[app.jobType] : '—'}</dd>
              <dt>Applied</dt><dd>{fmtDateTime(app.applicationDate)}</dd>
              <dt>Job ID</dt><dd>{app.externalJobId ?? '—'}</dd>
              <dt>Job posting</dt>
              <dd>{safeHref(app.jobUrl) ? <a href={safeHref(app.jobUrl)} target="_blank" rel="noreferrer noopener">Open posting</a> : '—'}</dd>
            </dl>
          </section>

          <NotesCard key={app.notes ?? ''} saved={app.notes ?? ''} busy={saveNotes.isPending} onSave={(n) => saveNotes.mutate(n)} />

          {app.jobDescription && (
            <section className="card card-pad" aria-label="Job description">
              <h2 style={{ marginBottom: 10 }}>Job description</h2>
              <div className="muted" style={{ whiteSpace: 'pre-line', maxHeight: 320, overflowY: 'auto' }}>{app.jobDescription}</div>
            </section>
          )}
        </aside>
      </div>

      <Modal open={editing} title="Edit application" onClose={() => setEditing(false)}>
        <ApplicationForm initial={toForm(app)} submitLabel="Save changes" busy={edit.isPending} error={editError}
          onCancel={() => setEditing(false)} onSubmit={(v) => edit.mutate(v)} />
      </Modal>
    </div>
  )
}
