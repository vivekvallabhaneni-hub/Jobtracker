// Mirrors the backend response shapes (backend-py/app/*/schemas.py).

export type Status =
  | 'SAVED' | 'APPLIED' | 'ASSESSMENT' | 'SHORTLISTED' | 'INTERVIEW'
  | 'OFFER' | 'REJECTED' | 'WITHDRAWN' | 'NO_RESPONSE'
export type Platform =
  | 'LINKEDIN' | 'NAUKRI' | 'INDEED' | 'WELLFOUND' | 'INSTAHYRE' | 'CUTSHORT'
  | 'GLASSDOOR' | 'INTERNSHALA' | 'FOUNDIT' | 'UNSTOP' | 'HIRIST' | 'IIMJOBS' | 'APNA'
  | 'CAREER_PAGE' | 'OTHER'
export type JobType = 'FULL_TIME' | 'PART_TIME' | 'INTERNSHIP' | 'CONTRACT'
export type CaptureSource = 'EXTENSION_AUTO' | 'EXTENSION_MANUAL' | 'MANUAL' | 'EMAIL'
export type EventSource = 'EXTENSION' | 'EMAIL' | 'USER' | 'SYSTEM'
export type EventType = 'SAVED' | 'APPLIED' | 'STATUS_CHANGED' | 'NOTE' | 'ARCHIVED' | 'UNARCHIVED' | 'EMAIL_RECEIVED' | 'DETAILS_UPDATED'
export type View = 'all' | 'applied' | 'assessment' | 'interview' | 'offer' | 'rejected' | 'archived'

export interface User {
  id: string
  name: string | null
  email: string
  profileImage: string | null
  hasPassword: boolean
  googleLinked: boolean
  emailVerified: boolean
  createdAt: string
}

export interface AuthResponse {
  token: string
  expiresAt: string
  user: User
}

export interface ApplicationSummary {
  id: string
  companyName: string
  jobTitle: string
  platform: Platform
  sourceSite: string | null
  location: string | null
  jobType: JobType | null
  status: Status
  applicationDate: string
  updatedAt: string
  captureSource: CaptureSource
  archived: boolean
  jobUrl: string | null
  latestEvent: { description: string | null; date: string } | null
  /** company and/or role are placeholders: saved from a job link that couldn't be read */
  needsDetails: boolean
}

export interface AppEvent {
  id: string
  type: EventType
  source: EventSource
  description: string | null
  fromStatus: Status | null
  toStatus: Status | null
  eventDate: string
  confidence: number | null
  createdAt: string
}

export interface ApplicationDetail {
  id: string
  companyName: string
  jobTitle: string
  platform: Platform
  sourceSite: string | null
  jobUrl: string | null
  location: string | null
  jobType: JobType | null
  jobDescription: string | null
  externalJobId: string | null
  applicationDate: string
  status: Status
  captureSource: CaptureSource
  notes: string | null
  archived: boolean
  createdAt: string
  updatedAt: string
  needsCompany: boolean
  needsTitle: boolean
  events: AppEvent[]
}

export type EnrichOutcome =
  | 'UPDATED' | 'NOTHING_FOUND' | 'LOGIN_REQUIRED' | 'BLOCKED' | 'FETCH_FAILED' | 'NOT_NEEDED' | 'TOO_MANY_ATTEMPTS'

export interface EnrichResponse {
  application: ApplicationDetail
  outcome: EnrichOutcome
}

export interface Page<T> {
  items: T[]
  page: number
  size: number
  totalItems: number
  totalPages: number
}

export interface Summary {
  views: Record<View, number>
  stats: {
    total: number
    appliedThisMonth: number
    interviewRatePercent: number
    reachedInterview: number
    awaitingResponse: number
    needsDetails: number
  }
  byPlatform: Partial<Record<Platform, number>>
}

export interface ApplicationInput {
  companyName: string
  jobTitle: string
  platform: Platform
  jobUrl?: string | null
  location?: string | null
  jobType?: JobType | null
  jobDescription?: string | null
  externalJobId?: string | null
  applicationDate?: string | null
  status?: Status
  notes?: string | null
}

export interface SecurityEvent {
  id: string
  type: string
  ip: string | null
  device: string | null
  at: string
}

/** Problem JSON returned by the API for every error. */
export interface ApiProblem {
  status: number
  detail?: string
  code?: string
  errors?: Record<string, string>
  retryAfterSeconds?: number
  existingApplicationId?: string
}

// ---- Gmail (com.jobtracker.gmail)
export interface GmailStatus {
  configured: boolean
  connected: boolean
  state: 'NONE' | 'ACTIVE' | 'EXPIRED'
  email: string | null
  lastSyncedAt: string | null
  needsReview: number
}

export interface GmailSyncSummary {
  checked: number
  created: number
  updated: number
  needsReview: number
  ignored: number
  failed: number
  moreToCome: boolean
}

export interface EmailCandidate {
  applicationId: string
  companyName: string
  jobTitle: string
  status: Status
  score: number
}

export interface EmailItem {
  id: string
  senderName: string | null
  sender: string | null
  senderDomain: string | null
  subject: string | null
  snippet: string | null
  receivedAt: string | null
  classification: string | null
  suggestedStatus: Status | null
  confidence: number | null
  reason: string | null
  state: 'MATCHED' | 'NEEDS_REVIEW' | 'IGNORED'
  application: { id: string; companyName: string; jobTitle: string; status: Status } | null
  candidates: EmailCandidate[]
  /** Opens this exact email in the user's Gmail. */
  gmailUrl: string | null
  /** For emails waiting for review: what the email seems to say, to pre-fill "create an application". */
  suggestion: { companyName: string | null; jobTitle: string | null; platform: Platform } | null
}
