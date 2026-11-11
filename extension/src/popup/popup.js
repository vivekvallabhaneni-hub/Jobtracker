import { DASHBOARD_URL } from '../config.js';

// Data in this popup comes from arbitrary web pages, so it is only ever set via textContent / value (never innerHTML).
const view = document.getElementById('view');
const send = (msg) => chrome.runtime.sendMessage(msg);
const openTab = (path = '') => chrome.tabs.create({ url: DASHBOARD_URL + path });

/** Tiny element builder: h('div', {class: 'x', onClick}, 'text', child) */
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'class') el.className = v;
    else if (k === 'value') el.value = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}
// replaceChildren turns undefined/false into the TEXT "undefined"/"false", so drop empty slots first.
const render = (...nodes) => view.replaceChildren(...nodes.filter((n) => n != null && n !== false));

const PLATFORM = { LINKEDIN: 'LinkedIn', NAUKRI: 'Naukri', INDEED: 'Indeed', WELLFOUND: 'Wellfound', INSTAHYRE: 'Instahyre', CUTSHORT: 'Cutshort',
  GLASSDOOR: 'Glassdoor', INTERNSHALA: 'Internshala', FOUNDIT: 'Foundit', UNSTOP: 'Unstop', HIRIST: 'Hirist', IIMJOBS: 'iimjobs', APNA: 'Apna',
  CAREER_PAGE: 'company site', OTHER: 'this site' };
const where = (p) => ((p.platform === 'CAREER_PAGE' || p.platform === 'OTHER') && p.sourceSite ? p.sourceSite : PLATFORM[p.platform] || p.platform);
const STATUS = { SAVED: 'Saved', APPLIED: 'Applied', ASSESSMENT: 'Assessment', SHORTLISTED: 'Shortlisted', INTERVIEW: 'Interview', OFFER: 'Offer', REJECTED: 'Rejected', WITHDRAWN: 'Withdrawn', NO_RESPONSE: 'No response' };
const fmt = (iso) => new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(new Date(iso));

const checkIcon = () => {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('width', '22'); svg.setAttribute('height', '22'); svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none'); svg.setAttribute('stroke', '#085D3A'); svg.setAttribute('stroke-width', '2.4');
  svg.setAttribute('stroke-linecap', 'round'); svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(ns, 'path'); p.setAttribute('d', 'M5 12.5l4.5 4.5L19 7.5'); svg.append(p);
  return svg;
};

function appCard(a, statusLabel) {
  return h('div', { class: 'card' },
    h('span', { class: 'tile', 'aria-hidden': 'true' }, (a.companyName || '?').charAt(0).toUpperCase()),
    h('div', { class: 'grow' },
      h('div', { class: 'title' }, a.jobTitle || 'Untitled role'),
      h('div', { class: 'muted' }, [a.companyName, a.location].filter(Boolean).join(' · '))),
    statusLabel && h('span', { class: 'pill' }, statusLabel));
}

// ------------------------------------------------------------------ views
function signedOutView(expired) {
  render(
    h('h1', {}, expired ? 'Your session expired' : 'Track every application'),
    h('p', { class: 'muted' }, 'Sign in once on the Job Tracker website. The extension connects automatically and saves jobs as you apply.'),
    h('button', { class: 'btn btn-primary', type: 'button', onClick: () => openTab('/login?from=extension') }, 'Sign in'),
    h('button', { class: 'btn', type: 'button', onClick: () => openTab('/signup?from=extension') }, 'Create an account'));
}

function formView(payload, { heading, note, reviewId, onCancel } = {}) {
  const hasLink = !!payload.jobUrl;
  const optional = hasLink ? { placeholder: 'Optional: we’ll read it from the link' } : { required: true };
  const company = h('input', { value: payload.companyName || '', maxlength: '255', autocomplete: 'off', ...optional });
  const title = h('input', { value: payload.jobTitle || '', maxlength: '255', autocomplete: 'off', ...optional });
  const loc = h('input', { value: payload.location || '', maxlength: '255' });
  const jobType = h('select', {},
    h('option', { value: '' }, 'Not specified'),
    ...[['FULL_TIME', 'Full-time'], ['INTERNSHIP', 'Internship'], ['CONTRACT', 'Contract'], ['PART_TIME', 'Part-time']]
      .map(([v, l]) => h('option', { value: v, selected: payload.jobType === v }, l)));
  const saveAs = h('select', {}, h('option', { value: 'APPLIED' }, 'Applied'), h('option', { value: 'SAVED' }, 'Saved (not applied yet)'));
  const error = h('div', { class: 'note error', hidden: true });
  const submit = h('button', { class: 'btn btn-primary', type: 'submit' }, 'Save application');

  const form = h('form', {
    style: 'display:flex;flex-direction:column;gap:10px',
    onSubmit: async (e) => {
      e.preventDefault();
      submit.disabled = true; submit.textContent = 'Saving…'; error.hidden = true;
      const data = { ...payload, companyName: company.value.trim(), jobTitle: title.value.trim(), location: loc.value.trim(), jobType: jobType.value || null };
      const result = await send({ type: 'SAVE_APPLICATION', payload: data, status: saveAs.value, reviewId });
      submit.disabled = false; submit.textContent = 'Save application';
      handleSaveResult(result, data, saveAs.value, error);
    },
  },
  h('label', {}, 'Company', company),
  h('label', {}, 'Job title', title),
  h('div', { class: 'row' }, h('label', {}, 'Location', loc), h('label', {}, 'Job type', jobType)),
  h('label', {}, 'Save as', saveAs),
  error,
  submit,
  onCancel && h('button', { class: 'btn', type: 'button', onClick: onCancel }, reviewId ? 'Dismiss' : 'Cancel'));

  render(
    note && h('div', { class: `note ${note.kind || 'info'}` }, note.text),
    heading && h('h1', {}, heading),
    form);
  (company.value ? title : company).focus();
}

