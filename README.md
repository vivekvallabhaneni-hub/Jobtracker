# Unified Job Application Tracker

Chrome extension + web dashboard that captures job applications as you submit them and keeps them in one place.
Connect Gmail and company replies (interview, assessment, offer, rejection) update your applications automatically.

## Repository layout

| Folder       | What it is                       | Stack                                                          |
| ------------ | -------------------------------- | -------------------------------------------------------------- |
| `backend-py/` | REST API                        | Python 3, FastAPI, SQLAlchemy, PostgreSQL (JWT auth)           |
| `frontend/`  | Web dashboard                    | React 19, TypeScript, Vite, React Router, TanStack Query, Axios |
| `extension/` | Chrome extension (capture)       | JavaScript, Chrome Manifest V3                                 |
| `docker-compose.yml` | Local PostgreSQL (+ optional Redis) | PostgreSQL 17, Redis 7                              |

## Prerequisites

- Python 3.12+
- Node.js 22+ and npm
- Docker Desktop (for PostgreSQL and the Mailpit dev inbox)
- Google Chrome

## Running locally

1. **Database:** `docker compose up -d`
2. **Backend** (applies database migrations on start) — http://localhost:8080
   ```powershell
   cd backend-py
   python -m venv .venv; .venv\Scripts\pip install -r requirements.txt   # first time only
   .venv\Scripts\python -m uvicorn app.main:app --port 8080 --reload
   ```
3. **Dashboard** — http://localhost:5173
   ```powershell
   cd frontend; npm install; npm run dev
   ```
4. **Extension**
   - `chrome://extensions` → enable **Developer mode** → **Load unpacked** → select `extension/`
   - It opens the dashboard sign-in page. Sign in (or sign up) there; the extension connects automatically.
   - After code changes to the extension, click the reload icon on its card in `chrome://extensions`.

## Tests

```powershell
cd backend-py; .venv\Scripts\python -m pytest -q   # uses a separate jobtracker_test database (see backend-py/README.md)
cd frontend; npm run build      # type-check + production build
```

## How it fits together

- **Auth:** email/password or Google (ID token verified server-side) → the API issues a JWT (HS256, 7 days).
  The dashboard keeps it in `localStorage` and hands it to the extension through `extension/src/content/bridge.js`,
  which only runs on the dashboard origin. Logging out of the dashboard signs the extension out too.
- **One account, always the same one:** the extension has no login of its own; it saves to whichever account is signed in
  on the dashboard in that browser. Switching account on the dashboard switches the extension (its previous account's
  recent list is cleared), logging out signs it out, other dashboard tabs follow the change, the popup shows
  "Saving to <email>", and the dashboard sidebar flags it (with a one-click fix) if the extension is ever on another account.
  Applications saved under one email are only visible when signed in with that email.
- **Dashboard opens after a capture:** after an automatic capture the dashboard opens in a new tab next to the job tab
  (`/?saved=<id>` shows a "Saved from the extension" banner and highlights the row). Switch it off with the checkbox in the popup.
- **Capture:** content scripts on supported sites (`extension/src/content/platforms/`) extract job details
  (schema.org JSON-LD first, then site selectors) and report:
  - `APPLY_STARTED` when you click Apply/Submit (remembers the job),
  - `SUBMIT_CANDIDATE` when a confirmation appears. *Strong* signals (LinkedIn "application was sent" dialog,
    Indeed post-apply page, Lever `/thanks`, Greenhouse/Workday/Ashby confirmations, Naukri "Applied" after clicking)
    save immediately; *weak* ones (generic "thank you for applying" text) only count after an Apply click.
    Just viewing a job never creates an application.
- **Sync:** the background worker posts to the API; failures are queued and retried every minute.
  Duplicates are detected by platform job ID or normalized URL (HTTP 409), and a job saved earlier as "Saved"
  is promoted to "Applied" when you submit it.
- **Fallback:** the popup can save any page manually (it injects a generic extractor on click).

Automatic capture works on **any website**:
- Dedicated adapters (most reliable): LinkedIn (Easy Apply + "Did you apply? Yes"), Naukri, Indeed (incl. Indeed Apply),
  Instahyre, Cutshort, and career pages on Greenhouse, Lever, Workday and Ashby.
