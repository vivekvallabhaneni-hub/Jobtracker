// Company career pages hosted on common applicant-tracking systems (Greenhouse, Lever, Workday, Ashby).
// These have predictable confirmation pages, which makes them reliable "company career page" captures.
(() => {
  const JT = window.JobTracker;
  const host = location.hostname;

  const ats =
    /greenhouse\.io$/.test(host) ? 'greenhouse'
      : host === 'jobs.lever.co' ? 'lever'
        : /myworkdayjobs\.com$/.test(host) ? 'workday'
          : host === 'jobs.ashbyhq.com' ? 'ashby' : 'other';

  const slugToName = (slug) =>
    slug ? slug.replace(/[-_]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).trim() : null;

  const companyFromUrl = () => {
    const seg = location.pathname.split('/').filter(Boolean);
    if (ats === 'greenhouse' || ats === 'lever' || ats === 'ashby') return slugToName(seg[0]);
    if (ats === 'workday') return slugToName(host.split('.')[0]);
    return null;
  };

  const jobId = () => {
    const p = location.pathname;
    if (ats === 'greenhouse') return p.match(/\/jobs\/(\d+)/)?.[1] || new URLSearchParams(location.search).get('gh_jid');
    if (ats === 'lever') return p.match(/^\/[^/]+\/([0-9a-f-]{36})/)?.[1] || null;
    if (ats === 'workday') return p.match(/_(R?-?\d[\w-]*)(?:\/|$)/)?.[1] || null;
    if (ats === 'ashby') return p.match(/^\/[^/]+\/([0-9a-f-]{36})/)?.[1] || null;
    return null;
  };

  const canonicalUrl = () => {
    const id = jobId();
    const seg = location.pathname.split('/').filter(Boolean);
    if (ats === 'lever' && id) return `https://jobs.lever.co/${seg[0]}/${id}`;
    if (ats === 'ashby' && id) return `https://jobs.ashbyhq.com/${seg[0]}/${id}`;
    if (ats === 'greenhouse' && id) return `${location.origin}/${seg[0]}/jobs/${id}`;
    return location.origin + location.pathname.replace(/\/(apply|thanks|application)\/?$/i, '');
  };

  const adapter = {
    platform: 'CAREER_PAGE',
    isJobPage: () => !!jobId() || !!JT.jsonLdJob(),
    jobKey: () => `${ats}:${jobId() || location.pathname}`,

    extract() {
      return {
        externalJobId: jobId(),
        jobUrl: canonicalUrl(),
        jobTitle: JT.text(['.app-title', '.posting-headline h2', 'h1[data-automation-id="jobPostingHeader"]',
          '[data-automation-id="jobPostingHeader"]', 'h1']),
        companyName: JT.text(['.company-name'])?.replace(/^at\s+/i, '') || JT.jsonLdJob()?.companyName || companyFromUrl(),
        location: JT.text(['.location', '.posting-categories .location', '[data-automation-id="locations"] dd',
          '[data-automation-id="locations"]']),
        jobType: JT.jobType(JT.text(['.posting-categories .commitment', '[data-automation-id="time"]'])),
        jobDescription: JT.longText(['#content', '.posting-page .section-wrapper', '[data-automation-id="jobPostingDescription"]']),
      };
    },

    strongSuccess() {
      if (ats === 'lever') return /\/thanks\/?$/.test(location.pathname);
      if (ats === 'greenhouse') return /\/confirmation/.test(location.pathname)
        || JT.matchesSuccessText([/thank you for applying/i, /application (has been )?(submitted|received)/i]);
      if (ats === 'workday') return JT.matchesSuccessText([/application submitted/i, /successfully submitted/i]);
      if (ats === 'ashby') return JT.matchesSuccessText([/thanks for applying/i, /application (was )?(submitted|received)/i]);
      return false;
    },
  };

  JT.start(adapter);
})();
