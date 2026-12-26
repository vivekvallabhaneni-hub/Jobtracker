import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { BrandMark } from '../components/ui'

/** Public privacy policy (linked from the Chrome Web Store listing and the sign-in pages). No login needed. */

const CONTACT = 'vivekvallabhaneni0@gmail.com'
const UPDATED = '26 December 2026'

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <h2 style={{ fontSize: 18, margin: 0 }}>{title}</h2>
      {children}
    </section>
  )
}

export default function PrivacyPage() {
  return (
    <div className="auth-wrap" style={{ alignItems: 'flex-start' }}>
      <article className="card" style={{ width: '100%', maxWidth: 760, padding: 32, display: 'flex', flexDirection: 'column', gap: 22, lineHeight: 1.6 }}>
        <div className="brand" style={{ padding: 0 }}><BrandMark />Job Tracker</div>
        <div>
          <h1 style={{ fontSize: 26, margin: 0 }}>Privacy policy</h1>
          <p className="muted" style={{ margin: '6px 0 0' }}>Last updated: {UPDATED}</p>
        </div>

        <p style={{ margin: 0 }}>
          Job Tracker is a personal tool that records the job applications you submit and keeps them in one dashboard.
          It is made up of the Job Tracker website, its Chrome extension and, if you choose to connect it, read-only
          access to your Gmail. This page explains what data it handles and why. We do not sell your data, show ads or
          share your data with anyone for their own purposes.
        </p>

        <Section title="What we collect">
          <ul style={{ margin: 0, paddingLeft: 20 }}>
            <li><strong>Your account:</strong> name, email address and your password, which is stored only as a one-way
              bcrypt hash (nobody, including us, can read it back).</li>
            <li><strong>Applications you save:</strong> company, job title, platform (for example LinkedIn or a company
              careers site), location, job link, job ID, status, dates, your notes and the timeline of changes.</li>
            <li><strong>Security records:</strong> sign-ins, failed sign-in attempts, password changes and similar
              events, with the IP address and browser they came from, so you can review them in Settings and so we can
              block password-guessing.</li>
            <li><strong>Gmail (only if you connect it):</strong> for job-related emails we keep the sender, subject, date
              and a short snippet of up to 200 characters, plus how the email was matched to an application. Full email
              bodies are read in memory to classify the email and are never stored. Emails that are not about a job keep
              only their Gmail message ID, so they are not read twice. The Google access tokens are stored encrypted
              (AES-256-GCM).</li>
          </ul>
        </Section>

        <Section title="What the Chrome extension does">
          <ul style={{ margin: 0, paddingLeft: 20 }}>
            <li>On job pages it reads the job details shown on the page (title, company, location, job link) and watches
              for an application confirmation after you click Apply or Submit. Only then does it send that one job's
              details to your Job Tracker account. Just viewing a job saves nothing.</li>
            <li>It does not record your browsing history, keystrokes, form answers, passwords, résumé contents or any
              page that is not a job application.</li>
            <li>It keeps your sign-in token, a short list of recent captures and any saves waiting to be retried in
              Chrome's local extension storage on your computer.</li>
            <li>It only talks to the Job Tracker servers. It signs in through the Job Tracker website, so it never sees
              your password.</li>
          </ul>
        </Section>

        <Section title="How we use it">
          <p style={{ margin: 0 }}>
            Only to provide the service to you: show and organise your applications, update their status from hiring
            emails, fill in missing job details (our server opens the saved job link and reads the public job posting),
            send you account emails (verification, password reset, security notices) and keep your account secure.
          </p>
        </Section>

        <Section title="Google user data (Gmail)">
          <p style={{ margin: 0 }}>
            Gmail access is optional and read-only (<code>gmail.readonly</code>): Job Tracker cannot send, delete or
            change your email. It searches only for hiring-related messages. Job Tracker's use and transfer of
            information received from Google APIs adheres to
            the <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">Google
            API Services User Data Policy</a>, including the Limited Use requirements. Gmail data is used only to show
            and update your own job applications; it is not used for advertising, not sold, not used to train AI or
            machine-learning models, and not read by people except when you ask us to help with your account, for
            security, or when the law requires it.
          </p>
        </Section>

        <Section title="Where it is stored and who processes it">
          <p style={{ margin: 0 }}>
            Data is stored in a PostgreSQL database run by Supabase (European Union region). The website and server run
            on Vercel. Account emails are sent through Google's Gmail service. These providers process data only to run
            the service for us. All traffic is encrypted (HTTPS/TLS).
          </p>
        </Section>

        <Section title="Your choices and deleting your data">
          <ul style={{ margin: 0, paddingLeft: 20 }}>
            <li><strong>Download</strong> all your data from Settings (data export).</li>
            <li><strong>Disconnect Gmail</strong> in Settings at any time: the Google access is revoked and the stored
              email records are deleted. You can also remove access at myaccount.google.com/permissions.</li>
            <li><strong>Delete your account</strong> in Settings: your account and all its applications, emails and
              records are deleted.</li>
            <li><strong>Remove the extension</strong> from Chrome to delete what it keeps on your computer.</li>
          </ul>
        </Section>

        <Section title="Children">
          <p style={{ margin: 0 }}>Job Tracker is not meant for children under 16 and does not knowingly collect their data.</p>
        </Section>

        <Section title="Changes and contact">
          <p style={{ margin: 0 }}>
            If this policy changes, the new version will be posted on this page with a new date. Questions or requests
            about your data: <a href={`mailto:${CONTACT}`}>{CONTACT}</a>.
          </p>
        </Section>

        <p className="muted" style={{ margin: 0 }}><Link to="/login">Back to Job Tracker</Link></p>
      </article>
    </div>
  )
}