function handleSaveResult(result, data, status, errorEl) {
  switch (result?.outcome) {
    case 'saved':
    case 'promoted':
      return savedView(result.application, result.outcome === 'promoted');
    case 'queued':
      return render(
        h('div', { class: 'center' }, h('div', { class: 'check' }, checkIcon()), h('h1', {}, 'Saved offline')),
        h('p', { class: 'muted', style: 'text-align:center' }, "We'll sync it to your dashboard as soon as the connection is back."));
    case 'duplicate':
      return duplicateView(result.existing, data, status);
    case 'signed_out':
      return signedOutView(true);
    default:
      errorEl.textContent = result?.message || result?.error || 'Could not save. Please try again.';
      errorEl.hidden = false;
  }
}

function savedView(app, promoted) {
  const undo = h('button', {
    class: 'btn', type: 'button',
    onClick: async () => {
      undo.disabled = true;
      const r = await send({ type: 'UNDO_SAVE', id: app.id });
      if (r?.ok) init(); else { undo.disabled = false; undo.textContent = 'Undo failed'; }
    },
  }, 'Undo');
  render(
    h('div', { class: 'center' },
      h('div', { class: 'check' }, checkIcon()),
      h('h1', {}, promoted ? 'Marked as applied' : 'Application saved'),
      h('p', { class: 'muted' }, promoted ? 'You had saved this job earlier; it now shows as Applied.' : 'It’s in your dashboard now.')),
    appCard(app, STATUS[app.status]),
    (app.needsCompany || app.needsTitle) && h('div', { class: 'note info' },
      'We saved the job link and will fill in the role and company. You can also add them from the dashboard.'),
    h('div', { class: 'btns' },
      h('button', { class: 'btn', type: 'button', onClick: () => openTab(`/applications/${app.id}`) }, 'View / edit'),
      promoted ? h('span') : undo));
  loadRecent();
}

function duplicateView(existing, payload, status) {
  render(
    h('div', { class: 'note warn' }, h('div', {},
      h('div', { style: 'font-weight:600' }, 'You’ve already saved this job'),
      h('div', {}, existing?.applicationDate ? `Applied ${fmt(existing.applicationDate)} via ${where(existing)}.` : 'It’s already in your dashboard.'))),
    existing && appCard(existing, STATUS[existing.status]),
    h('button', { class: 'btn btn-primary', type: 'button', onClick: () => openTab(`/applications/${existing.id}`) }, 'View application'),
    h('button', {
      class: 'btn', type: 'button',
      onClick: async (e) => {
        e.target.disabled = true;
        const r = await send({ type: 'SAVE_APPLICATION', payload, status, allowDuplicate: true });
        handleSaveResult(r, payload, status, h('div'));
      },
    }, 'I’m re-applying, save as new'));
}

function noJobView(tab) {
  render(
    h('p', { class: 'muted' }, 'No job posting detected on this page. Open a job on LinkedIn, Naukri, Indeed or a company careers page.'),
    h('button', {
      class: 'btn', type: 'button',
      onClick: () => {
        let site = null;
        try { site = new URL(tab.url).hostname.replace(/^www\./, ''); } catch { /* not a web page */ }
        formView({ jobUrl: tab?.url, jobTitle: '', companyName: '', platform: 'CAREER_PAGE', sourceSite: site }, { heading: 'Add manually', onCancel: init });
      },
    }, 'Add this page manually'));
}