- Everywhere else (`platforms/generic.js`): other boards (Glassdoor, Internshala, Foundit, Unstop, Hirist, iimjobs, Apna
  are recorded by name) and any company careers site (recorded as "Company site" + its hostname, e.g. `careers.acme.com`).
  The script stays idle unless the page looks like a job page (structured job data, a jobs/careers URL, a job board/ATS
  host, or a résumé upload field), and only saves after an Apply/Submit click **followed by** a confirmation message.
  If company or title can't be read, the application is held in the popup for you to confirm (badge shows a count).

**When the role or company can't be read, the job link is the anchor.** The application is still saved immediately
(placeholders "Role not detected" / a company guessed from the website, flagged `needsTitle` / `needsCompany`), and the
server then opens the link itself and reads the details (`backend-py/app/enrichment`): schema.org JobPosting data first,
then explicit "Role at Company" / "Company hiring Role" titles, then (company's own site only) the main heading and site
name. It never guesses from a bare page title. Sites that need a login (LinkedIn, for example) can't be read by a server,
so those stay flagged **Needs details** on the dashboard with *Open job page*, *Try reading it again* and *Fill in details*.
The saved URL and website are also what Gmail matching will use later.
Server-side fetching is locked down against SSRF: http(s) on standard ports only, every redirect hop re-checked, only public
IP addresses, 2 MB / 8 s limits (`app/enrichment/fetcher.py`). For a hardened deployment also run it behind an egress proxy that
blocks private ranges (DNS is resolved once for the check and again by the HTTP client).

Text-only confirmations ("Thank you for applying" in a plain paragraph) count only if the phrase **appears after** the
Apply click and the click happened in the same tab within 30 minutes; a job description that already says "thank you for
your interest" can't trigger a save.

Selectors for live sites change over time — when a site breaks, the manual Save button still works.

## API (all under `/api/v1`, JSON, bearer token except `/auth/*`)

| Method & path | Purpose |
| --- | --- |
| `POST /auth/signup`, `/auth/login`, `/auth/google` | Get a token |
| `POST /auth/forgot-password`, `/auth/reset-password` | Password reset (dev: link is printed in the backend log) |
| `GET/PATCH/DELETE /me`, `POST /me/password`, `GET /me/export` | Profile, password, account deletion, data export |
| `GET /applications?view=&q=&platform=&from=&to=&sort=&page=&size=` | Dashboard list |
| `GET /applications/summary` | Tab counts + stats |
| `GET /applications/lookup?platform=&externalJobId=&jobUrl=` | Duplicate check (extension) |
| `POST /applications[?allowDuplicate=true]` | Create (201), promote saved→applied (200), duplicate (409) |
| `GET/PATCH/DELETE /applications/{id}` | Detail with timeline, edit, delete |
| `PATCH /applications/{id}/status`, `POST /applications/{id}/events` | Status change / manual event (timeline) |
| `POST /applications/{id}/enrich` | Re-read company/role from the job link (outcome: `UPDATED`, `LOGIN_REQUIRED`, `FETCH_FAILED`, …) |
| `POST /applications/{id}/archive`, `/unarchive` | Archive |
| `GET /gmail/status`, `POST /gmail/connect`, `GET /gmail/callback` (public, signed state), `DELETE /gmail` | Connect / disconnect Gmail |
| `POST /gmail/sync` | Read new hiring mail now (also runs every 15 min) |
| `GET /gmail/emails?state=review\|all`, `POST /gmail/emails/{id}/confirm`, `/create`, `/dismiss` | Emails waiting for the user, settle them (or create an application from one) |

Errors are RFC 9457 problem JSON with a stable `code` (e.g. `DUPLICATE_APPLICATION`, `VALIDATION_FAILED`).

## Security

| Protection | How |
| --- | --- |
| **Email verification** | Sign-up creates an unconfirmed account and emails a one-time link (24 h, stored only as a hash). No sign-in until it's opened. Google sign-in counts as confirmed. |
| **No account enumeration** | Sign-up, "resend" and "forgot password" always answer the same way; an existing address is told by email instead. Unknown and real emails behave identically on login (same timing, same lockout). |
| **No pre-hijacking** | Signing up again with an unconfirmed address overwrites it, so nobody can pre-register someone else's email with a password they know. Linking Google to such an account clears that password. |
| **Passwords** | bcrypt; server-enforced policy: ≥ 10 characters, not a common password, not built from your name/email (the UI shows a live checklist). |
| **Brute-force limits** | 5 wrong passwords per email or 30 per address in 15 min locks login (HTTP 429 + Retry-After); email-sending endpoints are throttled per address. In memory (single instance); move to Redis for several instances. |
| **Revocable sessions** | Tokens carry a version. Changing/resetting the password, or **Settings → Log out of all devices**, cancels every token at once (all browsers and the extension). A "password changed" email is sent. |
| **Activity log** | Sign-ins, failed attempts, password changes, exports and more are recorded per account and shown in Settings → Recent security activity. |
| **Data isolation** | Every query is scoped to the signed-in user (tested: another user gets 404). |
| **Link safety** | Only http(s) job links are stored or clickable (blocks `javascript:` links); the server fetches job pages with SSRF protection. |
| **Headers** | CSP `default-src 'none'`, X-Frame-Options DENY, nosniff, no-referrer, Permissions-Policy, no-store; HSTS over HTTPS. |
| **Production guard** | With `APP_PROFILE=prod` the backend refuses to start while any development default (JWT secret, DB password, http URLs, wildcard CORS) is in place. |

**Dev inbox:** `docker compose up -d` also starts Mailpit; open http://localhost:8025 to read the verification and reset emails.

**Sending to real inboxes:** create a file named `.env` in the project folder (git-ignored; the backend reads it on start) and put your SMTP login in it, e.g. for Gmail (needs 2-Step Verification and an App Password):
```
MAIL_HOST=smtp.gmail.com
MAIL_PORT=587
MAIL_SMTP_AUTH=true
MAIL_STARTTLS=true
MAIL_USERNAME=you@gmail.com
MAIL_PASSWORD=<16-character app password>
MAIL_FROM=Job Tracker <you@gmail.com>
```
Restart the backend. For production use a transactional provider (Amazon SES, Brevo, SendGrid) with your own domain (SPF/DKIM). Links in the emails point to `FRONTEND_URL`, which must be the public https address of the dashboard for anyone other than you.

**Not done yet (needed before a real launch):**
- Serve everything over **HTTPS** (the dashboard and API) and put the dashboard behind a proper reverse proxy that sets a Content-Security-Policy for the web app.
- Real SMTP credentials and a sender domain with SPF/DKIM/DMARC, so emails reach inboxes.
- The session token lives in the browser's localStorage, so a cross-site-scripting bug would expose it. The app renders everything as text and avoids raw HTML, but for stronger protection move to a short-lived access token plus an httpOnly refresh cookie.
- Database: use a managed/encrypted Postgres with TLS and backups; keep `.env` out of git (it is ignored).
- Gmail: set a dedicated `GMAIL_ENCRYPTION_KEY` (the Google tokens are AES-256-GCM encrypted with it; production refuses to start without it) and an `https://` `GMAIL_REDIRECT_URI`. Going beyond Google's 100 test users needs Google's verification of the restricted `gmail.readonly` scope (and an annual security assessment).

## Gmail

Read-only (`gmail.readonly`): the app can't send, delete or change mail. It searches only for hiring-related mail
(no promotions/social/sent/spam), skips mail it has already seen, and processes the rest oldest first.

**What an email means.** `app/gmail/classifier.py` reads the wording and gives a status plus a confidence:
"regret to inform / not moving forward / other candidates" = Rejected, "pleased to offer / offer letter" = Offer,
"invite you for an interview" = Interview, "online assessment / HackerRank" = Assessment, "shortlisted / next round" = Shortlisted,
"thank you for applying / application received" = just a timeline note. Job-alert and promotional mail is ignored.

**Which application it belongs to.** Replies come from the *company's own domain* (`careers@happiestminds.com`), not from the job platform,
so `app/gmail/matcher.py` reads the company mainly from the sender's domain (also handles sub-domains, `.co.in`, and
initials such as `tcs.com` = Tata Consultancy Services), then the display name, subject and text. The role tells apart several
applications at one company; a job ID in the mail settles it. Mail from job boards (LinkedIn, Naukri, Indeed, ...) is ignored,
and hiring platforms / free mail (Greenhouse, Lever, Workday, Gmail, ...) don't name the employer, so for those the company must
appear in the display name or text.

