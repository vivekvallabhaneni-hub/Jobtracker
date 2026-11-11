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

  const adapter = {
    platform: 'INDEED',
    skipGeneric: onSmartApply, // the apply flow's page title isn't the job
    isJobPage: () => !onSmartApply && !!jobKeyParam(),
    jobKey: () => (jobKeyParam() ? `indeed:${jobKeyParam()}` : location.pathname),
    applySelectors: ['#indeedApplyButton', 'button[id*="indeedApplyButton"]', '#applyButtonLinkContainer a', '.jobsearch-IndeedApplyButton-newDesign'],

    extract() {
      if (onSmartApply) return {}; // details come from the STARTED event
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
    strongSuccess: () =>
      onSmartApply && (/post-apply/.test(location.pathname) || JT.matchesSuccessText([/your application has been submitted/i])),
    weakSuccess: () => false,
  };

  JT.start(adapter);
})();
