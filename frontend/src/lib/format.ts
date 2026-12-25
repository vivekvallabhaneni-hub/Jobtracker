import type { CaptureSource, EventSource, JobType, Platform, Status, View } from './types'

export const STATUS: Record<Status, { label: string; bg: string; fg: string; dot: string }> = {
  SAVED: { label: 'Saved', bg: '#F2F4F7', fg: '#344054', dot: '#667085' },
  APPLIED: { label: 'Applied', bg: '#E8EEFF', fg: '#2639A6', dot: '#3E5BDB' },
  ASSESSMENT: { label: 'Assessment', bg: '#FEF0C7', fg: '#93370D', dot: '#DC6803' },
  SHORTLISTED: { label: 'Shortlisted', bg: '#CCFBEF', fg: '#125D56', dot: '#15B79E' },
  INTERVIEW: { label: 'Interview', bg: '#EFE8FF', fg: '#5925DC', dot: '#7A5AF8' },
  OFFER: { label: 'Offer', bg: '#DCFAE6', fg: '#085D3A', dot: '#17B26A' },
  REJECTED: { label: 'Rejected', bg: '#FEE4E2', fg: '#912018', dot: '#F04438' },
  WITHDRAWN: { label: 'Withdrawn', bg: '#EAECF0', fg: '#344054', dot: '#475467' },
  NO_RESPONSE: { label: 'No response', bg: '#F5F5F4', fg: '#57534E', dot: '#A8A29E' },
}
export const STATUSES = Object.keys(STATUS) as Status[]

export const PLATFORM: Record<Platform, string> = {
  LINKEDIN: 'LinkedIn',
  NAUKRI: 'Naukri',
  INDEED: 'Indeed',
  WELLFOUND: 'Wellfound',
  INSTAHYRE: 'Instahyre',
  CUTSHORT: 'Cutshort',
  GLASSDOOR: 'Glassdoor',
  INTERNSHALA: 'Internshala',
  FOUNDIT: 'Foundit',
  UNSTOP: 'Unstop',
  HIRIST: 'Hirist',
  IIMJOBS: 'iimjobs',
  APNA: 'Apna',
  CAREER_PAGE: 'Company site',
  OTHER: 'Other',
}
/** Platforms offered in the dropdowns. Applications from other sites still show their own name. */
export const PLATFORMS: Platform[] = ['LINKEDIN', 'NAUKRI', 'INDEED', 'CAREER_PAGE']

/** Where the user applied: the board's name, or the actual website for company career pages. */
export const whereApplied = (a: { platform: Platform; sourceSite: string | null }) =>
  (a.platform === 'CAREER_PAGE' || a.platform === 'OTHER') && a.sourceSite ? a.sourceSite : PLATFORM[a.platform]

export const JOB_TYPE: Record<JobType, string> = {
  FULL_TIME: 'Full-time',
  PART_TIME: 'Part-time',
  INTERNSHIP: 'Internship',
  CONTRACT: 'Contract',
}
export const JOB_TYPES = Object.keys(JOB_TYPE) as JobType[]

export const VIEWS: { id: View; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'applied', label: 'Applied' },
  { id: 'assessment', label: 'Assessments' },
  { id: 'interview', label: 'Interviews' },
  { id: 'offer', label: 'Offers' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'archived', label: 'Archived' },
]

export const CAPTURE: Record<CaptureSource, string> = {
  EXTENSION_AUTO: 'Auto · Extension',
  EXTENSION_MANUAL: 'Saved from extension',
  MANUAL: 'Added manually',
  EMAIL: 'Auto · Gmail',
}

/** Only web links may become clickable (never javascript: or data: URLs, even if one got into the data). */
export const safeHref = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : undefined)

export const isAutoSource = (s: EventSource) => s !== 'USER'

export const EVENT_SOURCE: Record<EventSource, string> = {
  EXTENSION: 'Extension',
  EMAIL: 'Gmail',
  USER: 'You',
  SYSTEM: 'System',
}

const dateFmt = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
const dateTimeFmt = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })
const shortFmt = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })

export const fmtDate = (iso: string) => dateFmt.format(new Date(iso))
export const fmtDateTime = (iso: string) => dateTimeFmt.format(new Date(iso))
export const fmtShort = (iso: string) => shortFmt.format(new Date(iso))

/** "2026-11-09T10:42" for <input type="datetime-local"> in the user's timezone. */
export const toLocalInput = (iso: string) => {
  const d = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** Stable pastel tile colors for company initials. */
const TILES = [
  ['#E8EEFF', '#2639A6'], ['#E0F2FE', '#0B4A6F'], ['#F4EBFF', '#53389E'], ['#FFEDD5', '#9A3412'],
  ['#DCFAE6', '#085D3A'], ['#FEE4E2', '#912018'], ['#FEF0C7', '#93370D'], ['#CCFBEF', '#125D56'],
]
export const tileColors = (name: string) => {
  let h = 0
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  const [bg, fg] = TILES[h % TILES.length]
  return { background: bg, color: fg }
}
