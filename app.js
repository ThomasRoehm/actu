const state = { data: null, group: 'Tech', loading: false, newsError: false };
const renderCache = { sources: null, feed: null };
let cachedView;
const rowSignatures = new WeakMap();
let newsVersion = 0;
const tabs = [...document.querySelectorAll('[data-group]')];
const byId = (id) => document.getElementById(id);
const dateFormat = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
const clockFormat = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' });
const safeUrl = (value) => { try { const url = new URL(value); return typeof value === 'string' && ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : null; } catch { return null; } };

function validSource(source) {
  return source && typeof source.id === 'string' && /^[a-z0-9-]+$/.test(source.id) && typeof source.name === 'string' && ['BD', 'Sport', 'Tech'].includes(source.group) && !!safeUrl(source.url);
}
function validArticle(article) {
  return article && typeof article.source === 'string' && typeof article.title === 'string' && !!safeUrl(article.url) && Number.isFinite(Date.parse(article.publishedAt));
}
function icon(source) {
  const wrapper = document.createElement('span');
  wrapper.className = 'site-icon';
  wrapper.setAttribute('aria-hidden', 'true');
  wrapper.textContent = source.name.charAt(0);
  const image = document.createElement('img');
  const path = source.icon || `icons/${source.id}.png`;
  if (!/^icons\/[a-z0-9-]+\.(png|jpg)$/.test(path)) return wrapper;
  image.src = path;
  image.width = image.height = 18;
  image.decoding = 'async';
  image.alt = '';
  image.loading = 'lazy';
  image.addEventListener('error', () => image.remove(), { once: true });
  wrapper.append(image);
  return wrapper;
}

