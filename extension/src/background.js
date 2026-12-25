// MV3 service worker. The only part of the extension that talks to the backend.
// Content scripts report APPLY_STARTED / SUBMIT_CANDIDATE; the popup asks for state and saves manually.
import { API_BASE_URL, DASHBOARD_URL } from './config.js';

const STARTED_TTL_MS = 2 * 60 * 60 * 1000;   // an Apply click "arms" weak confirmations for 2 hours
const CAPTURED_TTL_MS = 24 * 60 * 60 * 1000; // don't re-send the same job within a day
const MAX_ATTEMPTS = 30;

// ------------------------------------------------------------------ storage helpers
const local = {
  get: async (k, fallback) => (await chrome.storage.local.get(k))[k] ?? fallback,
  set: (k, v) => chrome.storage.local.set({ [k]: v }),
};
const session = {
  get: async (k, fallback) => (await chrome.storage.session.get(k))[k] ?? fallback,
  set: (k, v) => chrome.storage.session.set({ [k]: v }),
};

// ------------------------------------------------------------------ activity log (shown in the popup: "What the extension saw")
// Entries are written one after another: two events in the same instant would otherwise overwrite each other.
let logQueue = Promise.resolve();
function log(event, detail = '') {
  logQueue = logQueue.then(async () => {
    const list = await local.get('debugLog', []);
    list.unshift({ t: new Date().toISOString(), event, detail: String(detail).slice(0, 220) });
    await local.set('debugLog', list.slice(0, 30));
  }).catch(() => { /* logging must never break capturing */ });
  return logQueue;
}

// ------------------------------------------------------------------ API
async function api(path, { method = 'GET', body, query } = {}) {
  const token = await local.get('authToken', null);
  if (!token) return { ok: false, status: 401, data: { code: 'SIGNED_OUT' } };
  const url = new URL(API_BASE_URL + path);
  Object.entries(query || {}).forEach(([k, v]) => v != null && v !== '' && url.searchParams.set(k, v));
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: body ? JSON.stringify(body) : undefined,
  }); // network errors throw -> caller queues
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (res.status === 401) await signOut('expired');
  return { ok: res.ok, status: res.status, data };
}

async function signOut(reason) {
  await chrome.storage.local.remove(['authToken', 'user']);
  await local.set('authState', reason === 'expired' ? 'expired' : 'signed_out');
  await updateBadge();
}

// ------------------------------------------------------------------ payload mapping
const PLATFORMS = ['LINKEDIN', 'NAUKRI', 'INDEED', 'WELLFOUND', 'INSTAHYRE', 'CUTSHORT', 'GLASSDOOR', 'INTERNSHALA',
  'FOUNDIT', 'UNSTOP', 'HIRIST', 'IIMJOBS', 'APNA', 'CAREER_PAGE', 'OTHER'];

const hostOf = (url) => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return null; } };
const JOB_TYPES = ['FULL_TIME', 'PART_TIME', 'INTERNSHIP', 'CONTRACT'];
const clip = (s, n) => (typeof s === 'string' && s.trim() ? s.trim().slice(0, n) : null);

function toCreateBody(p, { status = 'APPLIED', captureSource }) {
  return {
    companyName: clip(p.companyName, 255),
    jobTitle: clip(p.jobTitle, 255),
    platform: PLATFORMS.includes(p.platform) ? p.platform : 'OTHER',
    jobUrl: clip(p.jobUrl, 2048),
    sourceSite: clip(p.sourceSite || hostOf(p.jobUrl), 255),
    location: clip(p.location, 255),
    jobType: JOB_TYPES.includes(p.jobType) ? p.jobType : null,
    jobDescription: clip(p.jobDescription, 50000),
    externalJobId: clip(p.externalJobId, 255),
    applicationDate: p.applicationDate || new Date().toISOString(),
    status,
    captureSource,
  };
}

const jobKey = (p) => (p.externalJobId ? `${p.platform}:${p.externalJobId}`
  : p.jobUrl || (p.jobTitle && p.companyName ? `${p.platform}:${p.companyName}:${p.jobTitle}` : null));

