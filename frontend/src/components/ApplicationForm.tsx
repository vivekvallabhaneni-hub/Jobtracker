import { useState, type FormEvent } from 'react'
import { JOB_TYPE, JOB_TYPES, PLATFORM, PLATFORMS, STATUS, STATUSES, toLocalInput } from '../lib/format'
import type { ApiProblem, ApplicationInput, JobType, Platform, Status } from '../lib/types'
import { Alert } from './ui'

export interface FormValues {
  companyName: string
  jobTitle: string
  platform: Platform
  jobUrl: string
  location: string
  jobType: JobType | ''
  externalJobId: string
  applicationDate: string
  status: Status
  jobDescription: string
  notes: string
}

export const emptyForm = (): FormValues => ({
  companyName: '', jobTitle: '', platform: 'LINKEDIN', jobUrl: '', location: '', jobType: '',
  externalJobId: '', applicationDate: toLocalInput(new Date().toISOString()), status: 'APPLIED', jobDescription: '', notes: '',
})

export function toInput(v: FormValues): ApplicationInput {
  return {
    companyName: v.companyName.trim(),
    jobTitle: v.jobTitle.trim(),
    platform: v.platform,
    jobUrl: v.jobUrl.trim() || null,
    location: v.location.trim() || null,
    jobType: v.jobType || null,
    externalJobId: v.externalJobId.trim() || null,
    applicationDate: v.applicationDate ? new Date(v.applicationDate).toISOString() : null,
    status: v.status,
    jobDescription: v.jobDescription.trim() || null,
    notes: v.notes.trim() || null,
  }
}

interface Props {
  initial: FormValues
  /** status is only chosen when adding; on edit it's changed from the header control */
  showStatus?: boolean
  submitLabel: string
  busy: boolean
  error: ApiProblem | null
  onSubmit: (v: FormValues) => void
  onCancel: () => void
}

export default function ApplicationForm({ initial, showStatus, submitLabel, busy, error, onSubmit, onCancel }: Props) {
  const [v, setV] = useState(initial)
  const set = <K extends keyof FormValues>(k: K) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setV({ ...v, [k]: e.target.value })
  const fieldErr = (k: string) => error?.errors?.[k] && <span className="field-error">{error.errors[k]}</span>

  const submit = (e: FormEvent) => { e.preventDefault(); onSubmit(v) }

  return (
    <form onSubmit={submit}>
      <div className="modal-body">
        {error && error.code !== 'VALIDATION_FAILED' && <Alert kind="error">{error.detail}</Alert>}
        <div className="form-grid">
          <label className="field">Company *
            <input className="input" required maxLength={255} value={v.companyName} onChange={set('companyName')} autoFocus />
            {fieldErr('companyName')}
          </label>
          <label className="field">Job title *
            <input className="input" required maxLength={255} value={v.jobTitle} onChange={set('jobTitle')} />
            {fieldErr('jobTitle')}
          </label>
          <label className="field">Platform *
            <select className="select" value={v.platform} onChange={set('platform')}>
              {(PLATFORMS.includes(v.platform) ? PLATFORMS : [...PLATFORMS, v.platform]).map((p) => <option key={p} value={p}>{PLATFORM[p]}</option>)}
            </select>
          </label>
          <label className="field">Applied on
            <input className="input" type="datetime-local" value={v.applicationDate} onChange={set('applicationDate')} />
          </label>
          <label className="field">Location
            <input className="input" maxLength={255} value={v.location} onChange={set('location')} placeholder="e.g. Bengaluru or Remote" />
          </label>
          <label className="field">Job type
            <select className="select" value={v.jobType} onChange={set('jobType')}>
              <option value="">Not specified</option>
              {JOB_TYPES.map((t) => <option key={t} value={t}>{JOB_TYPE[t]}</option>)}
            </select>
          </label>
          {showStatus && (
            <label className="field">Status
              <select className="select" value={v.status} onChange={set('status')}>
                {STATUSES.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
              </select>
            </label>
          )}
          <label className="field">Job ID / requisition
            <input className="input" maxLength={255} value={v.externalJobId} onChange={set('externalJobId')} />
          </label>
          <label className="field span-2">Job posting URL
            <input className="input" type="url" maxLength={2048} value={v.jobUrl} onChange={set('jobUrl')} placeholder="https://…" />
            {fieldErr('jobUrl')}
          </label>
          <label className="field span-2">Job description
            <textarea className="textarea" value={v.jobDescription} onChange={set('jobDescription')} />
          </label>
          <label className="field span-2">Notes
            <textarea className="textarea" maxLength={10000} value={v.notes} onChange={set('notes')} />
          </label>
        </div>
      </div>
      <div className="modal-foot">
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : submitLabel}</button>
      </div>
    </form>
  )
}