**When it acts alone.** Only when the match is clear *and* the wording is clear (rejections need a higher bar). Statuses never go
backwards, never override an offer, a rejection or a withdrawal, and ignore emails older than a change you already made.
Everything else appears under **Emails -> Needs your check** with the candidate applications; you pick one or say it is not about your applications.
Known limit: a domain that merely *looks* like the company's can still match, which is why every change is a visible, reversible timeline entry.

**Privacy.** Only sender, subject and a 200-character snippet of job-related mail are kept; full bodies are read in memory and
dropped; mail that is not about a job keeps only its Gmail ID. Disconnecting revokes the token at Google and deletes the stored emails.

**Set it up (Google Cloud, once):**
1. console.cloud.google.com -> create a project -> *APIs & Services -> Library* -> enable **Gmail API**.
2. *OAuth consent screen*: User type **External**, add the scope `.../auth/gmail.readonly`, and while in *Testing* add your Google
   account under **Test users** (up to 100 users, no Google review needed).
3. *Credentials -> Create credentials -> OAuth client ID -> Web application*. Add the authorised redirect URI
   `http://localhost:8080/api/v1/gmail/callback` (production: your https backend URL).
4. Put these in `.env` and restart the backend (generate the key with `openssl rand -base64 32`):

```
GMAIL_CLIENT_ID=...apps.googleusercontent.com
GMAIL_CLIENT_SECRET=...
GMAIL_REDIRECT_URI=http://localhost:8080/api/v1/gmail/callback
GMAIL_ENCRYPTION_KEY=...
```
Then open **Settings -> Gmail -> Connect Gmail**. (`GMAIL_CLIENT_ID` falls back to `GOOGLE_CLIENT_ID` if you use the same Google client.)

