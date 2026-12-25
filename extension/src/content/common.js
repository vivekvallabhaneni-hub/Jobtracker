// Shared capture engine for job-site content scripts. Loaded before each platform adapter.
// Also injected on demand by the popup (any site) to run genericExtract(), so it must be safe to load twice.
if (!window.JobTracker) {
  const JT = (window.JobTracker = {});

  // ------------------------------------------------------------------ small DOM helpers
  JT.text = (selectors, root = document) => {
    for (const sel of [].concat(selectors)) {
      const el = root.querySelector(sel);
      const t = el?.textContent?.replace(/\s+/g, ' ').trim();
      if (t) return t;
    }
    return null;
  };
  JT.longText = (selectors, root = document) => {
    for (const sel of [].concat(selectors)) {
      const el = root.querySelector(sel);
      const t = el?.innerText?.trim();
      if (t) return t.slice(0, 20000);
    }
    return null;
  };
  /** querySelectorAll that also looks inside open shadow roots (LinkedIn puts its apply dialogs in one, #interop-outlet). */
  JT.deepAll = (selector, root = document) => {
    const out = [...root.querySelectorAll(selector)];
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) out.push(...JT.deepAll(selector, el.shadowRoot));
    return out;
  };
  /** The clicked element that matches selector, even when the click happened inside a shadow root (the page then sees only the host). */
  JT.clicked = (e, selector) => {
    for (const n of e.composedPath?.() || []) if (n instanceof Element && n.matches(selector)) return n;
    return e.target instanceof Element ? e.target.closest(selector) : null;
  };
  JT.meta = (name) =>
    document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.getAttribute('content')?.trim() || null;

  JT.htmlToText = (html) => {
    if (!html) return null;
    const doc = new DOMParser().parseFromString(String(html), 'text/html');
    return doc.body.innerText?.replace(/\n{3,}/g, '\n\n').trim().slice(0, 20000) || null;
  };

  JT.jobType = (raw) => {
    const s = [].concat(raw || []).join(' ').toLowerCase();
    if (!s) return null;
    if (/intern/.test(s)) return 'INTERNSHIP';
    if (/contract|temporary|freelance|contractor/.test(s)) return 'CONTRACT';
    if (/part[\s_-]?time/.test(s)) return 'PART_TIME';
    if (/full[\s_-]?time|permanent/.test(s)) return 'FULL_TIME';
    return null;
  };

  // Named job boards. Any other site is a CAREER_PAGE and is identified by its hostname (sourceSite).
  const BOARDS = [
    [/(^|\.)linkedin\.com$/, 'LINKEDIN'], [/(^|\.)naukri\.com$/, 'NAUKRI'], [/(^|\.)indeed\.com$/, 'INDEED'],
    [/(^|\.)(wellfound\.com|angel\.co)$/, 'WELLFOUND'], [/(^|\.)instahyre\.com$/, 'INSTAHYRE'], [/(^|\.)cutshort\.io$/, 'CUTSHORT'],
    [/(^|\.)glassdoor\.[a-z.]+$/, 'GLASSDOOR'], [/(^|\.)internshala\.com$/, 'INTERNSHALA'],
    [/(^|\.)(foundit\.[a-z.]+|monsterindia\.com)$/, 'FOUNDIT'], [/(^|\.)unstop\.com$/, 'UNSTOP'],
    [/(^|\.)hirist\.(tech|com)$/, 'HIRIST'], [/(^|\.)iimjobs\.com$/, 'IIMJOBS'], [/(^|\.)apna\.co$/, 'APNA'],
  ];
  // Applicant-tracking systems that host many companies' career pages (the company is not the host name).
  const ATS_HOSTS = /(greenhouse\.io|lever\.co|myworkdayjobs\.com|workday\.com|ashbyhq\.com|smartrecruiters\.com|icims\.com|taleo\.net|successfactors\.(com|eu)|jobvite\.com|zohorecruit\.(com|in)|keka\.com|darwinbox\.(in|com)|freshteam\.com|recruitee\.com|breezy\.hr|workable\.com|teamtailor\.com|personio\.(de|com)|bamboohr\.com|oraclecloud\.com|eightfold\.ai|phenompeople\.com|ripplehire\.com|superset\.com)$/;

  JT.platformFor = (host = location.hostname) => BOARDS.find(([re]) => re.test(host))?.[1] || 'CAREER_PAGE';
  JT.siteOf = (host = location.hostname) => host.toLowerCase().replace(/^www\./, '');

  /** "careers.acme.co.in" -> "Acme". Only meaningful on a company's own site. */
  JT.companyFromHost = (host = location.hostname) => {
    if (JT.platformFor(host) !== 'CAREER_PAGE' || ATS_HOSTS.test(host)) return null;
    const labels = JT.siteOf(host).split('.');
    labels.pop(); // TLD
    if (['co', 'com', 'org', 'net', 'ac', 'gov', 'edu'].includes(labels[labels.length - 1])) labels.pop();
    const name = labels.filter((l) => !/^(careers?|jobs?|apply|work|hiring|talent|join|recruit(ment|ing)?|people|en|in|global)$/.test(l)).pop();
    return name && name.length > 1 ? name.charAt(0).toUpperCase() + name.slice(1) : null;
  };

  /** "Acme Careers" / "Careers at Acme" -> "Acme" */
  JT.cleanCompany = (s) => {
    const t = s?.replace(/\b(careers?|jobs|job board|hiring|recruitment|work with us|join us|join our team)\b/gi, ' ')
      .replace(/^\s*(at|@)\s+/i, '').replace(/[|–—:-]+/g, ' ').replace(/\s+/g, ' ').trim();
    return t || null;
  };

  /**
   * Cheap check run before doing anything on an arbitrary site, so the extension stays idle on normal browsing.
   * True for job postings/application forms: structured job data, a job board or ATS host, a jobs-like URL,
   * or a résumé upload field.
   */
  JT.isJobLike = () => {
    const host = location.hostname;
    if (JT.platformFor(host) !== 'CAREER_PAGE' || ATS_HOSTS.test(host)) return true;
    if (/(^|[./_-])(jobs?|careers?|apply|application|positions?|openings?|vacanc(y|ies)|requisitions?|recruit(ing|ment)?|hiring|opportunit(y|ies))([./_?=&#-]|$)/i
      .test(host + location.pathname + location.search)) return true;
    if (document.querySelector('script[type="application/ld+json"]') && JT.jsonLdJob()) return true;
    return [...document.querySelectorAll('input[type="file"]')].some((i) =>
      /resume|résumé|\bcv\b|curriculum/i.test([i.name, i.id, i.accept, i.getAttribute('aria-label'), i.closest('label, div')?.innerText?.slice(0, 200)].join(' ')));
  };

  // ------------------------------------------------------------------ schema.org JobPosting (JSON-LD)
  // Many job pages publish structured data for search engines; it is the most reliable source of fields.
  JT.jsonLdJob = () => {
    const found = [];
    const visit = (node) => {
      if (!node || typeof node !== 'object') return;
      if (Array.isArray(node)) return node.forEach(visit);
      const type = [].concat(node['@type'] || []);
      if (type.includes('JobPosting')) found.push(node);
      if (node['@graph']) visit(node['@graph']);
    };
    document.querySelectorAll('script[type="application/ld+json"]').forEach((s) => {
      try { visit(JSON.parse(s.textContent)); } catch { /* malformed JSON-LD is common; skip */ }
    });
    const j = found[0];
    if (!j) return null;

    const org = [].concat(j.hiringOrganization || [])[0];
    const locs = [].concat(j.jobLocation || []).map((l) => {
      const a = l?.address || {};
      return [a.addressLocality, a.addressRegion].filter(Boolean).join(', ') || a.addressCountry?.name || a.addressCountry;
    }).filter(Boolean);
    const remote = /telecommute/i.test(String(j.jobLocationType || ''));
    const id = typeof j.identifier === 'object' ? j.identifier?.value : j.identifier;
    return {
      jobTitle: j.title?.trim() || null,
      companyName: (typeof org === 'string' ? org : org?.name)?.trim() || null,
      location: [...new Set(locs)].slice(0, 3).join(' · ') || (remote ? 'Remote' : null),
      jobType: JT.jobType(j.employmentType),
      jobDescription: JT.htmlToText(j.description),
      externalJobId: id ? String(id).trim() : null,
    };
  };

  /** Company name from common markup (microdata, class names, company links) when the page has no structured data. */
  JT.companyGuess = () => {
    const sels = ['[itemprop="hiringOrganization"] [itemprop="name"]', '[itemprop="hiringOrganization"]', '[class*="company-name" i]', '[class*="companyName" i]',
      '[class*="company_name" i]', '[class*="employer-name" i]', '[class*="employerName" i]', '[data-test*="company" i]', '[data-testid*="company" i]',
      'a[href*="/company/"]', 'a[href*="/companies/"]', 'a[href*="/employers/"]'];
    for (const s of sels) {
      for (const el of document.querySelectorAll(s)) {
        const t = el.textContent?.replace(/\s+/g, ' ').trim();
        if (t && t.length > 1 && t.length < 80 && !/^(follow|view|see|more|company|about)\b/i.test(t)) return t;
      }
    }
    return null;
  };

  /** Best-effort extraction that works on any page: JSON-LD, then Open Graph / title. */
  JT.genericExtract = () => {
    const ld = JT.jsonLdJob() || {};
    const ogTitle = JT.meta('og:title') || document.title || '';
    // "Software Engineer - Acme | Careers" -> title + maybe company
    const parts = ogTitle.split(/\s[|–—-]\s/).map((s) => s.trim()).filter(Boolean);
    const platform = JT.platformFor();
    const ownSite = platform === 'CAREER_PAGE' && !ATS_HOSTS.test(location.hostname);
    const siteName = ownSite ? JT.cleanCompany(JT.meta('og:site_name')) : null;
    const h1 = JT.text('h1');
    return {
      platform,
      sourceSite: JT.siteOf(),
      jobUrl: location.href,
      jobTitle: ld.jobTitle || (h1 && h1.length < 120 ? h1 : null) || parts[0] || null,
      companyName: ld.companyName || siteName || (ownSite ? JT.companyFromHost() : null)
        || (platform === 'CAREER_PAGE' ? null : JT.companyGuess())
        || (parts[1] && !new RegExp(JT.siteOf().split('.').slice(-2, -1)[0] || '^$', 'i').test(parts[1]) ? JT.cleanCompany(parts[1]) : null)
        || JT.companyGuess() || null,
      location: ld.location || null,
      jobType: ld.jobType || null,
      jobDescription: ld.jobDescription || null,
      externalJobId: ld.externalJobId || null,
      structured: !!ld.jobTitle,
      jobLike: JT.isJobLike(),
    };
  };

  /** Prefer non-empty values from `primary`, fall back to `fallback`. */
  JT.merge = (primary, fallback) => {
    const out = { ...(fallback || {}) };
    for (const [k, v] of Object.entries(primary || {})) if (v !== null && v !== undefined && v !== '') out[k] = v;
    return out;
  };

  // ------------------------------------------------------------------ in-page toast (shadow DOM, no CSS leaks)
  JT.toast = ({ title, body, link, linkText, side = 'right', ms = 8000 }) => {
    document.getElementById('jobtracker-toast')?.remove();
    const host = document.createElement('div');
    host.id = 'jobtracker-toast';
    host.dataset.title = title; // readable by tests / diagnostics; the message itself stays inside the sealed shadow root
    host.style.cssText = `position:fixed;${side === 'left' ? 'left' : 'right'}:20px;bottom:20px;z-index:2147483647;`;
    const root = host.attachShadow({ mode: 'closed' });
    root.innerHTML = `
      <style>
        .t{font:14px/1.4 system-ui,'Segoe UI',Roboto,sans-serif;color:#101828;background:#fff;border:1px solid #e4e7ec;border-radius:12px;
           box-shadow:0 12px 32px rgba(16,24,40,.18);padding:14px 16px;width:320px;display:flex;gap:12px;align-items:flex-start}
        .i{width:28px;height:28px;flex:none;border-radius:8px;background:#4338ca;display:flex;align-items:center;justify-content:center}
        .h{font-weight:600}.b{color:#475467;margin-top:2px}
        a{color:#4338ca;font-weight:600;text-decoration:none;display:inline-block;margin-top:6px}
        button{margin-left:auto;border:0;background:none;color:#475467;cursor:pointer;font-size:18px;line-height:1;padding:0 2px}
      </style>
      <div class="t" role="status">
        <div class="i"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></div>
        <div><div class="h"></div><div class="b"></div></div>
        <button type="button" aria-label="Dismiss">×</button>
      </div>`;
    root.querySelector('.h').textContent = title;
    root.querySelector('.b').textContent = body || '';
    if (link) {
      const a = document.createElement('a');
      a.href = link; a.target = '_blank'; a.rel = 'noopener'; a.textContent = linkText || 'Open';
      root.querySelector('.b').after(a);
    }
    root.querySelector('button').addEventListener('click', () => host.remove());
    document.documentElement.appendChild(host);
    setTimeout(() => host.remove(), ms);
  };

  // ------------------------------------------------------------------ capture engine
  // Distinguishes STARTED (clicked Apply) from SUBMITTED (a confirmation signal). Viewing a page never counts.
  const WEAK_SUCCESS = [
    /your application (was|has been) (sent|submitted|received)/i,
    /application (sent|submitted|received)( successfully)?/i,
    /successfully applied/i,
    /applied successfully/i,
    /application (has been )?successfully (sent|submitted)/i,
    /we('ve| have) received your application/i,
    /thank(s| you) for (applying|your application|your interest)/i,
    /you('ve| have) (successfully )?applied/i,
    /thank(s| you) for submitting/i,
    /application (has been |was )?(successfully )?(recorded|completed|received|sent|submitted)/i,
    /(your )?application (is )?(now )?complete(d)?\b/i,
    /we('ve| have) (successfully )?received your (application|resume|cv|details|submission)/i,
    /you('ve| have) (successfully )?(submitted|completed) (your |the )?(job )?application/i,
    /(successfully )?submitted your (job )?application/i,
    /your (job )?application is (on its way|submitted|received|in review|under review)/i,
    /(your )?candidature (has been |was )?(submitted|received)/i,
    /(details|form|application|response|information|profile|resume|cv) (has been |have been |was |were )?submitted( successfully)?/i,
    /submitted successfully/i,
  ];
  // Pages whose address says "done" (thank-you, confirmation, submitted...). Only counts together with an Apply/Submit click.
  const URL_SUCCESS = /(^|[\/_.-])(thank[-_]?you|thanks|application[-_]?(submitted|complete|completed|received|success|successful|confirmation|sent)|apply[-_]?(success|successful|confirmation|complete|done|submitted)|confirmation|confirmed|submitted|success|successful|applied)(?=[\/_.?#-]|$)/i;
  const norm = (s) => s.replace(/[\u2018\u2019\u02bc]/g, "'");
  const APPLY_BUTTON_TEXT = /^((easy|quick|one[- ]?click|1[- ]?click|instant)\s+)?apply(\s+(now|here|today|online|for (this )?(job|position|role|opening)|to (this )?(job|position|role|opening)|on (the )?company (site|website)|with .{2,30}))?\s*[›»>→]*$|^(submit|send|finish|complete|confirm)( and apply)?( my| your| the)?( job)?( application| candidature| details)?$|^review and submit$|^i'?m interested$/i;
  const SCAN_SELECTORS = 'h1,h2,h3,[role="dialog"],[role="alertdialog"],[role="alert"],[aria-live],.artdeco-modal,.toast,.notification';

  JT.matchesSuccessText = (patterns = WEAK_SUCCESS) => {
    for (const el of JT.deep ? JT.deepAll(SCAN_SELECTORS) : document.querySelectorAll(SCAN_SELECTORS)) {
      const t = norm((el.innerText || '').slice(0, 2000));
      if (t && patterns.some((p) => p.test(t))) return true;
    }
    return false;
  };

  // Confirmations are often plain paragraphs, so also look at the page text. Returns which phrases are present.
  JT.bodyMatches = (patterns = WEAK_SUCCESS) => {
    let t = norm((document.body?.innerText || '').slice(0, 30000));
    if (JT.deep) t += '\n' + JT.deepAll('[role="dialog"], .artdeco-modal').map((d) => d.innerText || '').join('\n').slice(0, 10000);
    return patterns.map((p, i) => (p.test(t) ? i : -1)).filter((i) => i >= 0);
  };

  let staleShown = false;
  const staleNotice = () => {
    if (staleShown) return;
    staleShown = true;
    JT.toast({ title: 'Refresh this page', body: 'Job Tracker was updated or reloaded, so this tab can no longer talk to it. Refresh the page, then apply again.', ms: 20000 });
  };
  const send = (msg) => {
    try {
      if (!chrome.runtime?.id) throw new Error('Extension context invalidated');
      return chrome.runtime.sendMessage(msg).catch((e) => { if (/context invalidated/i.test(String(e?.message))) staleNotice(); return null; });
    } catch { staleNotice(); return Promise.resolve(null); }
  };
  JT.send = send;

  /**
   * adapter = {
   *   platform, isJobPage(), extract() -> partial payload,
   *   applySelectors?: string[], strongSuccess?() -> bool, weakSuccess?() -> bool, jobKey?() -> string,
   *   lazy?: bool  // any-site mode: stay idle until the page looks like a job page or the user clicks Apply
   * }
   */
  JT.start = (adapter) => {
    const reported = new Set();
    // A site changing its page must never stop the click or the confirmation from being reported: if reading the
    // details fails, report what we can (the page address) and note the error in the activity log.
    const safe = (fn, what) => {
      try { return fn() || {}; } catch (e) { send({ type: 'LOG', event: `Couldn't read ${what}`, detail: String(e?.message || e).slice(0, 160) }); return {}; }
    };
    const currentPayload = () => {
      const p = JT.merge(safe(() => adapter.extract(), 'the job details'), adapter.skipGeneric ? {} : safe(() => JT.genericExtract(), 'the page'));      // On confirmation pages the main heading is "Thank you for applying", not the job title.
      if (p.jobTitle && (WEAK_SUCCESS.some((r) => r.test(p.jobTitle)) || /^(thank|success|application|apply confirmation|confirmation|you('ve| have) applied)/i.test(p.jobTitle))) p.jobTitle = null;
      // Greetings ("Welcome, Sai") are page headings, not roles; and a company that is just the role again was misread.
      if (p.jobTitle && /^(welcome|hi|hello|hey|good (morning|afternoon|evening))\b/i.test(p.jobTitle)) p.jobTitle = null;
      if (p.companyName && p.jobTitle && p.companyName.trim().toLowerCase() === p.jobTitle.trim().toLowerCase()) p.companyName = null;
      return p;
    };
    const key = () => (adapter.jobKey ? adapter.jobKey() : null) || location.origin + location.pathname;

    // On arbitrary sites an Apply/Submit only counts on pages that look like job pages
    // (so a "Submit" on a contact form followed by "thank you for your interest" is ignored).
    // A page is also in play when the background says an Apply/Submit click happened in this tab a moment ago: the
    // confirmation page after a submit often doesn't look like a job page at all ("/thank-you").
    let armed = false;
    const jobPage = () => !adapter.lazy || adapter.isJobPage() || armed;
    let startUrl = null;
    let weakRejections = 0;
    const urlSuccess = () => URL_SUCCESS.test(location.pathname) && (!startUrl || location.href !== startUrl);
    // Phrases already on the page when the user clicked Apply (e.g. a job description saying "thank you for your interest")
    // don't count as a confirmation; only phrases that appear afterwards do.
    let baseline = new Set();
    let weakCooldownUntil = 0;
    const defaultWeak = () => JT.matchesSuccessText() || JT.bodyMatches().some((i) => !baseline.has(i)) || urlSuccess();
    JT.defaultWeak = defaultWeak;
    const started = () => {
      if (!jobPage()) return;
      baseline = new Set(JT.bodyMatches());
      weakCooldownUntil = 0;
      weakRejections = 0;
      startUrl = location.href;
      JT.startedHere = true;
      // jobPage tells the background whether these details describe a real job posting (e.g. not a "Recommended jobs" list).
      send({ type: 'APPLY_STARTED', payload: { ...currentPayload(), platform: adapter.platform, jobPage: !!adapter.isJobPage() } });
      // Only claim to be tracking if this tab can actually reach the extension (a stale tab shows the "Refresh this page" note instead).
      let alive = false;
      try { alive = !!chrome.runtime?.id; } catch { alive = false; }
      if (alive) JT.toast({ title: 'Job Tracker is tracking this', body: 'We\u2019ll save it as soon as the site confirms your application.', side: 'left', ms: 4500 });
      activate();
      JT.deep = true; // from now on also read text inside shadow roots
      clearInterval(pollTimer);
      const until = Date.now() + 10 * 60 * 1000;
      pollTimer = setInterval(() => { if (Date.now() > until) clearInterval(pollTimer); else schedule(); }, 1200);
    };
    let pollTimer = null;

    // Apply clicks -> STARTED (the background remembers the job for the confirmation step).
    document.addEventListener('click', (e) => {
      const el = JT.clicked(e, 'button, a, [role="button"], input[type="submit"]');
      if (!el) return;
      const label = (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
      const bySelector = (adapter.applySelectors || []).some((s) => el.matches(s));
      if (bySelector || APPLY_BUTTON_TEXT.test(label)) started();
    }, true);
    // Forms submitted with Enter never fire a click on the button.
    document.addEventListener('submit', started, true);

    let timer = null;
    let sending = false;
    const check = async () => {
      timer = null;
      const k = key();
      if (reported.has(k) || sending) return;
      let strength = null;
      if (adapter.strongSuccess?.()) strength = 'strong';
      else if (Date.now() >= weakCooldownUntil && (adapter.weakSuccess ? adapter.weakSuccess() : defaultWeak())) strength = 'weak';
      if (!strength) return;
      if (strength === 'strong') reported.add(k);
      sending = true;
      let res;
      try {
        res = await send({ type: 'SUBMIT_CANDIDATE', strength, payload: { ...currentPayload(), platform: adapter.platform } });
      } finally { sending = false; }
      if (strength === 'weak') {
        // A text-only match is only accepted by the background if you clicked Apply in this tab recently;
        // otherwise keep watching (page text can match on ordinary job pages) without spamming.
        if (res?.accepted) reported.add(k);
        else { weakCooldownUntil = Date.now() + 5000; if (++weakRejections <= 3) setTimeout(schedule, 5100); }
      }
    };
    const schedule = () => { if (!timer) timer = setTimeout(check, 700); };

    // Watching the page costs a little, so in any-site mode it only starts on job-like pages.
    let observing = false;
    function activate() {
      if (observing) return;
      observing = true;
      new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
      schedule();
    }
    // Ask the background once whether this tab just had an Apply/Submit click, but only when the page already looks like a confirmation.
    const checkArmed = async () => {
      if (!adapter.lazy || adapter.isJobPage() || armed) return;
      if (!(urlSuccess() || JT.bodyMatches().length)) return;
      const r = await send({ type: 'IS_ARMED' });
      if (r?.armed) { armed = true; activate(); schedule(); }
    };
    if (jobPage()) activate(); else checkArmed();
    // SPA navigation: re-arm per job.
    let lastUrl = location.href;
    setInterval(() => {
      if (location.href === lastUrl) return;
      lastUrl = location.href;
      weakRejections = 0;
      if (jobPage()) { activate(); schedule(); } else checkArmed();
    }, 1000);

    // The popup asks the page for the best extraction it can do.
    chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (msg?.type === 'EXTRACT') {
        sendResponse({ ...currentPayload(), platform: adapter.platform, isJobPage: adapter.isJobPage() });
      } else if (msg?.type === 'TOAST') {
        JT.toast(msg);
      }
    });
  };
}
