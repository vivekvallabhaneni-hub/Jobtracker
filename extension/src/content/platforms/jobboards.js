// Wellfound, Instahyre and Cutshort: smaller boards with in-page apply flows. Extraction relies on JSON-LD /
// page headings; a submission needs an Apply click on this page followed by a confirmation message or an
// "Applied" button state.
(() => {
  const JT = window.JobTracker;
  const platform = JT.platformFor();
  let applyClicked = false;

  const idFromPath = () => {
    if (platform === 'WELLFOUND') return location.pathname.match(/\/jobs\/(\d+)/)?.[1] || null;
    if (platform === 'INSTAHYRE') return location.pathname.match(/\/job-(\d+)/)?.[1] || null;
    if (platform === 'CUTSHORT') return location.pathname.match(/\/job\/[^/]*?-([A-Za-z0-9]{6,})$/)?.[1] || null;
    return null;
  };
  const isJobPage = () =>
    !!idFromPath() || !!JT.jsonLdJob() || /\/jobs?\//.test(location.pathname);

  const adapter = {
    platform,
    isJobPage,
    jobKey: () => `${platform}:${idFromPath() || location.pathname}`,

    extract() {
      return {
        externalJobId: idFromPath(),
        jobUrl: location.origin + location.pathname,
        jobTitle: JT.text(['h1', '[class*="job-title"]', '[class*="jobTitle"]']),
        companyName: JT.text(['[class*="company-name"]', '[class*="companyName"]', 'a[href*="/company/"] h2', 'a[href*="/company/"]']),
        location: JT.text(['[class*="location"]']),
      };
    },

    strongSuccess() {
      if (!applyClicked) return false;
      const appliedBtn = [...document.querySelectorAll('button, [role="button"]')]
        .some((b) => /^applied$/i.test((b.innerText || '').trim()));
      return appliedBtn;
    },
    weakSuccess: () => applyClicked && JT.matchesSuccessText(),
  };

  document.addEventListener('click', (e) => {
    const el = e.target instanceof Element ? e.target.closest('button, a, [role="button"]') : null;
    if (el && /\bapply\b|i'?m interested|send application/i.test(el.innerText || '')) applyClicked = true;
  }, true);

  JT.start(adapter);
})();
