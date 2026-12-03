const form = document.getElementById('shorten-form');
const urlInput = document.getElementById('url');
const aliasInput = document.getElementById('alias');
const expiryInput = document.getElementById('expiry');
const submitButton = document.getElementById('submit-button');
const resultPanel = document.getElementById('result-panel');
const errorBox = document.getElementById('form-error');
const shortUrl = document.getElementById('short-url');
const HISTORY_KEY = 'linkora.history.v1';
let activeCode = null;
let toastTimer;

function readHistory() {
  try { const value = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); return Array.isArray(value) ? value : []; }
  catch { return []; }
}
function writeHistory(items) { localStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, 12))); }
function toast(message) {
  const node = document.getElementById('toast'); node.textContent = message; node.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => node.classList.remove('show'), 2400);
}
function showError(message) { errorBox.textContent = message; errorBox.hidden = false; resultPanel.hidden = true; }
function clearError() { errorBox.hidden = true; errorBox.textContent = ''; }
function safeDate(value) { if (!value) return 'Never'; const date = new Date(value); return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString(); }
function saveLink(item) { const items = readHistory().filter(entry => entry.code !== item.code); items.unshift(item); writeHistory(items); renderHistory(); }
function renderHistory() {
  const list = document.getElementById('history-list'); const items = readHistory(); list.replaceChildren();
  if (!items.length) {
    const empty = document.createElement('div'); empty.className = 'empty-state';
    const icon = document.createElement('div'); icon.className = 'empty-graphic'; icon.textContent = '↗';
    const title = document.createElement('strong'); title.textContent = 'No links yet';
    const text = document.createElement('span'); text.textContent = 'Your newly created links will appear here.';
    empty.append(icon, title, text); list.append(empty); return;
  }
  items.forEach(item => {
    const row = document.createElement('article'); row.className = 'history-item';
    const icon = document.createElement('div'); icon.className = 'history-icon'; icon.textContent = '↗';
    const details = document.createElement('div'); details.className = 'history-details';
    const short = document.createElement('a'); short.href = item.short_url; short.target = '_blank'; short.rel = 'noopener noreferrer'; short.textContent = item.short_url;
    const original = document.createElement('span'); original.textContent = item.original_url; original.title = item.original_url;
    details.append(short, original);
    const created = document.createElement('span'); created.className = 'history-date'; created.textContent = safeDate(item.created_at);
    const actions = document.createElement('div'); actions.className = 'history-actions';
    const copy = document.createElement('button'); copy.type = 'button'; copy.textContent = 'Copy'; copy.addEventListener('click', () => copyText(item.short_url));
    const stats = document.createElement('button'); stats.type = 'button'; stats.textContent = 'Stats'; stats.addEventListener('click', () => openAnalytics(item.code));
    actions.append(copy, stats); row.append(icon, details, created, actions); list.append(row);
  });
}
async function copyText(value) {
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(value);
    else { const temp = document.createElement('textarea'); temp.value = value; temp.style.position = 'fixed'; temp.style.opacity = '0'; document.body.append(temp); temp.select(); const ok = document.execCommand('copy'); temp.remove(); if (!ok) throw new Error('Copy failed'); }
    toast('Link copied to clipboard');
  } catch { toast('Could not copy automatically. Select and copy the link.'); }
}

