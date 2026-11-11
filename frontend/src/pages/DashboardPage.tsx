import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { appsApi, problem, type ListParams } from '../lib/api'
import { CAPTURE, PLATFORM, PLATFORMS, VIEWS, fmtDate, safeHref, whereApplied } from '../lib/format'
import type { ApiProblem, Platform, View } from '../lib/types'
import ApplicationForm, { emptyForm, toInput, type FormValues } from '../components/ApplicationForm'
import Modal from '../components/Modal'
import { Alert, CompanyTile, Spinner, StatusPill } from '../components/ui'

const RANGES = [
  { id: '', label: 'Any date' },
  { id: '7', label: 'Last 7 days' },
  { id: '30', label: 'Last 30 days' },
  { id: '90', label: 'Last 90 days' },
]
const PAGE_SIZE = 25

function daysAgo(n: number) {
  const d = new Date()
  d.setDate(d.getDate() - n)
  return d.toISOString().slice(0, 10)
}

export default function DashboardPage() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const view = (params.get('view') as View) || 'all'
  const savedId = params.get('saved')
  const saved = useQuery({ queryKey: ['application', savedId], queryFn: () => appsApi.get(savedId!), enabled: !!savedId, retry: false })
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [platform, setPlatform] = useState<Platform | ''>('')
  const [range, setRange] = useState('')
  const [sort, setSort] = useState<ListParams['sort']>('latest')
  const [page, setPage] = useState(0)
  const [adding, setAdding] = useState(false)
  const [addError, setAddError] = useState<ApiProblem | null>(null)
  const [pendingDuplicate, setPendingDuplicate] = useState<FormValues | null>(null)

  // debounce search
  useEffect(() => {
    const t = setTimeout(() => { setQ(search); setPage(0) }, 250)
    return () => clearTimeout(t)
  }, [search])

  const listParams: ListParams = { view, q, platform, from: range ? daysAgo(Number(range)) : '', sort, page, size: PAGE_SIZE }
  const list = useQuery({ queryKey: ['applications', listParams], queryFn: () => appsApi.list(listParams), placeholderData: keepPreviousData })
  const summary = useQuery({ queryKey: ['summary'], queryFn: appsApi.summary })

  const create = useMutation({
    mutationFn: ({ values, allowDuplicate }: { values: FormValues; allowDuplicate: boolean }) => appsApi.create(toInput(values), allowDuplicate),
    onSuccess: (app) => {
      qc.invalidateQueries({ queryKey: ['applications'] })
      qc.invalidateQueries({ queryKey: ['summary'] })
      setAdding(false); setPendingDuplicate(null)
      navigate(`/applications/${app.id}`)
    },
    onError: (e, vars) => {
      const p = problem(e)
      setAddError(p)
      if (p.code === 'DUPLICATE_APPLICATION') setPendingDuplicate(vars.values)
    },
  })

  const selectView = (v: View) => {
    setPage(0)
    setParams(v === 'all' ? {} : { view: v })
  }

  const s = summary.data
  const stats = s ? [
    { label: 'Total applications', value: s.stats.total, hint: `Across ${Object.keys(s.byPlatform).length} platform${Object.keys(s.byPlatform).length === 1 ? '' : 's'}` },
    { label: 'Applied this month', value: s.stats.appliedThisMonth, hint: new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric' }).format(new Date()) },
    { label: 'Interview rate', value: `${s.stats.interviewRatePercent}%`, hint: `${s.stats.reachedInterview} reached interview or offer` },
    { label: 'Awaiting response', value: s.stats.awaitingResponse, hint: 'Applied, no reply yet' },
  ] : []

  const data = list.data
  const filtersActive = !!(q || platform || range)

  return (
    <>
      {savedId && saved.data && (
        <Alert kind="ok">
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', width: '100%' }}>
            <span style={{ flex: '1 1 260px' }}>
              <strong>Saved from the extension:</strong> {saved.data.jobTitle} · {saved.data.companyName}
              {saved.data.needsCompany || saved.data.needsTitle ? ' (we saved the link and will fill in the missing details)' : ''}
            </span>
            <Link className="btn" to={`/applications/${savedId}`}>View details</Link>
            <button type="button" className="btn btn-ghost" onClick={() => setParams({})}>Dismiss</button>
          </div>
        </Alert>
      )}
      {params.get('extension') === 'connected' && (
        <Alert kind="ok">The Chrome extension is now signed in. Applications you submit on supported sites will show up here.</Alert>
      )}

      <header className="page-head">
        <div>
          <h1>Applications</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>Every job you've applied to, captured by the extension or added by you.</p>
        </div>
        <button type="button" className="btn btn-primary btn-lg" onClick={() => { setAddError(null); setPendingDuplicate(null); setAdding(true) }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
          Add application
        </button>
      </header>

      {s && (
        <section className="stats" aria-label="Summary">
          {stats.map((st) => (
            <div key={st.label} className="card stat">
              <span className="stat-label">{st.label}</span>
              <span className="stat-value">{st.value}</span>
              <span className="subtle">{st.hint}</span>
            </div>
          ))}
        </section>
      )}

      {s && s.stats.needsDetails > 0 && (
        <Alert kind="warn">
          <div>
            <strong>{s.stats.needsDetails} application{s.stats.needsDetails === 1 ? ' needs' : 's need'} details.</strong>{' '}
            We saved the job link but couldn't read the role or company. Open {s.stats.needsDetails === 1 ? 'it' : 'them'} below to fill {s.stats.needsDetails === 1 ? 'it' : 'them'} in.
          </div>
        </Alert>
      )}

      <section className="card" aria-label="Application list">
        <div className="tabs" role="tablist" aria-label="Status views">
          {VIEWS.map((v) => (
            <button key={v.id} type="button" role="tab" className="tab" aria-selected={view === v.id} onClick={() => selectView(v.id)}>
              {v.label}
              {s && <span className="count">{s.views[v.id] ?? 0}</span>}
            </button>
          ))}
        </div>

        <div className="filters">
          <label className="search">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#5D6679" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
            <span className="sr-only">Search applications</span>
            <input type="search" placeholder="Search company or job title" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <label>
            <span className="sr-only">Platform</span>
            <select className="select" value={platform} onChange={(e) => { setPlatform(e.target.value as Platform | ''); setPage(0) }}>
              <option value="">All platforms</option>
              {PLATFORMS.map((p) => <option key={p} value={p}>{PLATFORM[p]}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">Applied date</span>
            <select className="select" value={range} onChange={(e) => { setRange(e.target.value); setPage(0) }}>
              {RANGES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">Sort</span>
            <select className="select" value={sort} onChange={(e) => setSort(e.target.value as ListParams['sort'])}>
              <option value="latest">Latest applied</option>
              <option value="updated">Recently updated</option>
              <option value="company">Company A–Z</option>
            </select>
          </label>
        </div>

        {list.isError && <div style={{ padding: '0 16px 16px' }}><Alert kind="error">{problem(list.error).detail}</Alert></div>}
        {list.isPending && <Spinner />}

        {data && data.items.length === 0 && (
          <div className="empty">
            {filtersActive ? (
              <>No applications match these filters.</>
            ) : view === 'all' && s?.stats.total === 0 ? (
              <>
                <strong style={{ color: 'var(--ink)', fontSize: 16 }}>No applications yet</strong>
                <span>Apply on LinkedIn, Naukri, Indeed and more with the extension installed, or add one yourself.</span>
                <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Add your first application</button>
              </>
            ) : (
              <>Nothing in this view yet.</>
            )}
          </div>
        )}

        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table className="apps">
              <thead>
                <tr>
                  <th scope="col">Company &amp; role</th>
                  <th scope="col">Platform</th>
                  <th scope="col">Status</th>
                  <th scope="col">Applied</th>
                  <th scope="col">Latest update</th>
                  <th scope="col">Captured</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((a) => (
                  <tr key={a.id} className={a.id === savedId ? 'row-new' : undefined}>
                    <td>
                      <div className="company-cell">
                        <CompanyTile name={a.companyName} />
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
                          <Link to={`/applications/${a.id}`}>{a.companyName}</Link>
                          <span className="muted" style={a.needsDetails ? { fontStyle: 'italic' } : undefined}>
                            {a.jobTitle}{a.location ? ` · ${a.location}` : ''}
                          </span>
                          {a.needsDetails && (
                            <span style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                              <span className="pill" style={{ background: 'var(--warn-bg)', color: 'var(--warn-ink)', border: '1px solid var(--warn-border)' }}>Needs details</span>
                              {safeHref(a.jobUrl) && <a href={safeHref(a.jobUrl)} target="_blank" rel="noreferrer noopener" style={{ fontSize: 12, fontWeight: 600 }}>Open job page</a>}
                            </span>
                          )}
                        </div>
                      </div>
                    </td>
                    <td><span className="badge" title={a.sourceSite ?? undefined}>{whereApplied(a)}</span></td>
                    <td><StatusPill status={a.status} /></td>
                    <td style={{ whiteSpace: 'nowrap' }}>{fmtDate(a.applicationDate)}</td>
                    <td className="muted">{a.latestEvent?.description ?? '—'}</td>
                    <td className="muted" style={{ whiteSpace: 'nowrap', fontSize: 13 }}>{CAPTURE[a.captureSource]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {data && data.totalItems > 0 && (
          <div className="list-foot">
            <span>Showing {data.page * data.size + 1}–{data.page * data.size + data.items.length} of {data.totalItems}</span>
            {data.totalPages > 1 && (
              <span style={{ display: 'flex', gap: 8 }}>
                <button type="button" className="btn" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
                <button type="button" className="btn" disabled={page + 1 >= data.totalPages} onClick={() => setPage(page + 1)}>Next</button>
              </span>
            )}
          </div>
        )}
      </section>

      <Modal open={adding} title="Add application" onClose={() => setAdding(false)}>
        {pendingDuplicate && addError?.code === 'DUPLICATE_APPLICATION' ? (
          <>
            <div className="modal-body">
              <Alert kind="warn">
                <div>
                  <strong>You already have this application.</strong>{' '}
                  It has the same {addError.existingApplicationId && (<Link to={`/applications/${addError.existingApplicationId}`} onClick={() => setAdding(false)}>job ID or link</Link>)}.
                  Save it again only if you're re-applying to the same job.
                </div>
              </Alert>
            </div>
            <div className="modal-foot">
              <button type="button" className="btn" onClick={() => { setPendingDuplicate(null); setAddError(null) }}>Back to form</button>
              <button type="button" className="btn btn-primary" disabled={create.isPending}
                onClick={() => create.mutate({ values: pendingDuplicate, allowDuplicate: true })}>Save as re-application</button>
            </div>
          </>
        ) : (
          <ApplicationForm initial={pendingDuplicate ?? emptyForm()} showStatus submitLabel="Save application" busy={create.isPending}
            error={addError} onCancel={() => setAdding(false)}
            onSubmit={(values) => { setAddError(null); create.mutate({ values, allowDuplicate: false }) }} />
        )}
      </Modal>
    </>
  )
}
