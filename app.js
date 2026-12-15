const state = { data: null, mangas: null, mangaError: false, mangaLoading: false, group: 'Tech', loading: false, newsError: false };
const renderCache = { sources: null, mangas: null, feed: null };
let cachedView;
const rowSignatures = new WeakMap();
const versions = { news: 0, mangas: 0 };
const tabs = [...document.querySelectorAll('[data-group]')];
const mangaSources = new Map([
  ['mangakatana', { id: 'mangakatana', name: 'MangaKatana' }],
  ['otl', { id: 'otl', name: 'OTL' }],
]);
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
function validManga(manga) {
  return manga && typeof manga.title === 'string'
    && (manga.publishedDate == null || typeof manga.publishedDate === 'string')
    && (manga.recentChapters == null || (Array.isArray(manga.recentChapters)
      && manga.recentChapters.every(chapter => typeof chapter?.firstSeenAt === 'string')))
    && !!(safeUrl(manga.url) || safeUrl(manga.pageUrl));
}

function mangaDate(manga) {
  const value = manga.publishedDate;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '')) return null;
  const date = new Date(`${value}T12:00:00`);
  if (!Number.isFinite(date.getTime()) || date.getFullYear() !== Number(value.slice(0, 4)) || date.getMonth() + 1 !== Number(value.slice(5, 7)) || date.getDate() !== Number(value.slice(8, 10))) return null;
  const observed = new Date(manga.firstSeenAt || manga.lastSuccessAt);
  // Une date sans fuseau fournie par la source peut devancer un chapitre déjà disponible.
  if (Number.isFinite(observed.getTime()) && observed.getTime() <= Date.now()) {
    const observedDay = new Date(observed.getFullYear(), observed.getMonth(), observed.getDate(), 12);
    if (date > observedDay) return { date: observedDay, observed: true };
  }
  const today = new Date();
  today.setHours(12, 0, 0, 0);
  return date <= today ? { date, observed: false } : null;
}

