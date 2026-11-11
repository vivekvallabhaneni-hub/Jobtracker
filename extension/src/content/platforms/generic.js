// Any other website: other job boards (Glassdoor, Internshala, Foundit, Unstop, Hirist, iimjobs, Apna...) and
// companies' own career pages. Runs everywhere except the sites that have a dedicated adapter, but stays idle
// unless the page looks like a job posting / application form (JT.isJobLike) or an Apply/Submit click just happened in this tab.
//
// Capture rule here: you must click Apply/Submit (or submit a form) on a job-like page AND a confirmation must follow:
// "Thank you for applying" style text, a thank-you/confirmation address, or the site's Apply button turning into "Applied".
// Details come from the job page (structured data, headings, company markup); when the user came from a job board
// (LinkedIn, Naukri, Indeed...) the background fills the gaps from that listing. Anything missing is confirmed in the popup.
(() => {
  const JT = window.JobTracker;
  const APPLIED = /^(applied|already applied|you(?:'ve| have) applied|applied successfully|application sent)$/i;
  const hasApplied = () => [...document.querySelectorAll('button, a, [role="button"]')]
    .some((b) => APPLIED.test((b.innerText || '').replace(/\s+/g, ' ').trim()));
  // Runs before the engine's own click handler: remember whether the page already said "Applied" before the first click.
  let appliedBefore = null;
  document.addEventListener('click', () => { if (appliedBefore === null) appliedBefore = hasApplied(); }, true);

  JT.start({
    platform: JT.platformFor(),
    lazy: true,
    isJobPage: JT.isJobLike,
    jobKey: () => location.origin + location.pathname,
    extract: () => ({ jobUrl: location.origin + location.pathname + location.search, sourceSite: JT.siteOf() }),
    strongSuccess: () => false,
    weakSuccess: () => JT.defaultWeak() || (!!JT.startedHere && appliedBefore === false && hasApplied()),
  });
})();