/** Prefer values from `primary`; fill gaps from `fallback`. */
const merge = (primary, fallback) => {
  const out = { ...(fallback || {}) };
  for (const [k, v] of Object.entries(primary || {})) if (v !== null && v !== undefined && v !== '') out[k] = v;
  return out;
};

// ------------------------------------------------------------------ saving (+ offline queue)
/**
 * Returns { outcome: 'saved'|'promoted'|'duplicate'|'queued'|'signed_out'|'invalid'|'error', application?, existing?, message? }
 */
async function saveApplication(payload, { status = 'APPLIED', captureSource, allowDuplicate = false, fromQueue = false }) {
  const body = toCreateBody(payload, { status, captureSource });
  // The job link is the anchor: without company/role the server saves it flagged "needs details" and reads them from the link.
  if ((!body.companyName || !body.jobTitle) && !body.jobUrl) {
    return { outcome: 'invalid', message: 'Company and job title are required' };
  }

  let res;
  try {
    res = await api('/applications', { method: 'POST', body, query: allowDuplicate ? { allowDuplicate: true } : null });
  } catch {
    if (!fromQueue) await enqueue({ body, allowDuplicate });
    return { outcome: 'queued' };
  }

  if (res.status === 201 || res.status === 200) {
    await rememberRecent(res.data);
    return { outcome: res.status === 201 ? 'saved' : 'promoted', application: res.data };
  }
  if (res.status === 409 && res.data?.code === 'DUPLICATE_APPLICATION') {
    return { outcome: 'duplicate', existing: res.data.existing, existingId: res.data.existingApplicationId };
  }
  if (res.status === 401) {
    if (!fromQueue) await enqueue({ body, allowDuplicate });
    return { outcome: 'signed_out' };
  }
  if (res.status >= 500 || res.status === 429) {
    if (!fromQueue) await enqueue({ body, allowDuplicate });
    return { outcome: 'queued' };
  }
  return { outcome: 'error', message: res.data?.detail || `Save failed (${res.status})` };
}

async function enqueue(item) {
  const outbox = await local.get('outbox', []);
  outbox.push({ ...item, attempts: 0, queuedAt: Date.now() });
  await local.set('outbox', outbox);
  chrome.alarms.create('outbox', { periodInMinutes: 1 });
  await updateBadge();
}

async function flushOutbox() {
  if (!(await local.get('authToken', null))) return;
  const outbox = await local.get('outbox', []);
  const remaining = [];
  for (const item of outbox) {
    let res;
    try {
      res = await api('/applications', { method: 'POST', body: item.body, query: item.allowDuplicate ? { allowDuplicate: true } : null });
    } catch {
      remaining.push({ ...item, attempts: item.attempts + 1 });
      continue;
    }
    if (res.ok) await rememberRecent(res.data);
    else if (res.status === 401 || res.status >= 500 || res.status === 429) {
      if (item.attempts + 1 < MAX_ATTEMPTS) remaining.push({ ...item, attempts: item.attempts + 1 });
    }
    // 409 duplicate / 4xx validation: drop, it's either already tracked or can't succeed
  }
  await local.set('outbox', remaining);
  if (!remaining.length) chrome.alarms.clear('outbox');
  await updateBadge();
}

chrome.alarms.onAlarm.addListener((a) => { if (a.name === 'outbox') flushOutbox(); });

async function rememberRecent(app) {
  if (!app?.id) return;
  const recent = (await local.get('recent', [])).filter((r) => r.id !== app.id);
  recent.unshift({ id: app.id, companyName: app.companyName, jobTitle: app.jobTitle, status: app.status, savedAt: new Date().toISOString() });
  await local.set('recent', recent.slice(0, 5));
}