function relativeTime(date) {
  const minutes = Math.max(0, Math.floor((Date.now() - date.getTime()) / 60000));
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h`;
}

function renderSources(sources, counts, revision) {
  const dialog = byId('sources-dialog');
  if (!dialog.open) return;
  const key = `${revision}:${state.newsError}`;
  if (renderCache.sources === key) return;
  renderCache.sources = key;
  const container = byId('sources-list');
  const active = document.activeElement;
  const focusedUrl = container.contains(active) ? active.href : null;
  const scrollTop = dialog.scrollTop;
  let replacement;
  const list = document.createDocumentFragment();
  if (!sources.length) {
    const message = state.newsError ? 'Impossible de charger les sources.' : state.data ? 'Aucune source disponible.' : 'Chargement des sources…';
    list.append(element('p', 'empty', message));
  }
  for (const source of sources) {
    const row = element('a', 'source-row');
    row.href = safeUrl(source.url);
    if (row.href === focusedUrl) replacement = row;
    row.target = '_blank';
    row.rel = 'noopener noreferrer';
    const description = element('span', 'source-description', source.name);
    description.append(element('small', '', `${source.group} · ${source.language === 'en' ? 'Anglais' : 'Français'}`));
    const count = counts.get(source.id) || 0;
    const status = element('span', `source-status${source.ok ? '' : ' failed'}`, source.ok ? (count ? `${count} article${count > 1 ? 's' : ''}` : 'Aucune nouveauté') : 'Collecte indisponible');
    if (!source.ok) status.title = source.error || 'Réessai à la prochaine collecte';
    row.append(icon(source), description, status);
    list.append(row);
  }
  container.replaceChildren(list);
  replacement?.focus({ preventScroll: true });
  if (dialog.scrollTop !== scrollTop) dialog.scrollTop = scrollTop;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function articleLink(entry, sources, previous) {
  const { article, date, day } = entry;
  const source = sources.get(article.source);
  const key = safeUrl(article.url);
  const signature = JSON.stringify([article, source.name, source.icon, source.group, day]);
  const existing = previous.get(key);
  if (existing && rowSignatures.get(existing) === signature) return existing;
  const link = element('a', 'article');
  link.dataset.key = key;
  rowSignatures.set(link, signature);
  link.href = key;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  const time = element('time', 'article-time', source.group === 'BD' ? day : clockFormat.format(date));
  time.dateTime = article.publishedAt;
  link.title = `${source.name} · ${date.toLocaleString('fr-FR')} · Nouvel onglet`;
  const metadata = element('div', 'article-metadata');
  metadata.append(icon(source), element('span', 'article-source', source.name), time);
  link.append(metadata, element('span', 'article-title', article.title));
  return link;
}

async function fetchData() {
  const response = await fetch('data/articles.json', { cache: 'no-cache', credentials: 'omit', redirect: 'error', signal: AbortSignal.timeout(20000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function readingPosition() {
  const focused = document.activeElement?.closest('#feed .article');
  const visible = [];
  if (scrollY > 0) {
    const rows = byId('feed').querySelectorAll('.article');
    // Les lignes se succèdent verticalement : chercher la première visible.
    let start = 0;
    let end = rows.length;
    while (start < end) {
      const middle = Math.floor((start + end) / 2);
      if (rows[middle].getBoundingClientRect().bottom <= 0) start = middle + 1;
      else end = middle;
    }
    for (let index = start; index < rows.length; index++) {
      const row = rows[index];
      const box = row.getBoundingClientRect();
      if (box.top >= innerHeight) break;
      visible.push({ key: row.dataset.key, top: box.top });
    }
  }
  return { visible, top: scrollY, focus: focused?.dataset.key };
}

function restorePosition(position) {
  if (!position || (!position.visible.length && !position.focus && scrollY === position.top)) return;
  const rows = new Map([...byId('feed').querySelectorAll('.article')].map(row => [row.dataset.key, row]));
  if (position.focus && document.activeElement === document.body) rows.get(position.focus)?.focus({ preventScroll: true });
  const anchor = position.visible.find(item => rows.has(item.key));
  const top = anchor ? scrollY + rows.get(anchor.key).getBoundingClientRect().top - anchor.top : position.top;
  if (Math.abs(scrollY - top) > 1) scrollTo({ top, behavior: 'instant' });
}

// Recalculer aux changements de données, à minuit ou à la prochaine
// publication/expiration : un clic d’onglet ne retrie pas toute la sélection.
function viewModel(now) {
  const version = newsVersion;
  if (cachedView?.version === version && now >= cachedView.time && now < cachedView.until) return cachedView;
  const sources = new Map((state.data?.sources || []).map(source => [source.id, source]));
  const midnight = new Date(now);
  midnight.setHours(24, 0, 0, 0);
  let until = midnight.getTime();
  const today = new Date(now).toLocaleDateString('fr-FR');
  const counts = { BD: 0, Sport: 0, Tech: 0 };
  const groups = { BD: [], Sport: [], Tech: [] };
  const sourceCounts = new Map();
  for (const article of state.data?.articles || []) {
    const source = sources.get(article.source);
    if (!source) continue;
    const time = Date.parse(article.publishedAt);
    if (time > now) { until = Math.min(until, time); continue; }
    if (source.group !== 'BD') {
      const expires = time + 48 * 3600000 + 1;
      if (expires <= now) continue;
      until = Math.min(until, expires);
    }
    const date = new Date(time);
    const day = date.toLocaleDateString('fr-FR');
    groups[source.group].push({ article, date, day });
    sourceCounts.set(source.id, (sourceCounts.get(source.id) || 0) + 1);
    if (day === today) counts[source.group]++;
  }
  for (const entries of Object.values(groups)) {
    entries.sort((a, b) => b.date - a.date);
  }
  return cachedView = { version, revision: (cachedView?.revision || 0) + 1, time: now, until, sources, sourceCounts, today, counts, groups };
}

function renderCollectionStatus(now, sources) {
  let message = '';
  if (state.data) {
    byId('source-count').textContent = sources.size;
    const generated = new Date(state.data.generatedAt);
    const age = relativeTime(generated);
    const updatedTime = byId('updated-time');
    if (updatedTime.textContent !== age) {
      updatedTime.textContent = age;
      byId('updated').setAttribute('aria-label', `Dernière collecte : ${age}`);
    }
    byId('updated').title = `Dernière collecte : ${generated.toLocaleString('fr-FR')}. Déclenchement demandé toutes les 10 minutes par cron-job.org, sous réserve des délais de GitHub Actions.`;
    const failed = state.data.sources.filter((source) => !source.ok).length;
    const stale = now - generated.getTime() > 3600000;
    message = [state.newsError ? 'Actualisation des actualités impossible. Les dernières données connues restent affichées ; réessai automatique.' : '', stale ? 'La collecte a du retard. Les actualités de plus de 48 heures sont masquées, sauf les dernières publications BD.' : '', failed ? `${failed} source${failed > 1 ? 's' : ''} temporairement indisponible${failed > 1 ? 's' : ''}. Détails dans « Sources » ; les articles sont conservés pendant 48 heures, sans expiration pour la dernière publication BD.` : ''].filter(Boolean).join(' ');
  } else if (state.newsError) {
    message = 'Impossible de charger les actualités. Réessai automatique.';
  }
  const notice = byId('notice');
  if (notice.textContent !== message) notice.textContent = message;
  notice.hidden = !message;
}

function render(preservePosition = true) {
  const position = preservePosition ? readingPosition() : null;
  try {
    const now = Date.now();
    const { sources, sourceCounts, today, counts, groups, revision } = viewModel(now);
    tabs.forEach((button) => {
      const group = button.dataset.group;
      button.querySelector('.tab-count').textContent = counts[group];
      button.setAttribute('aria-label', `${group} : ${counts[group]} publication${counts[group] === 1 ? '' : 's'} aujourd’hui`);
    });
    renderCollectionStatus(now, sources);
    renderSources(state.data?.sources || [], sourceCounts, revision);
    const feedKey = `${revision}:${state.group}:${!state.data && state.newsError}`;
    if (renderCache.feed === feedKey) return;
    renderCache.feed = feedKey;
    const entries = groups[state.group];
    const feed = byId('feed');
    const previous = new Map([...feed.querySelectorAll('.article')].map(row => [row.dataset.key, row]));
    const fragment = document.createDocumentFragment();
    const articleList = items => {
      const list = element('div', 'article-list');
      for (const entry of items) list.append(articleLink(entry, sources, previous));
      return list;
    };
    if (state.group === 'BD') {
      if (entries.length) fragment.append(articleList(entries));
    } else {
      const days = new Map();
      for (const entry of entries) {
        const { date, day } = entry;
        if (!days.has(day)) days.set(day, { date, articles: [] });
        days.get(day).articles.push(entry);
      }
      const yesterdayDate = new Date(now);
      yesterdayDate.setDate(yesterdayDate.getDate() - 1);
      const yesterday = yesterdayDate.toLocaleDateString('fr-FR');
      for (const [day, collection] of days) {
        const section = document.createElement('section');
        section.className = 'day-section';
        if (day === today || day === yesterday) {
          section.setAttribute('aria-label', day === today ? 'Aujourd’hui' : 'Hier');
        } else {
          const title = collection.date ? dateFormat.format(collection.date) : 'Date inconnue';
          const heading = element('h2', 'day-heading', title);
          heading.append(element('span', '', ` / ${collection.articles.length}`));
          section.append(heading);
        }
        section.append(articleList(collection.articles));
        fragment.append(section);
      }
    }
    if (!entries.length) {
      if (state.data) {
        const message = state.group === 'BD' ? 'Aucune publication BD disponible.' : 'Aucune nouveauté dans cette catégorie sur les dernières 48 heures.';
        fragment.append(element('div', 'empty', message));
      } else if (!state.newsError) {
        fragment.append(element('div', 'empty', 'Récupération de vos actualités…'));
      }
    }
    feed.replaceChildren(fragment);
  } finally {
    restorePosition(position);
  }
}

async function load() {
  if (state.loading) return;
  state.loading = true;
  byId('feed').setAttribute('aria-busy', 'true');
  try {
    const data = await fetchData();
    if (!Array.isArray(data.articles) || !Array.isArray(data.sources) || !Number.isFinite(Date.parse(data.generatedAt))) throw new Error('Données invalides');
    if (!data.sources.every(validSource) || !data.articles.every(validArticle)) throw new Error('Données invalides');
    if (JSON.stringify(state.data) !== JSON.stringify(data)) newsVersion++;
    state.data = data;
    state.newsError = false;
  } catch {
    state.newsError = true;
    if (!state.data) { byId('updated-time').textContent = '—'; byId('updated').setAttribute('aria-label', 'Connexion interrompue'); }
  } finally {
    state.loading = false;
    byId('feed').setAttribute('aria-busy', 'false');
    render();
  }
}

const toolbar = document.querySelector('.toolbar');
let lastScroll = scrollY;
window.addEventListener('scroll', () => {
  // Ignorer les petits mouvements et le rebond de Safari en bas de page.
  const bottom = document.documentElement.scrollHeight - innerHeight;
  const top = Math.max(0, Math.min(scrollY, bottom));
  if (top > 0 && Math.abs(top - lastScroll) < 6) return;
  toolbar.classList.toggle('is-hidden', top > toolbar.offsetHeight && top > lastScroll);
  lastScroll = top;
}, { passive: true });
toolbar.addEventListener('focusin', () => toolbar.classList.remove('is-hidden'));

tabs.forEach((button) => button.addEventListener('click', () => {
  if (state.group !== button.dataset.group) scrollTo({ top: 0, behavior: 'instant' });
  state.group = button.dataset.group;
  tabs.forEach((tab) => { const active = tab === button; tab.classList.toggle('active', active); tab.setAttribute('aria-pressed', String(active)); });
  render(false);
}));
byId('show-sources').addEventListener('click', ({ currentTarget }) => {
  // Safari ne donne pas forcément le focus au bouton lors d’un clic.
  currentTarget.focus({ preventScroll: true });
  byId('sources-dialog').showModal();
  render();
});
if (!('commandForElement' in HTMLButtonElement.prototype)) {
  byId('close-sources').addEventListener('click', () => byId('sources-dialog').close());
}
// Safari antérieur à closedby : seul un geste commencé ET terminé dehors ferme.
if (!('closedBy' in HTMLDialogElement.prototype)) {
  const dialog = byId('sources-dialog');
  let pressedOutside = false;
  const outside = (event) => {
    const box = dialog.getBoundingClientRect();
    return event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
  };
  dialog.addEventListener('pointerdown', (event) => { pressedOutside = outside(event); });
  dialog.addEventListener('pointerup', (event) => {
    if (pressedOutside && outside(event)) dialog.close();
    pressedOutside = false;
  });
  dialog.addEventListener('pointercancel', () => { pressedOutside = false; });
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
// Un retour par l’historique peut restaurer la page depuis le cache de Safari.
window.addEventListener('pageshow', (event) => { if (event.persisted && !document.hidden) load(); });
setInterval(() => { if (!document.hidden) render(); }, 60000);
setInterval(() => { if (!document.hidden) load(); }, 300000);
load();
