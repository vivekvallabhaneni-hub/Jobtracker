# Chrome Web Store listing: Job Tracker 1.0.0

Copy-paste text for the Chrome Web Store Developer Dashboard (https://chrome.google.com/webstore/devconsole).
Upload `job-tracker-1.0.0.zip` (built from this folder: manifest.json, icons/, src/).

## Store listing tab

**Name:** Job Tracker

**Summary** (132 characters max):
> Automatically saves the jobs you apply to on LinkedIn, Naukri, Indeed and company career sites into one tracking dashboard.

**Category:** Productivity → Tools (or "Workflow & Planning")
**Language:** English

**Description:**
```
Job Tracker keeps every job application in one place, without spreadsheets.

When you submit an application, the extension notices the confirmation and saves the job to your Job Tracker dashboard: company, role, location, job link and date. It works with:
• LinkedIn (Easy Apply), Naukri, Indeed (incl. Indeed Apply), Instahyre and Cutshort
• Company career sites on Greenhouse, Lever, Workday and Ashby
• Most other company careers pages and job boards

Just viewing a job never saves anything: an application is recorded only after you click Apply or Submit and a confirmation appears. If the extension can't read a page, save it with one click from the popup.

In the dashboard you can:
• See all applications with their status (Applied, Assessment, Interview, Offer, Rejected)
• Add notes and keep a timeline for each application
• Optionally connect Gmail (read-only) so replies from companies update the status automatically

Privacy: the extension only sends the details of jobs you applied to, only to your own Job Tracker account. It does not record browsing history, form answers, passwords or résumés. No ads, no selling of data.

Sign in at https://jobtracker-dashboard-sable.vercel.app. The extension connects to the account signed in there.
```

**Screenshots:** 1–5 images, 1280×800 (or 640×400), PNG or JPEG. Suggested:
1. The dashboard list of applications
2. The "Saved to Job Tracker" toast on a job site after applying
3. The extension popup
4. An application's detail page with its timeline
5. The Emails page (Gmail updates)

**Small promo tile (optional):** 440×280.

## Privacy practices tab

**Single purpose:**
> Record the job applications the user submits on job sites and show them in the user's Job Tracker dashboard.

**Permission justifications:**

| Permission | Justification to paste |
| --- | --- |
| `storage` | Keeps the user's sign-in token, a short list of recently saved applications and any saves waiting to be retried (when offline) in local extension storage. |
| `activeTab` | When the user clicks "Save this page" in the popup, the extension reads the job details from the tab the user is looking at. |
| `scripting` | Used together with activeTab: on the user's click in the popup, injects the job-details reader into the current tab on sites without a built-in adapter, to save that job manually. |
| `alarms` | Retries saving an application once a minute if the first attempt failed (for example while offline), so no application is lost. |
| `tabs` | Opens the dashboard in a tab next to the job tab after an application is saved, and links an application started in one tab (e.g. a LinkedIn job) with the confirmation that appears in the company tab it opened. |
| Host permission `https://jobtracker-api-gray.vercel.app/*` | The Job Tracker server, where the user's applications are saved. |
| Content scripts on all sites (`http://*/*`, `https://*/*`) | Company career pages are on thousands of different domains, so the capture script must be able to run on any site. It stays idle unless the page is a job page (structured job data, a jobs/careers address, a job board or ATS host, or a résumé upload field) and only sends anything after the user clicks Apply/Submit and a confirmation appears. |

**Remote code:** No, I am not using remote code. (All JavaScript is in the package; the extension only exchanges JSON data with the Job Tracker server.)

**Data usage:** tick what the extension handles:
- [x] Personally identifiable information (the signed-in user's name and email, shown in the popup)
- [x] Authentication information (the sign-in token in local storage)
- [x] Website content (job title, company, location and job link of jobs the user applied to)
- [ ] Health, financial, personal communications, location, web history, user activity: **not** collected

Then tick all three certifications:
- I do not sell or transfer user data to third parties, outside of the approved use cases
- I do not use or transfer user data for purposes that are unrelated to my item's single purpose
- I do not use or transfer user data to determine creditworthiness or for lending purposes

**Privacy policy URL:** https://jobtracker-dashboard-sable.vercel.app/privacy

## Distribution tab

**Visibility:** Unlisted (only people with the link can find and install it)
**Regions:** All regions

## After it is published

The Store gives the extension a new ID. Nothing on the server depends on it. Every update: raise `"version"` in
manifest.json, rebuild the zip, then *Package → Upload new package* in the developer dashboard.