async function markCaptured(key) {
  if (!key) return;
  const captured = await local.get('captured', {});
  const now = Date.now();
  for (const [k, t] of Object.entries(captured)) if (now - t > CAPTURED_TTL_MS) delete captured[k];
  captured[key] = now;
  await local.set('captured', captured);
}
async function wasCaptured(key) {
  if (!key) return false;
  const t = (await local.get('captured', {}))[key];
  return !!t && Date.now() - t < CAPTURED_TTL_MS;
}

// ------------------------------------------------------------------ badge & toasts
async function updateBadge() {
  const [token, outbox, review] = await Promise.all([local.get('authToken', null), local.get('outbox', []), local.get('pendingReview', [])]);
  let text = '';
  let color = '#4338CA';
  if (!token) { text = '!'; color = '#B54708'; }
  else if (review.length) { text = String(review.length); color = '#B54708'; }
  else if (outbox.length) { text = String(outbox.length); color = '#667085'; }
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
}

/** After an automatic capture, open the dashboard next to the job tab (unless the user turned it off in the popup). */
async function openDashboardFor(app, tabId) {
  try {
    if (!app?.id || !(await local.get('openDashboard', true))) return;
    const tab = tabId != null ? await chrome.tabs.get(tabId).catch(() => null) : null;
    if (tab?.url && tab.url.startsWith(DASHBOARD_URL)) return; // already on the dashboard
    await chrome.tabs.create({
      url: `${DASHBOARD_URL}/?saved=${app.id}`, active: true,
      ...(tab ? { index: tab.index + 1, windowId: tab.windowId, openerTabId: tab.id } : {}),
    });
  } catch { /* never let a tab problem break capturing */ }
}

/** Show the toast once, in the top-level page (application forms are often inside iframes). */
function toast(tabId, msg) {
  if (tabId == null) return;
  chrome.tabs.sendMessage(tabId, { type: 'TOAST', ...msg }, { frameId: 0 }).catch(() => {});
}

// ------------------------------------------------------------------ automatic capture
// Cross-tab matching key: named boards match by platform (e.g. Indeed job page -> smartapply tab);
// company career sites only match the same website, never another one.
const startKey = (p) => (p.platform === 'CAREER_PAGE' || p.platform === 'OTHER' ? `site:${p.sourceSite || hostOf(p.jobUrl)}` : p.platform);

const isBoard = (p) => !!p?.platform && !['CAREER_PAGE', 'OTHER'].includes(p.platform);
const ORIGIN_SAME_TAB_MS = 15 * 60 * 1000;  // Apply on a board, then this same tab went to the company's site
const ORIGIN_OPENER_MS = 10 * 60 * 1000;    // the company's site was opened from a board tab