## Live site (Vercel)

| Part | Address | Vercel project |
| --- | --- | --- |
| Dashboard | https://jobtracker-dashboard-sable.vercel.app | `jobtracker-dashboard` (`frontend/`, `frontend/vercel.json`) |
| API | https://jobtracker-api-gray.vercel.app | `jobtracker-api` (`backend-py/`, `backend-py/vercel.json`, entry `api/index.py`) |

Deploy: `cd frontend; vercel deploy --prod` and `cd backend-py; vercel deploy --prod`. Settings live in each project's
environment variables on Vercel (never in git). The API runs as serverless functions in Dublin (`dub1`, next to the
Supabase database), so: no in-process scheduler (`GMAIL_SCHEDULER_ENABLED=false`; Vercel Cron calls
`/api/v1/cron/gmail-sync` daily, protected by `CRON_SECRET`; **Sync now** works any time), job pages are read during the
request (`ENRICHMENT_ASYNC=false`), small database pools (`DB_POOL_SIZE=2`), and the login rate limits are per instance.
The extension points at the live addresses (`extension/src/config.js`, `extension/manifest.json`).

## Database

The app uses **Supabase** (hosted PostgreSQL), set in `.env` (`DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `DB_SSLMODE=require`;
see `.env.example`). Leave `DB_URL` empty to use the local Docker database instead. The backend connects to the database
directly; Supabase's web API and keys are not used, and migration V8 locks every table out of that API (row-level security on,
no rights for the `anon` / `authenticated` roles). Docker is still used for Mailpit (the dev inbox).

Schema is managed only by the SQL migrations in `backend-py/migrations` (applied on startup, tracked in `schema_migrations`).
Add a new `V{n}__description.sql` for every schema change and update `app/models.py` to match; never edit an applied migration.

## Configuration

See `.env.example`. Local defaults work out of the box. Before any real deployment: set `JWT_SECRET`,
`CORS_ALLOWED_ORIGINS` (published extension ID), the URLs in `extension/src/config.js` and `extension/manifest.json`,
and point the `MAIL_*` settings at a real email provider.