function mangaReleaseNote(manga, today, now) {
  if (Number.isInteger(manga.sameDayCount) && manga.sameDayCount > 1) {
    const published = new Date(`${manga.publishedDate}T12:00:00`).toLocaleDateString('fr-FR');
    if (published === today) return `${manga.sameDayCount} chapitres publiés aujourd’hui`;
  }
  const latest = new Date(manga.firstSeenAt);
  if (latest.getTime() > now || latest.toLocaleDateString('fr-FR') !== today || !Array.isArray(manga.recentChapters)) return '';
  const observed = manga.recentChapters.filter(chapter => {
    const date = new Date(chapter.firstSeenAt);
    return date.getTime() <= now && date.toLocaleDateString('fr-FR') === today;
  });
  return observed.length > 1 && observed.some(chapter => !chapter.publishedDate)
    ? `${observed.length} chapitres détectés aujourd’hui` : '';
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

function renderSources(sources, articles, revision) {
  const dialog = byId('sources-dialog');
  if (!dialog.open) return;
  const key = `${revision}:${state.newsError}`;
  if (renderCache.sources === key) return;
  renderCache.sources = key;
  const counts = new Map();
  for (const article of articles) counts.set(article.source, (counts.get(article.source) || 0) + 1);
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

function renderMangas() {
  const section = byId('manga-feed');
  section.hidden = state.group !== 'BD';
  if (section.hidden) return;
  const key = `${versions.mangas}:${state.mangaError}`;
  if (renderCache.mangas === key) {
    section.hidden = !section.childElementCount;
    return;
  }
  renderCache.mangas = key;
  section.replaceChildren();
  if (!state.mangas) {
    section.append(element('p', 'manga-info', state.mangaError ? 'Impossible de charger les mangas. Réessayez en rechargeant la page.' : 'Chargement des derniers chapitres…'));
  } else if (state.mangaError || state.mangas.some((manga) => !manga.ok)) {
    section.append(element('p', 'notice', 'Certaines vérifications sont indisponibles. Les derniers chapitres connus restent affichés.'));
  }
  section.hidden = !section.childElementCount;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function articleLink(entry, sources, previous) {
  const manga = entry.manga;
  const article = manga || entry.article;
  const source = manga ? (mangaSources.get(manga.source) || mangaSources.get('mangakatana')) : sources.get(article.source);
  const key = safeUrl(manga ? article.pageUrl || article.url : article.url);
  const displayed = entry.displayed;
  const signature = JSON.stringify([article, source.id, source.name, source.icon, displayed, entry.releaseNote]);
  const existing = previous.get(key);
  if (existing && rowSignatures.get(existing) === signature) return existing;
  const link = element('a', manga ? 'article manga-article' : 'article');
  link.dataset.key = key;
  rowSignatures.set(link, signature);
  link.href = safeUrl(article.url) || safeUrl(article.pageUrl);
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  const label = source.name + (manga && !manga.ok ? ' · à vérifier' : '');
  const time = element(manga ? 'span' : 'time', 'article-time', manga ? (displayed ? displayed.date.toLocaleDateString('fr-FR') : 'Date inconnue') : clockFormat.format(entry.date));
  if (!manga) time.dateTime = article.publishedAt;
  if (displayed?.observed) time.title = `Date annoncée par ${source.name} : ${manga.publishedDate}. Chapitre déjà disponible lors de la collecte.`;
  link.title = manga ? (manga.lastSuccessAt ? `Dernière vérification réussie : ${new Date(manga.lastSuccessAt).toLocaleString('fr-FR')}` : 'Chapitre non vérifié') : `${source.name} · ${entry.date.toLocaleString('fr-FR')} · Nouvel onglet`;
  const metadata = element('div', 'article-metadata');
  metadata.append(icon(source), element('span', 'article-source', label), time);
  const title = manga ? `${manga.title} — ${manga.chapter || 'Chapitre indisponible'}` : article.title;
  const titleNode = element('span', 'article-title', title);
  link.append(metadata);
  if (entry.releaseNote) {
    const star = element('span', 'chapter-star', '★');
    star.setAttribute('aria-hidden', 'true');
    const description = element('span', '', entry.releaseNote);
    description.id = `manga-release-${encodeURIComponent(key)}`;
    description.hidden = true;
    link.setAttribute('aria-describedby', description.id);
    link.title = `${entry.releaseNote} · ${link.title}`;
    const titleLine = element('span', 'manga-title');
    titleLine.append(star, titleNode);
    link.append(titleLine, description);
  } else {
    link.append(titleNode);
  }
  return link;
}

async function fetchData(path) {
  const response = await fetch(`data/${path}.json`, { cache: 'no-cache', credentials: 'omit', redirect: 'error', signal: AbortSignal.timeout(20000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

// Les articles sont déjà triés. Seuls les mangas doivent être intercalés.
function feedEntries(entries, mangaEntries) {
  if (!mangaEntries.length) return entries;
  return entries.concat(mangaEntries).sort((first, second) => (second.date?.getTime() ?? -Infinity) - (first.date?.getTime() ?? -Infinity));
}

async function loadMangas() {
  if (state.mangaLoading) return;
  state.mangaLoading = true;
  try {
    const data = await fetchData('mangas');
    if (!Array.isArray(data.mangas)) throw new Error('Données invalides');
    if (!data.mangas.every(validManga)) throw new Error('Données invalides');
    if (JSON.stringify(state.mangas) !== JSON.stringify(data.mangas)) versions.mangas++;
    state.mangas = data.mangas;
    state.mangaError = false;
  } catch {
    state.mangaError = true;
  } finally {
    state.mangaLoading = false;
    render();
  }
}

const feedRows = byId('feed').getElementsByClassName('article');

// Les deux articles d’une même ligne ont le même bord inférieur.
function firstVisibleIndex() {
  let start = 0;
  let end = feedRows.length;
  while (start < end) {
    const middle = Math.floor((start + end) / 2);
    if (feedRows[middle].getBoundingClientRect().bottom <= 0) start = middle + 1;
    else end = middle;
  }
  return start;
}

// Au moment du resize, Safari a déjà recalculé les colonnes.
let viewportWidth = innerWidth;
let resizeAnchor;
function rememberArticle() {
  if (innerWidth !== viewportWidth) return;
  if (scrollY <= 0) {
    resizeAnchor = null;
    return;
  }
  // Conserver aussi l’article de droite lors d’un aller-retour.
  if (resizeAnchor?.row.isConnected && Math.abs(resizeAnchor.row.getBoundingClientRect().top - resizeAnchor.top) <= 1) return;
  const row = feedRows[firstVisibleIndex()];
  resizeAnchor = row && { row, top: row.getBoundingClientRect().top };
}

window.addEventListener('scroll', rememberArticle, { passive: true });
window.addEventListener('resize', () => {
  if (innerWidth === viewportWidth) return;
  viewportWidth = innerWidth;
  if (resizeAnchor?.row.isConnected) {
    const delta = resizeAnchor.row.getBoundingClientRect().top - resizeAnchor.top;
    if (Math.abs(delta) > 1) scrollBy({ top: delta, behavior: 'instant' });
  }
  rememberArticle();
});

function readingPosition() {
  const focused = document.activeElement?.closest('#feed .article');
  const visible = [];
  if (scrollY > 0) {
    const rows = feedRows;
    const start = firstVisibleIndex();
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
  const version = `${versions.news}:${versions.mangas}`;
  if (cachedView?.version === version && now >= cachedView.time && now < cachedView.until) return cachedView;
  const sources = new Map((state.data?.sources || []).map(source => [source.id, source]));
  const midnight = new Date(now);
  midnight.setHours(24, 0, 0, 0);
  let until = midnight.getTime();
  const dated = [];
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
    dated.push({ article, date: new Date(time), group: source.group });
  }
  dated.sort((a, b) => b.date - a.date);
  const articles = [];
  const today = new Date(now).toLocaleDateString('fr-FR');
  const counts = { BD: 0, Sport: 0, Tech: 0 };
  const groups = { BD: [], Sport: [], Tech: [] };
  for (const entry of dated) {
    const { article, group, date } = entry;
    articles.push(article);
    groups[group].push(entry);
    if (date.toLocaleDateString('fr-FR') === today) counts[group]++;
  }
  const mangaEntries = (state.mangas || []).map(manga => {
    const observed = Date.parse(manga.firstSeenAt || manga.lastSuccessAt);
    if (observed > now) until = Math.min(until, observed);
    const displayed = mangaDate(manga);
    const date = displayed?.date || null;
    if (date?.toLocaleDateString('fr-FR') === today && safeUrl(manga.url)) counts.BD++;
    return { manga, date, displayed, releaseNote: mangaReleaseNote(manga, today, now) };
  });
  return cachedView = { version, revision: (cachedView?.revision || 0) + 1, time: now, until, sources, articles, today, counts, groups, mangaEntries };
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
    renderMangas();
    const now = Date.now();
    const { sources, articles, today, counts, groups, mangaEntries, revision } = viewModel(now);
    tabs.forEach((button) => {
      const group = button.dataset.group;
      button.querySelector('.tab-count').textContent = counts[group];
      button.setAttribute('aria-label', `${group} : ${counts[group]} publication${counts[group] === 1 ? '' : 's'} aujourd’hui`);
    });
    renderCollectionStatus(now, sources);
    renderSources(state.data?.sources || [], articles, revision);
    const feedKey = `${revision}:${state.group}:${!state.data && state.newsError}`;
    if (renderCache.feed === feedKey) return;
    renderCache.feed = feedKey;
    const entries = feedEntries(groups[state.group], state.group === 'BD' ? mangaEntries : []);
    const feed = byId('feed');
    const previous = new Map([...feed.querySelectorAll('.article')].map(row => [row.dataset.key, row]));
    const fragment = document.createDocumentFragment();
    const days = new Map();
    for (const entry of entries) {
      const date = entry.date;
      const day = date ? date.toLocaleDateString('fr-FR') : 'Date inconnue';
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
      const list = document.createElement('div');
      list.className = 'article-list';
      for (const entry of collection.articles) list.append(articleLink(entry, sources, previous));
      section.append(list);
      fragment.append(section);
    }
    if (!entries.length) {
      if (state.data) {
        const message = state.group === 'BD' ? 'Aucune publication BD ni chapitre disponible.' : 'Aucune nouveauté dans cette catégorie sur les dernières 48 heures.';
        fragment.append(element('div', 'empty', message));
      } else if (!state.newsError) {
        fragment.append(element('div', 'empty', 'Récupération de vos actualités…'));
      }
    }
    feed.replaceChildren(fragment);
  } finally {
    restorePosition(position);
    rememberArticle();
  }
}

async function load() {
  if (state.loading) return;
  state.loading = true;
  byId('feed').setAttribute('aria-busy', 'true');
  try {
    const data = await fetchData('articles');
    if (!Array.isArray(data.articles) || !Array.isArray(data.sources) || !Number.isFinite(Date.parse(data.generatedAt))) throw new Error('Données invalides');
    if (!data.sources.every(validSource) || !data.articles.every(validArticle)) throw new Error('Données invalides');
    if (JSON.stringify(state.data) !== JSON.stringify(data)) versions.news++;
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

tabs.forEach((button) => button.addEventListener('click', () => {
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
function refreshData() {
  load();
  loadMangas();
}

document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshData(); });
// Un retour par l’historique peut restaurer la page depuis le cache de Safari.
window.addEventListener('pageshow', (event) => { if (event.persisted && !document.hidden) refreshData(); });
setInterval(() => { if (!document.hidden) render(); }, 60000);
setInterval(() => { if (!document.hidden) refreshData(); }, 300000);
refreshData();