form.addEventListener('submit', async event => {
  event.preventDefault(); clearError();
  const url = urlInput.value.trim();
  if (!url) return showError('Please enter the destination URL.');
  if (!/^https?:\/\//i.test(url)) return showError('Your URL must start with http:// or https://.');
  const payload = { url };
  if (aliasInput.value.trim()) payload.alias = aliasInput.value.trim();
  if (expiryInput.value) payload.expires_in_hours = Number(expiryInput.value);
  submitButton.disabled = true; submitButton.classList.add('loading'); submitButton.querySelector('.button-label').textContent = 'Creating your link…';
  try {
    const response = await fetch('/api/shorten', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    const data = await response.json();
    if (!response.ok) return showError(data.error || 'We could not create that link. Please try again.');
    activeCode = data.code; shortUrl.textContent = data.short_url; shortUrl.href = data.short_url;
    document.getElementById('open-link').href = data.short_url;
    resultPanel.hidden = false;
    saveLink({ code: data.code, short_url: data.short_url, original_url: data.original_url, created_at: new Date().toISOString(), expires_at: data.expires_at });
    resultPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    toast('Your short link is ready');
  } catch { showError('Network error. Check your connection and try again.'); }
  finally { submitButton.disabled = false; submitButton.classList.remove('loading'); submitButton.querySelector('.button-label').textContent = 'Create short link'; }
});

document.getElementById('copy-button').addEventListener('click', () => copyText(shortUrl.href));
document.getElementById('view-analytics').addEventListener('click', () => { if (activeCode) openAnalytics(activeCode); });
document.getElementById('clear-url').addEventListener('click', () => { urlInput.value = ''; urlInput.focus(); });
document.getElementById('clear-history').addEventListener('click', () => { writeHistory([]); renderHistory(); toast('Recent links cleared from this browser'); });

function openAnalytics(code) {
  const modal = document.getElementById('analytics-modal'); modal.hidden = false; document.body.classList.add('modal-open');
  document.getElementById('analytics-title').textContent = `Analytics · ${code}`;
  document.getElementById('analytics-original').textContent = 'Loading link performance…';
  document.getElementById('total-clicks').textContent = '—';
  document.getElementById('created-date').textContent = '—'; document.getElementById('expiry-date').textContent = '—';
  document.getElementById('click-chart').textContent = 'Loading…'; document.getElementById('referrer-list').textContent = 'Loading…';
  fetch(`/api/stats/${encodeURIComponent(code)}`).then(async response => {
    const data = await response.json(); if (!response.ok) throw new Error(data.error || 'Unable to load analytics');
    document.getElementById('analytics-original').textContent = data.original_url;
    document.getElementById('total-clicks').textContent = data.total_clicks.toLocaleString();
    document.getElementById('created-date').textContent = safeDate(data.created_at);
    document.getElementById('expiry-date').textContent = safeDate(data.expires_at);
    renderChart(data.clicks_by_day || []); renderReferrers(data.top_referrers || []);
  }).catch(error => { document.getElementById('analytics-original').textContent = error.message; document.getElementById('click-chart').textContent = 'Analytics unavailable.'; });
}
function renderChart(days) {
  const node = document.getElementById('click-chart'); node.replaceChildren();
  if (!days.length) { node.textContent = 'No click activity yet. Share your link to start collecting insights.'; return; }
  const sorted = [...days].sort((a, b) => a.day.localeCompare(b.day)); const max = Math.max(1, ...sorted.map(item => item.clicks));
  const chart = document.createElement('div'); chart.className = 'bars';
  sorted.forEach(item => { const col = document.createElement('div'); col.className = 'bar-column'; const bar = document.createElement('div'); bar.className = 'bar'; bar.style.height = `${Math.max(5, item.clicks / max * 100)}%`; bar.title = `${item.clicks} clicks · ${item.day}`; const label = document.createElement('small'); label.textContent = new Date(`${item.day}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); col.append(bar, label); chart.append(col); }); node.append(chart);
}
function renderReferrers(items) {
  const node = document.getElementById('referrer-list'); node.replaceChildren();
  if (!items.length) { node.textContent = 'No referrer data yet.'; return; }
  const total = items.reduce((sum, item) => sum + item.clicks, 0) || 1;
  items.forEach(item => { const row = document.createElement('div'); row.className = 'referrer-row'; const label = document.createElement('span'); label.textContent = item.referrer; label.title = item.referrer; const count = document.createElement('strong'); count.textContent = `${item.clicks} · ${Math.round(item.clicks / total * 100)}%`; row.append(label, count); node.append(row); });
}
function closeAnalytics() { document.getElementById('analytics-modal').hidden = true; document.body.classList.remove('modal-open'); }
document.getElementById('close-modal').addEventListener('click', closeAnalytics);
document.getElementById('analytics-modal').addEventListener('click', event => { if (event.target.id === 'analytics-modal') closeAnalytics(); });
document.addEventListener('keydown', event => { if (event.key === 'Escape') closeAnalytics(); });
renderHistory();