async function onApplyStarted(payload, tabId, frameId = 0) {
  // The application form is often an iframe (an embedded Greenhouse/Lever/Workable form): it knows nothing about the job.
  // The page that contains it does, so ask the top page for its details and let those win.
  if (frameId) {
    try {
      const top = await chrome.tabs.sendMessage(tabId, { type: 'EXTRACT' }, { frameId: 0 });
      if (top && (top.jobTitle || top.companyName)) {
        const { platform, jobPage } = payload;
        payload = { ...merge(top, payload), platform, jobPage: top.isJobPage ?? jobPage };
      }
    } catch { /* the top page has no tracker running: keep what the frame knows */ }
  }
  log('Apply/Submit click seen', `${payload.sourceSite || hostOf(payload.jobUrl) || '?'} · role: ${payload.jobTitle || 'not read'} · company: ${payload.companyName || 'not read'}`);
  const entry = { payload, at: Date.now(), tabId };
  // one at a time: two tabs clicking Apply together must not overwrite each other's record
  startQueue = startQueue.then(async () => {
    const byTab = await session.get('startedByTab', {});
    // Applying on a company's website after clicking Apply on a job board: keep the board's listing, it knows the role and company.
    if (!isBoard(payload)) {
      const prev = byTab[tabId];
      let origin = null;
      if (prev && Date.now() - prev.at < ORIGIN_SAME_TAB_MS) origin = isBoard(prev.payload) ? prev.payload : prev.origin || null;
      if (!origin) {
        const opener = (await chrome.tabs.get(tabId).catch(() => null))?.openerTabId;
        const o = opener != null ? byTab[opener] : null;
        if (o && Date.now() - o.at < ORIGIN_OPENER_MS) origin = isBoard(o.payload) ? o.payload : o.origin || null;
      }
      if (origin) entry.origin = origin;
    }
    const byPlatform = await session.get('startedByPlatform', {});
    // A later click on a page that knows nothing about the job (the steps of Indeed's apply flow, a "Submit" on a form page)
    // must not wipe out what the earlier Apply click on the job page captured: keep those details.
    if (!payload.jobTitle && !payload.companyName) {
      const fresh = (e) => e && Date.now() - e.at < STARTED_TTL_MS && (e.payload?.jobTitle || e.payload?.companyName);
      const prior = [byTab[tabId], byPlatform[startKey(payload)]].find(fresh);
      if (prior) {
        entry.payload = { ...merge(prior.payload, payload), platform: prior.payload.platform || payload.platform, jobPage: prior.payload.jobPage };
        if (!entry.origin && prior.origin) entry.origin = prior.origin;
        log('Kept earlier job details', `${prior.payload.jobTitle || 'role not read'} · ${prior.payload.companyName || 'company not read'}`);
      }
    }
    byTab[tabId] = entry;
    byPlatform[startKey(entry.payload)] = entry;
    await chrome.storage.session.set({ startedByTab: byTab, startedByPlatform: byPlatform });
  }).catch(() => {});
  await startQueue;
}
let startQueue = Promise.resolve();

async function findStart(tabId, payload) {
  const now = Date.now();
  const byTab = (await session.get('startedByTab', {}))[tabId];
  if (byTab && now - byTab.at < STARTED_TTL_MS) return byTab;
  const byPlatform = (await session.get('startedByPlatform', {}))[startKey(payload)];
  if (byPlatform && now - byPlatform.at < STARTED_TTL_MS) return byPlatform;
  return null;
}

const WEAK_WINDOW_MS = 30 * 60 * 1000;

/**
 * A company's own site opened from a job board ("Apply on company website") is a new tab in which nothing was clicked yet.
 * Its opener tab's recent Apply click on the board is what links the two, so the tab counts as "in the middle of applying".
 */
async function boardStartViaOpener(tabId) {
  if (tabId == null) return null;
  const opener = (await chrome.tabs.get(tabId).catch(() => null))?.openerTabId;
  if (opener == null) return null;
  const o = (await session.get('startedByTab', {}))[opener];
  if (!o || Date.now() - o.at > ORIGIN_OPENER_MS) return null;
  const board = isBoard(o.payload) ? o.payload : o.origin || null;
  return board ? { payload: board, at: o.at, tabId, origin: board } : null;
}

/** @returns {Promise<boolean>} whether the candidate was accepted (so the page can stop re-reporting it) */
// Signals for the same job are handled one after another (never at the same time, never dropped): the second one finds the job
// already saved and is skipped, but if the first was declined (e.g. it needed an Apply click) the second still gets its chance.
const submitQueues = new Map();
async function onSubmitCandidate(strength, current, tabId, opts = {}) {
  const lock = current.externalJobId ? `${current.platform}:${current.externalJobId}` : jobKey(current);
  const previous = lock ? submitQueues.get(lock) : null;
  const run = (async () => {
    if (previous) await previous.catch(() => {});
    return processSubmit(strength, current, tabId, opts);
  })();
  if (lock) {
    submitQueues.set(lock, run);
    run.catch(() => {}).finally(() => { if (submitQueues.get(lock) === run) submitQueues.delete(lock); });
  }
  return run;
}

