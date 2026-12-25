// Indeed: the job is on <country>.indeed.com/viewjob?jk=<id> (or ?vjk=<id> in search), but "Indeed Apply" runs on
// smartapply.indeed.com, which has no job details. The Apply click (STARTED) carries the job; the background merges it
// into the confirmation that smartapply reports.
(() => {
  const JT = window.JobTracker;
  const onSmartApply = location.hostname.startsWith('smartapply.');
  const jobKeyParam = () => {
    const p = new URLSearchParams(location.search);
    return p.get('jk') || p.get('vjk') || null;
  };

  // smartapply shows a job card next to the questions ("Associate Product Manager" / "Apna - Bengaluru, Karnataka"),
  // but not on the review and "submitted" pages. Read it whenever it is visible and remember it for the rest of the flow.
  const STORE = 'jt.indeedApplyJob';
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const splitCompany = (line) => {
    const i = line.indexOf(' - ');
    return i > 0 ? { companyName: clean(line.slice(0, i)), location: clean(line.slice(i + 3)) || null } : { companyName: clean(line), location: null };
  };
  const readCard = () => {
    // Known header markup first, then the card around the "View full job description" button.
    const title = JT.text(['.ia-JobHeader-title', '[data-testid="jobsearch-JobInfoHeader-title"]', '[class*="JobHeader-title"]']);
    const sub = JT.text(['.ia-JobHeader-subtitle', '[class*="JobHeader-subtitle"]', '[class*="JobHeader-companyName"]']);
    if (title && sub) return { jobTitle: clean(title), ...splitCompany(sub) };
    const btn = [...document.querySelectorAll('button, a, [role="button"]')].find((b) => /view (the )?full job description/i.test(b.innerText || ''));
    for (let el = btn?.parentElement, depth = 0; el && depth < 8; el = el.parentElement, depth++) {
      const lines = (el.innerText || '').split('\n').map(clean).filter(Boolean);
      const i = lines.slice(0, 4).findIndex((l, k) => k > 0 && / - /.test(l) && l.length < 120);
      if (i > 0 && lines[i - 1].length < 120) return { jobTitle: lines[i - 1], ...splitCompany(lines[i]) };
    }
    return null;
  };
  const applyJob = () => {
    let job = null;
    try { job = readCard(); } catch { job = null; }
    try {
      if (job?.jobTitle && job?.companyName) sessionStorage.setItem(STORE, JSON.stringify(job));
      else job = JSON.parse(sessionStorage.getItem(STORE) || 'null');
    } catch { /* storage blocked: use what is on screen */ }
    return job;
  };

  const adapter = {
    platform: 'INDEED',
    skipGeneric: onSmartApply, // the apply flow's page title isn't the job
    isJobPage: () => !onSmartApply && !!jobKeyParam(),
    jobKey: () => (jobKeyParam() ? `indeed:${jobKeyParam()}` : location.pathname),
    applySelectors: ['#indeedApplyButton', 'button[id*="indeedApplyButton"]', '#applyButtonLinkContainer a', '.jobsearch-IndeedApplyButton-newDesign'],

    extract() {
      if (onSmartApply) {
        // The apply flow's own job card names the job you are actually applying to, so it beats the job page's reading.
        const job = applyJob();
        return job ? { ...job, authoritative: true } : {};
      }
      const jk = jobKeyParam();
      return {
        externalJobId: jk,
        jobUrl: jk ? `${location.origin}/viewjob?jk=${jk}` : location.href,
        jobTitle: JT.text(['h1[data-testid="jobsearch-JobInfoHeader-title"]', '.jobsearch-JobInfoHeader-title', 'h2[data-testid="jobsearch-JobInfoHeader-title"]'])
          ?.replace(/\s*-\s*job post$/i, '') || null,
        companyName: JT.text(['[data-testid="inlineHeader-companyName"] a', '[data-testid="inlineHeader-companyName"]', '[data-company-name]']),
        location: JT.text(['[data-testid="inlineHeader-companyLocation"]', '[data-testid="job-location"]', '#jobLocationText']),
        jobType: JT.jobType(JT.text(['#salaryInfoAndJobType', '[data-testid="jobsearch-OtherJobDetailsContainer"]'])),
        jobDescription: JT.longText(['#jobDescriptionText']),
      };
    },

    // smartapply's last step is /post-apply ("Your application has been submitted").
    // The flow can also run on other Indeed hosts (apply.indeed.com, <country>.indeed.com/...), so don't depend on the hostname:
    // the address or the heading "Your application has been submitted" is enough, as long as this isn't a job posting.
    strongSuccess: () =>
      !jobKeyParam() && (/post-?apply|application-?submitted|applied-?success/i.test(location.pathname)
        || JT.matchesSuccessText([/your application (has been|was) submitted/i, /application submitted/i])),
    weakSuccess: () => false,
  };

  JT.start(adapter);
  // Remember the card while the question steps show it (the review and "submitted" steps don't).
  if (onSmartApply) {
    applyJob();
    let n = 0;
    const t = setInterval(() => { applyJob(); if (++n > 400) clearInterval(t); }, 1500);
  }
})();