// ------------------------------------------------------------------ extraction
async function extractFromTab(tab) {
  if (!tab?.id || !/^https?:/.test(tab.url || '') || tab.url.startsWith(DASHBOARD_URL)) return null;
  try {
    // the top-level page's content script (it runs on every site)
    const r = await chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT' }, { frameId: 0 });
    if (r) return r;
  } catch { /* page opened before the extension was installed/reloaded, or a restricted page */ }
  try {
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['src/content/common.js'] });
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => window.JobTracker.genericExtract() });
    return { ...result, isJobPage: !!(result?.structured || result?.jobLike) };
  } catch {
    let host = null;
    try { host = new URL(tab.url).hostname.replace(/^www\./, ''); } catch { /* ignore */ }
    return { jobUrl: tab.url, jobTitle: tab.title, platform: 'OTHER', sourceSite: host, isJobPage: false };
  }
}

// ------------------------------------------------------------------ chrome
function setSync(kind, text) {
  const el = document.getElementById('sync');
  el.className = `sync ${kind}`;
  document.getElementById('sync-text').textContent = text;
}

function renderActivity(log = []) {
  const list = document.getElementById('activity-list');
  document.getElementById('activity-empty').hidden = log.length > 0;
  list.replaceChildren(...log.slice(0, 12).map((e) => {
    const bad = /NOT saved|ignored|error|Skipped/i.test(e.event);
    const good = /Save result: (saved|promoted|queued)|Saved after sign-in: (saved|promoted)|Signed in/i.test(e.event);
    return h('li', { class: bad ? 'bad' : good ? 'good' : '' },
      h('div', {}, h('strong', {}, e.event), ' ', h('span', { class: 'when' }, new Date(e.t).toLocaleTimeString())),
      e.detail && h('div', { class: 'muted' }, e.detail));
  }));
}

async function loadRecent() {
  const { recent = [] } = await send({ type: 'GET_STATE' });
  const box = document.getElementById('recent');
  const list = document.getElementById('recent-list');
  list.replaceChildren(...recent.slice(0, 3).map((r) =>
    h('li', {}, h('span', {}, `${r.companyName} · ${r.jobTitle}`), h('span', { class: 'subtle' }, fmt(r.savedAt)))));
  box.hidden = recent.length === 0;
}

async function init() {
  render(h('p', { class: 'muted' }, 'Loading…'));
  const state = await send({ type: 'GET_STATE' });
  document.getElementById('sign-out').hidden = !state.signedIn;
  renderActivity(state.debugLog);
  document.getElementById('version').textContent = state.version ? 'v' + state.version : '';
  const account = document.getElementById('account');
  account.hidden = !state.signedIn;
  if (state.signedIn) {
    account.replaceChildren('Saving to ', h('strong', {}, state.user?.email || 'your account'));
  }

  if (!state.signedIn) {
    setSync('warn', 'Signed out');
    document.getElementById('recent').hidden = true;
    return signedOutView(state.authState === 'expired');
  }
  if (state.online === false) setSync('warn', state.outboxCount ? `Offline · ${state.outboxCount} waiting` : 'Offline');
  else if (state.outboxCount) setSync('warn', `${state.outboxCount} waiting to sync`);
  else setSync('ok', 'Synced');
  loadRecent();

  // 1) Auto-detected applications that need a human to finish them.
  const review = state.pendingReview?.[0];
  if (review) {
    return formView(review.payload, {
      reviewId: review.id,
      note: { kind: 'warn', text: review.reason === 'missing_fields'
        ? 'We detected an application but couldn’t read every detail. Check and save it.'
        : 'We detected an application that wasn’t saved yet. Check and save it.' },
      onCancel: async () => { await send({ type: 'DISMISS_REVIEW', id: review.id }); init(); },
    });
  }

  // 2) The job on the current tab.
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const job = await extractFromTab(tab);
  if (!job || (!job.isJobPage && !job.structured && !job.jobLike)) return noJobView(tab);

  const lookup = await send({ type: 'LOOKUP', payload: job });
  if (lookup?.match) return duplicateView(lookup.match, job, 'APPLIED');

  formView(job, { note: { text: `Job detected on ${where(job)}. Check the details below.` } });
  view.append(h('p', { class: 'subtle' }, 'Tip: when you submit an application, we save it for you automatically. Use this for anything we miss.'));
}

const openAfter = document.getElementById('open-after');
chrome.storage.local.get('openDashboard').then(({ openDashboard }) => { openAfter.checked = openDashboard !== false; });
openAfter.addEventListener('change', () => chrome.storage.local.set({ openDashboard: openAfter.checked }));

document.getElementById('open-dashboard').addEventListener('click', (e) => { e.preventDefault(); openTab('/'); });
document.getElementById('sign-out').addEventListener('click', async () => { await send({ type: 'SIGN_OUT' }); init(); });
init();