async function processSubmit(strength, current, tabId, opts = {}) {
  let started = await findStart(tabId, current);
  if (strength === 'weak' && (!started || started.tabId !== tabId)) {
    const viaOpener = await boardStartViaOpener(tabId);
    if (viaOpener) { started = viaOpener; log('Linked to a job board', 'this tab was opened from a board listing you clicked Apply on'); }
  }
  if (opts.requireStart) {
    // Proof from a page state (e.g. the job's Apply button now says "Applied") only counts for a job the user clicked Apply on.
    const same = started && (
      (started.payload.externalJobId && started.payload.externalJobId === current.externalJobId)
      || (started.payload.jobUrl && started.payload.jobUrl === current.jobUrl));
    if (!same) return false;
  }
  if (strength === 'weak') {
    // Text on a page ("thank you for applying") is only proof if the user clicked Apply/Submit in THIS tab shortly before.
    if (!started || started.tabId !== tabId || Date.now() - started.at > WEAK_WINDOW_MS) {
      log('Confirmation text ignored', 'no Apply/Submit click was seen in this tab in the last 30 minutes');
      return false;
    }
  }
  log('Confirmation seen', `${strength} signal on ${current.sourceSite || hostOf(current.jobUrl) || '?'}`);

  // The Apply click happened on the job page, so its details beat the confirmation page's,
  // unless they clearly describe different jobs.
  // A click made on a page that isn't a real job posting (e.g. Naukri's "Recommended jobs" list) says nothing about the job.
  const usableStart = started && started.payload.jobPage !== false;
  const sameJob = !started || !started.payload.externalJobId || !current.externalJobId
    || started.payload.externalJobId === current.externalJobId;
  // "authoritative" = read from the site's own confirmation message ("Applied to <role>"): it beats the earlier page's guess,
  // while the job page still supplies what the confirmation lacks (link, job ID, location, description).
  let payload = sameJob && usableStart
    ? (current.authoritative ? merge(current, started.payload) : merge(started.payload, current))
    : current;
  // Finished on the company's own site after starting from a job board: save it as that board's listing (so the board's own
  // "Did you apply?" prompt later finds it already tracked), with the board's role/company and the company site as fallback.
  if (started?.origin && !isBoard(payload)) {
    const o = started.origin;
    payload = {
      ...payload,
      platform: o.platform, sourceSite: o.sourceSite || null,
      externalJobId: o.externalJobId || null, jobUrl: o.jobUrl || payload.jobUrl,
      jobTitle: o.jobTitle || payload.jobTitle, companyName: o.companyName || payload.companyName,
      location: o.location || payload.location, jobType: o.jobType || payload.jobType,
      jobDescription: o.jobDescription || payload.jobDescription,
    };
    log('Finished on the company site', `matched to the ${o.platform} listing: ${o.jobTitle || 'role not read'} · ${o.companyName || 'company not read'}`);
  }
  payload.platform = payload.platform || current.platform;

  const key = jobKey(payload);
  if (await wasCaptured(key)) {
    log('Skipped: already saved', 'this job was already saved in the last 24 hours');
    return true;
  }

  // Not remembered as "captured" yet: that only happens after a successful save, so a signed-out or failed attempt can be retried.
  if (!(await local.get('authToken', null))) {
    await addPendingReview(payload, 'signed_out');
    log('NOT saved: extension is signed out', 'sign in on the dashboard; this application will then be saved automatically');
    toast(tabId, { title: 'Application detected', body: 'Sign in to Job Tracker (open the dashboard) and it will be saved automatically.' });
    return true;
  }
  const result = await saveApplication(payload, { captureSource: 'EXTENSION_AUTO' });
  log(`Save result: ${result.outcome}`, result.message || (result.application ? `${result.application.jobTitle} · ${result.application.companyName}` : ''));
  if (['saved', 'promoted', 'duplicate', 'queued'].includes(result.outcome)) await markCaptured(key);
  const partial = !payload.companyName || !payload.jobTitle;
  const what = partial
    ? (payload.sourceSite || hostOf(payload.jobUrl) || 'this job')
    : `${payload.jobTitle} · ${payload.companyName}`;
  if (result.outcome === 'saved' || result.outcome === 'promoted') {
    openDashboardFor(result.application, tabId);
    toast(tabId, {
      title: 'Saved to Job Tracker',
      body: partial ? `${what}: we saved the link and will fill in the role and company.` : what,
      link: `${DASHBOARD_URL}/applications/${result.application.id}`, linkText: 'View application',
    });
  } else if (result.outcome === 'duplicate') {
    toast(tabId, { title: 'Already tracked', body: what, link: `${DASHBOARD_URL}/applications/${result.existingId}`, linkText: 'View application' });
  } else if (result.outcome === 'queued') {
    toast(tabId, { title: 'Saved offline', body: `${what}. It'll sync when the connection is back.` });
  } else {
    await addPendingReview(payload, 'error');
    toast(tabId, { title: 'Couldn’t save automatically', body: 'Click the Job Tracker icon to review and save it.' });
  }
  await updateBadge();
  return true;
}

