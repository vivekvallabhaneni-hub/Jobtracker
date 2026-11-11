// LinkedIn: jobs live at /jobs/view/<id> or in the search split view (?currentJobId=<id>). The site is an SPA,
// so the script runs on all of linkedin.com and only acts on job pages.
//
// How applying works (seen on the real site):
//  * Easy Apply: click "Easy Apply" -> a multi-step dialog -> "Submit application" -> a dialog "Application sent /
//    Your application was sent to <Company>". LinkedIn draws those dialogs inside a shadow root (#interop-outlet),
//    which ordinary document queries cannot see, so everything here uses JT.deepAll / JT.clicked.
//  * "Apply" (company site): opens the employer's site; back on LinkedIn it asks "Did you apply?" -> Yes.
// NOTE: LinkedIn changes its markup often (and newer pages use obfuscated class names), so selectors are lists tried in
// order, then fall back to links / the page title. Every step leaves a line in the popup's activity list.
(() => {
  const JT = window.JobTracker;

  const jobId = () =>
    location.pathname.match(/\/jobs\/view\/(\d+)/)?.[1] || new URLSearchParams(location.search).get('currentJobId');

  const panel = () =>
    document.querySelector('.jobs-search__job-details--container, .jobs-details, .job-view-layout, main') || document;

  const clean = (s) => s?.replace(/\s+(with verification|verified job)\s*$/i, '').replace(/\s*\((verified job)\)\s*$/i, '').replace(/\s+/g, ' ').trim() || null;

  /** Title from the link to this very job (list card or top card): works when class names are obfuscated. */
  const titleFromLink = (id) => {
    for (const a of document.querySelectorAll(`a[href*="/jobs/view/${id}"]`)) {
      const t = clean(a.innerText?.split('\n').map((x) => x.trim()).find(Boolean)) || clean(a.getAttribute('aria-label'));
      if (t && t.length < 150) return t;
    }
    return null;
  };

  /** "Software Engineer | Acme | LinkedIn" (job page tab title) -> [title, company]. */
  const fromTabTitle = () => {
    if (!/\/jobs\/view\//.test(location.pathname)) return [null, null];
    const m = document.title.replace(/^\(\d+\)\s*/, '').match(/^(.+?)\s*\|\s*(.+?)\s*\|\s*LinkedIn\s*$/i);
    return m ? [clean(m[1]), clean(m[2])] : [null, null];
  };

  const companyFromLink = (root) => {
    for (const a of root.querySelectorAll('a[href*="/company/"]')) {
      const t = clean(a.innerText?.split('\n').map((x) => x.trim()).find(Boolean));
      if (t && t.length < 100 && !/^(follow|premium|view)/i.test(t)) return t;
    }
    return null;
  };

  const adapter = {
    platform: 'LINKEDIN',
    isJobPage: () => !!jobId(),
    jobKey: () => (jobId() ? `linkedin:${jobId()}` : null),
    applySelectors: [
      '.jobs-apply-button', 'button[aria-label^="Easy Apply"]', 'button[aria-label^="Apply"]',
      'a[aria-label*="Apply"]', '[aria-label*="Easy Apply"]', '.jobs-apply-button--top-card button', '[data-live-test-job-apply-button]',
    ],

    extract() {
      const id = jobId();
      const root = panel();
      const [tabTitle, tabCompany] = fromTabTitle();
      return {
        externalJobId: id,
        jobUrl: id ? `https://www.linkedin.com/jobs/view/${id}/` : location.href,
        jobTitle: JT.text([
          '.job-details-jobs-unified-top-card__job-title h1',
          '.job-details-jobs-unified-top-card__job-title',
          '.jobs-unified-top-card__job-title',
          '.top-card-layout__title',
          'h1.t-24',
        ], root) || (id ? titleFromLink(id) : null) || tabTitle,
        companyName: JT.text([
          '.job-details-jobs-unified-top-card__company-name a',
          '.job-details-jobs-unified-top-card__company-name',
          '.jobs-unified-top-card__company-name a',
          '.jobs-unified-top-card__company-name',
          '.topcard__org-name-link',
        ], root) || companyFromLink(root) || tabCompany,
        location: JT.text([
          '.job-details-jobs-unified-top-card__primary-description-container .tvm__text',
          '.job-details-jobs-unified-top-card__bullet',
          '.jobs-unified-top-card__bullet',
          '.topcard__flavor--bullet',
        ], root),
        jobType: JT.jobType(JT.text([
          '.job-details-jobs-unified-top-card__job-insight',
          '.job-details-preferences-and-skills',
          '.description__job-criteria-list',
        ], root)),
        jobDescription: JT.longText(['#job-details', '.jobs-description__content', '.show-more-less-html__markup'], root),
      };
    },

    // Easy Apply ends with a dialog "Application sent" / "Your application was sent to <Company>!" (inside a shadow root).
    strongSuccess: () => !!JT.deep && dialogs().some((d) => SENT.test(d.innerText || '')),
    // Wording can change, so also accept: "Submit application" was clicked, the apply dialog is gone and no error is showing.
    // (The background only accepts this when Apply was clicked on this job a moment ago.)
    weakSuccess: () => !!submittedAt && Date.now() - submittedAt > 2500 && Date.now() - submittedAt < 120000 && !applyFormOpen(),
  };

  const SENT = /your application was sent|application sent|application submitted|you applied|applied to .+? (just )?now/i;
  const dialogs = () => JT.deepAll('[role="dialog"], [role="alertdialog"], .artdeco-modal, .artdeco-toast-item, [data-test-modal]');
  const FORM = /submit application|review your application|next step|contact info|additional questions|resume|easy apply/i;
  const applyFormOpen = () => dialogs().some((d) => FORM.test(d.innerText || '') && !SENT.test(d.innerText || '')) ||
    JT.deepAll('.artdeco-inline-feedback--error, [data-test-form-element-error-message]').length > 0;

  let submittedAt = 0;
  const diag = (event, detail) => JT.send({ type: 'DIAG', event, detail });

  // Clicks. Inside LinkedIn's dialogs the page only sees the shadow host, so read the real target from the event path.
  document.addEventListener('click', (e) => {
    const btn = JT.clicked(e, 'button, a, [role="button"]');
    if (!btn) return;
    const label = (btn.innerText || btn.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();

    if (/^submit application$/i.test(label) || /^submit application/i.test(btn.getAttribute('aria-label') || '')) {
      submittedAt = Date.now();
      diag('LinkedIn: Submit application clicked', `job ${jobId() || 'unknown'} · title read: ${adapter.extract().jobTitle || 'no'}`);
      return;
    }
    if (/easy apply|^apply/i.test(label) || /apply/i.test(btn.getAttribute('aria-label') || '')) {
      const x = adapter.extract();
      diag('LinkedIn: Apply clicked', `job ${jobId() || 'unknown'} · title: ${x.jobTitle || 'not read'} · company: ${x.companyName || 'not read'}`);
    }

    // "Did you apply?" -> "Yes" after visiting the company site counts as a confirmed submission.
    if (/^yes$/i.test(label)) {
      const dialog = (e.composedPath?.() || []).find((n) => n instanceof Element && n.matches('[role="dialog"], .artdeco-modal, .artdeco-toast-item, .post-apply-timeline'));
      if (dialog && /did you apply/i.test(dialog.innerText || '')) {
        diag('LinkedIn: answered Yes to "Did you apply?"', `job ${jobId() || 'unknown'}`);
        chrome.runtime.sendMessage({
          type: 'SUBMIT_CANDIDATE', strength: 'strong',
          payload: { ...JT.merge(adapter.extract(), JT.genericExtract()), platform: 'LINKEDIN' },
        }).catch(() => {});
      }
    }
  }, true);

  JT.start(adapter);
})();
