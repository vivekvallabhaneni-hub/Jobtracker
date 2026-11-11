// Naukri. Job pages are /job-listings-<slug>-<numericId>. Class names are hashed (styles_xxx__AbC12),
// so selectors match on stable fragments with [class*="..."].
//
// How applying works on Naukri (seen on the real site): click Apply -> a side panel asks the recruiter's questions
// -> Save -> Naukri moves to a NEW page titled "Apply Confirmation" that says: Applied to "<Role>".
// That page is the signal. It is a fresh document, so it must be recognised on its own (not by remembering the click).
(() => {
  const JT = window.JobTracker;
  const jobId = () => location.pathname.match(/job-listings-.*-(\d{6,})/)?.[1] || null;
  let applyClicked = false;

  // The Applied to "<Role>" message. On the real site long roles are cut off ("... | Be...") and the closing quote is
  // missing, so there are two patterns: with both quotes, or just the rest of the line.
  const APPLIED_TO_QUOTED = /Applied to\s*["“](.+?)["”]/i;
  const APPLIED_TO_OPEN = /Applied to\s*["“]?([^\n\r]+)/i;
  const INTERVIEW_PREP_FOR = /interview preparation for\s+(.+?)\s*(?:\n|$)/i;

  const roleFrom = (text) => {
    const quoted = APPLIED_TO_QUOTED.exec(text);
    if (quoted) return quoted[1].trim() || null;
    const open = APPLIED_TO_OPEN.exec(text);
    if (!open) return null;
    return open[1].replace(/\s*Send Me Jobs Like This.*$/i, '').replace(/["”]+\s*$/, '').trim() || null;
  };

  /** The job ID in the confirmation address: /myapply/saveApply?strJobsarr=[311026015670]&... (one job only). */
  const confirmationJobId = () => {
    try {
      const ids = (new URL(location.href).searchParams.get('strJobsarr') || '').match(/\d{6,}/g) || [];
      return ids.length === 1 ? ids[0] : null;
    } catch { return null; }
  };

  /** Role/company when this is Naukri's confirmation page, otherwise null. */
  const confirmation = () => {
    const text = document.body?.innerText || '';
    const role = roleFrom(text);
    const byTitle = /apply confirmation/i.test(document.title);
    const byUrl = /\/myapply\/saveapply/i.test(location.pathname);
    // The words Applied to "..." also appear on the homepage / "applied jobs" widgets, so the page itself must say it is the confirmation.
    if (!byTitle && !byUrl) return null;
    return {
      role,
      company: INTERVIEW_PREP_FOR.exec(text)?.[1]?.trim() || null,
    };
  };

  const adapter = {
    platform: 'NAUKRI',
    isJobPage: () => !!jobId(),
    jobKey: () => (jobId() ? `naukri:${jobId()}`
      : confirmationJobId() ? `naukri:${confirmationJobId()}`
        : (confirmation()?.role ? `naukri:applied:${confirmation().role}` : null)),
    applySelectors: ['#apply-button', 'button[class*="apply-button"]'],
    // On the confirmation page the generic page-title fallbacks would give "Apply Confirmation" as the job.
    get skipGeneric() { return !!confirmation(); },

    extract() {
      const c = confirmation();
      if (c) {
        // The confirmation's role can be cut short ("... | Be..."), so when the job page was seen first its full details win
        // (the background merges them); these values are the fallback, e.g. when you applied straight from a list.
        return { jobTitle: c.role, companyName: c.company, externalJobId: confirmationJobId(), jobUrl: location.href };
      }
      return {
        externalJobId: jobId(),
        jobUrl: location.origin + location.pathname,
        jobTitle: JT.text(['[class*="jd-header-title"]', 'h1']),
        companyName: JT.text(['[class*="jd-header-comp-name"] a', '[class*="jd-header-comp-name"]']),
        location: JT.text(['[class*="jhc__location"] a', '[class*="jhc__location"]', '[class*="location"] a']),
        jobType: JT.jobType(JT.text(['[class*="other-details"]', '[class*="details"]'])),
        jobDescription: JT.longText(['[class*="job-desc-container"]', '[class*="dang-inner-html"]', 'section[class*="job-desc"]']),
      };
    },

    strongSuccess() {
      if (confirmation()) return true; // the "Apply Confirmation" page
      // One-click apply stays on the job page: the Apply button turns into "Applied".
      if (!applyClicked) return false;
      const btn = document.querySelector('#apply-button, button[class*="apply-button"], [class*="already-applied"]');
      const appliedNow = btn && /^applied$/i.test(btn.innerText.trim());
      return !!appliedNow || JT.matchesSuccessText([/successfully applied/i, /application (sent|submitted)/i]);
    },
    weakSuccess: () => false,
  };

  document.addEventListener('click', (e) => {
    if (e.target instanceof Element && e.target.closest('#apply-button, button[class*="apply-button"]')) applyClicked = true;
  }, true);

  // 2) The job's own page says "Applied": proof the application went through (one-click apply, or coming back later).
  //    Only counts if the user clicked Apply on this job (the background checks).
  const appliedButton = () => {
    const btn = document.querySelector('#apply-button, button[class*="apply-button"], [class*="already-applied"], [class*="applied-job"]');
    return !!btn && /^applied$/i.test((btn.innerText || '').trim());
  };
  let appliedSent = false;
  const watchAppliedState = () => {
    if (appliedSent || !jobId() || !appliedButton()) return;
    appliedSent = true;
    JT.send({ type: 'SUBMIT_CANDIDATE', strength: 'strong', requireStart: true, payload: { ...JT.merge(adapter.extract(), JT.genericExtract()), platform: 'NAUKRI' } });
  };
  new MutationObserver(watchAppliedState).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  setTimeout(watchAppliedState, 1500);

  // 3) Leave a note in the popup's activity list when this looks like a confirmation page, so a miss can be diagnosed.
  setTimeout(() => {
    const looksLikeConfirmation = /confirm|applied|thank/i.test(document.title) || /Applied to\s*["“]/i.test(document.body?.innerText || '');
    if (looksLikeConfirmation) {
      JT.send({ type: 'DIAG', event: 'Naukri confirmation page seen',
        detail: `title "${document.title.slice(0, 50)}" · recognised: ${!!confirmation()} · role: ${confirmation()?.role || 'not read'}` });
    }
  }, 2000);

  JT.start(adapter);
})();