/** Applications the extension saw while it was signed out are saved as soon as it is signed in. */
async function saveDetectedWhileSignedOut() {
  const pending = (await local.get('pendingReview', [])).filter((p) => p.reason === 'signed_out');
  for (const item of pending) {
    const result = await saveApplication(item.payload, { captureSource: 'EXTENSION_AUTO' });
    log(`Saved after sign-in: ${result.outcome}`, `${item.payload.jobTitle || 'role not read'} · ${item.payload.companyName || item.payload.sourceSite || ''}`);
    if (['saved', 'promoted', 'duplicate', 'queued'].includes(result.outcome)) {
      await markCaptured(jobKey(item.payload));
      await local.set('pendingReview', (await local.get('pendingReview', [])).filter((r) => r.id !== item.id));
    }
  }
  await updateBadge();
}

async function addPendingReview(payload, reason) {
  const list = (await local.get('pendingReview', [])).filter((p) => jobKey(p.payload) !== jobKey(payload));
  list.unshift({ id: crypto.randomUUID(), payload, reason, detectedAt: new Date().toISOString() });
  await local.set('pendingReview', list.slice(0, 10));
  await updateBadge();
}

// ------------------------------------------------------------------ message router
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    switch (msg?.type) {
      case 'SET_AUTH': {
        // Only the dashboard bridge may hand us a token.
        if (!sender.url || new URL(sender.url).origin !== new URL(DASHBOARD_URL).origin) throw new Error('Forbidden');
        // Replace any previous account completely, and learn who the token belongs to from the server (not from the page).
        // Keep only jobs detected while NOBODY was signed in: they belong to whoever signs in next. Anything held for a
        // previous account (save errors, review items) is dropped so it can never leak into another account.
        const held = (await local.get('pendingReview', [])).filter((r) => r.reason === 'signed_out');
        await chrome.storage.local.set({ authToken: msg.token, user: null, authState: 'signed_in', recent: [], pendingReview: held });
        try {
          const me = await api('/me');
          if (me.ok) await local.set('user', { id: me.data.id, name: me.data.name, email: me.data.email });
        } catch { /* offline: the label fills in on the next sync */ }
        log('Signed in', (await local.get('user', null))?.email || 'account');
        await updateBadge();
        flushOutbox();
        saveDetectedWhileSignedOut();
        return { ok: true };
      }
      case 'CLEAR_AUTH': {
        if (!sender.url || new URL(sender.url).origin !== new URL(DASHBOARD_URL).origin) throw new Error('Forbidden');
        log('Signed out', 'the dashboard signed out');
        await signOut('signed_out');
        return { ok: true };
      }
      case 'GET_ACCOUNT':
        return { email: (await local.get('user', null))?.email ?? null, signedIn: !!(await local.get('authToken', null)) };
      case 'SIGN_OUT':
        await signOut('signed_out');
        return { ok: true };
      case 'APPLY_STARTED':
        await onApplyStarted(msg.payload, sender.tab?.id, sender.frameId);
        return { ok: true };
      case 'SUBMIT_CANDIDATE':
        return { ok: true, accepted: await onSubmitCandidate(msg.strength, msg.payload, sender.tab?.id, { requireStart: !!msg.requireStart }) };
      case 'LOG':
        log(String(msg.event || 'Page note').slice(0, 80), `${hostOf(sender.tab?.url) || '?'} · ${String(msg.detail || '').slice(0, 200)}`);
        return { ok: true };
      case 'IS_ARMED': {
        const e = (await session.get('startedByTab', {}))[sender.tab?.id];
        return { ok: true, armed: (!!e && Date.now() - e.at < WEAK_WINDOW_MS) || !!(await boardStartViaOpener(sender.tab?.id)) };
      }
      case 'DIAG':
        log(String(msg.event || 'Page note').slice(0, 80), msg.detail || '');
        return { ok: true };

      // ---- popup
      case 'GET_STATE': {
        const [token, user, authState, outbox, recent, pendingReview, debugLog] = await Promise.all([
          local.get('authToken', null), local.get('user', null), local.get('authState', 'signed_out'),
          local.get('outbox', []), local.get('recent', []), local.get('pendingReview', []), local.get('debugLog', []),
        ]);
        let online = null;
        if (token) {
          try { online = (await api('/me')).ok; } catch { online = false; }
        }
        return { version: chrome.runtime.getManifest().version, signedIn: !!(await local.get('authToken', null)), user, authState: token ? 'signed_in' : authState, online,
          outboxCount: outbox.length, recent, pendingReview, debugLog };
      }
      case 'LOOKUP': {
        const p = msg.payload;
        try {
          const res = await api('/applications/lookup', { query: { platform: p.platform, externalJobId: p.externalJobId, jobUrl: p.jobUrl } });
          return res.ok ? res.data : { match: null };
        } catch { return { match: null, offline: true }; }
      }
      case 'SAVE_APPLICATION': {
        const result = await saveApplication(msg.payload, {
          status: msg.status || 'APPLIED', captureSource: 'EXTENSION_MANUAL', allowDuplicate: !!msg.allowDuplicate,
        });
        if (['saved', 'promoted', 'queued'].includes(result.outcome)) await markCaptured(jobKey(msg.payload));
        if (msg.reviewId && ['saved', 'promoted', 'queued', 'duplicate'].includes(result.outcome)) {
          await local.set('pendingReview', (await local.get('pendingReview', [])).filter((r) => r.id !== msg.reviewId));
        }
        await updateBadge();
        return result;
      }
      case 'UNDO_SAVE': {
        const res = await api(`/applications/${msg.id}`, { method: 'DELETE' });
        if (res.ok) await local.set('recent', (await local.get('recent', [])).filter((r) => r.id !== msg.id));
        return { ok: res.ok };
      }
      case 'DISMISS_REVIEW':
        await local.set('pendingReview', (await local.get('pendingReview', [])).filter((r) => r.id !== msg.id));
        await updateBadge();
        return { ok: true };
      case 'RETRY_OUTBOX':
        await flushOutbox();
        return { ok: true, outboxCount: (await local.get('outbox', [])).length };
      default:
        throw new Error(`Unknown message type: ${msg?.type}`);
    }
  })()
    .then((data) => sendResponse(data))
    .catch((err) => sendResponse({ ok: false, error: String(err?.message || err) }));
  return true; // async response
});

log('Extension started', 'version ' + chrome.runtime.getManifest().version);

chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  // After an update/reload, forget "already captured" marks left by earlier versions (they could block a retry for 24 h).
  if (reason === 'update') await chrome.storage.local.remove('captured');
  await updateBadge();
  if (reason === 'install') chrome.tabs.create({ url: `${DASHBOARD_URL}/login?from=extension` });
});
chrome.runtime.onStartup.addListener(() => { updateBadge(); flushOutbox(); });
chrome.tabs.onRemoved.addListener(async (tabId) => {
  const byTab = await session.get('startedByTab', {});
  if (byTab[tabId]) { delete byTab[tabId]; await session.set('startedByTab', byTab); }
});
