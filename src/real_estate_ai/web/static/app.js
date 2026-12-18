// Wybrzeże AI: single-page app on top of the platform API. No framework, no inline scripts,
// every value from the API goes into the DOM as text (never as HTML).
const $ = (s, el = document) => el.querySelector(s);
const app = $('#app');
let META = null, ME = null, map = null, layer = null;

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid instanceof Node ? kid : String(kid));
  return el;
}
const zl = v => v == null ? '—' : Math.round(v).toLocaleString('pl-PL') + ' zł';
const m2 = v => (+v).toLocaleString('pl-PL', { maximumFractionDigits: 1 }) + ' m²';
const km = v => v == null ? '—' : v < 1000 ? Math.round(v) + ' m' : (v / 1000).toFixed(1).replace('.', ',') + ' km';
async function api(path, opts = {}) {
  const init = { credentials: 'same-origin', headers: {} };
  if (opts.body !== undefined) { init.method = opts.method || 'POST'; init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  if (opts.method) init.method = opts.method;
  if (init.method && init.method !== 'GET') init.headers['X-Requested-With'] = 'reai';
  const r = await fetch(path, init);
  const data = r.headers.get('content-type')?.includes('json') ? await r.json() : await r.text();
  if (!r.ok) { const e = new Error(typeof data.detail === 'string' ? data.detail : 'Błąd ' + r.status); e.detail = data.detail; e.status = r.status; throw e; }
  return data;
}
const badgeClass = l => ({ 'okazja': 'b-okazja', 'dobra cena': 'b-dobra', 'cena rynkowa': 'b-rynkowa', 'powyżej rynku': 'b-powyzej', 'podejrzanie tanio': 'b-podejrzanie' })[l] || 'b-rynkowa';
const badge = l => h('span', { class: 'badge ' + badgeClass(l) }, l);
const typeOptions = (sel, empty = 'Wszystkie typy') => [h('option', { value: '' }, empty), ...Object.entries(META.property_types).map(([k, v]) => h('option', { value: k, selected: sel === k }, v))];
const locOptions = (sel, empty = 'Całe wybrzeże') => [h('option', { value: '' }, empty), ...META.localities.map(l => h('option', { value: l.slug, selected: sel === l.slug }, l.name))];

// ---------- routing ----------
const routes = { szukaj: viewSearch, okazje: viewDeals, wycena: viewValuation, sprzedaj: viewSell, doradca: viewAdvisor, rynek: viewMarket, zrodla: viewSources, konto: viewAccount, moderacja: viewModeration };
async function route() {
  const [name, ...rest] = location.hash.replace(/^#\/?/, '').split('/');
  const view = routes[name] || viewSearch;
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('on', a.getAttribute('href') === '#/' + (routes[name] ? name : 'szukaj')));
  app.replaceChildren(); map = null;
  try { await view(...rest.map(decodeURIComponent)); } catch (e) { app.append(h('p', { class: 'err' }, e.message)); }
  app.focus({ preventScroll: true });
}

// ---------- search ----------
const EXAMPLES = ['mieszkanie z widokiem na morze w Sopocie', 'działka budowlana z MPZP koło Łeby', 'dom do 1,5 mln 1 km od morza', 'okazje garaż Kołobrzeg', 'domek letniskowy nad morzem do 700 tys', 'działka rekreacyjna uzbrojona Rewal'];
async function viewSearch(query = '') {
  const params = new URLSearchParams(query);
  const input = h('input', { type: 'search', placeholder: 'Opisz, czego szukasz, np. „działka budowlana 2 km od morza do 500 tys.”', value: params.get('q') || '', 'aria-label': 'Wyszukiwanie' });
  const chips = h('div', { class: 'chips' });
  const type = h('select', { 'aria-label': 'Typ' }, typeOptions(params.get('property_type')));
  const loc = h('select', { 'aria-label': 'Miejscowość' }, locOptions(params.get('locality')));
  const maxPrice = h('input', { type: 'number', placeholder: 'Cena do', min: 0, step: 10000, value: params.get('max_price') || '' });
  const sea = h('select', { 'aria-label': 'Do morza' }, [['', 'Dowolnie od morza'], ['500', 'do 500 m'], ['1000', 'do 1 km'], ['3000', 'do 3 km']].map(([v, t]) => h('option', { value: v, selected: params.get('max_sea_m') === v }, t)));
  const sort = h('select', { 'aria-label': 'Sortowanie' }, [['score', 'Najlepsze okazje'], ['price', 'Najtańsze'], ['price_per_m2', 'Najniższa cena za m²'], ['newest', 'Najnowsze']].map(([v, t]) => h('option', { value: v, selected: params.get('sort') === v }, t)));
  const dealsOnly = h('input', { type: 'checkbox', checked: params.get('deals_only') === 'true' });
  const go = (page = 1) => {
    const p = new URLSearchParams({ q: input.value, property_type: type.value, locality: loc.value, max_price: maxPrice.value, max_sea_m: sea.value, sort: sort.value, deals_only: dealsOnly.checked, page });
    [...p.keys()].forEach(k => { if (!p.get(k) || p.get(k) === 'false') p.delete(k); });
    history.replaceState(null, '', '#/szukaj/' + encodeURIComponent(p.toString()));
    run(p);
  };
  const list = h('div', { class: 'grid' }), counter = h('p', { class: 'sub' }), pager = h('div', { class: 'pager' }), mapEl = h('div', { class: 'map', id: 'map' });
  app.append(h('section', { class: 'hero' }, h('h1', {}, 'Nieruchomości nad morzem, z AI po Twojej stronie'),
    h('p', {}, 'Szukaj zwykłym językiem. Każda oferta ma wycenę modelu, ocenę okazji i listę rzeczy do sprawdzenia przed zakupem.'),
    h('form', { class: 'searchbox', role: 'search', onsubmit: e => { e.preventDefault(); go(); } }, input, h('button', { class: 'btn' }, 'Szukaj')),
    chips, h('div', { class: 'examples' }, EXAMPLES.map(t => h('button', { type: 'button', onclick: () => { input.value = t; go(); } }, t)))),
    h('div', { class: 'filters' }, type, loc, maxPrice, sea, sort, h('label', {}, dealsOnly, ' tylko okazje'), h('button', { class: 'btn small', onclick: () => go() }, 'Filtruj'),
      ME ? h('button', { class: 'btn ghost small', onclick: async () => { await api('/api/me/searches', { body: { query: input.value || 'wszystko' } }); flash('Zapisano wyszukiwanie: powiadomienia w zakładce Konto.'); } }, 'Zapisz i obserwuj') : null),
    h('div', { class: 'split' }, h('div', {}, counter, list, pager), mapEl));
  ensureMap(mapEl);
  async function run(p) {
    list.replaceChildren(h('p', { class: 'sub' }, 'Szukam…'));
    const r = await api('/api/search?' + p.toString());
    chips.replaceChildren(...r.understood.map(u => h('span', { class: 'chip' }, u)));
    counter.textContent = `${r.total.toLocaleString('pl-PL')} ofert · ceny ofertowe, dane z ${META.as_of}${META.model.synthetic_data ? ' · dane syntetyczne (demo)' : ''}`;
    list.replaceChildren(...r.items.map(card));
    if (!r.items.length) list.append(h('p', {}, 'Brak ofert. Spróbuj szerzej, np. bez limitu ceny albo z inną miejscowością.'));
    pager.replaceChildren();
    const pages = Math.ceil(r.total / r.per_page);
    if (pages > 1) for (let i = 1; i <= Math.min(pages, 12); i++) pager.append(h('button', { class: 'btn small ' + (i === +r.page ? '' : 'ghost'), onclick: () => go(i) }, i));
    drawPoints(r.points);
  }
  go(+params.get('page') || 1);
}
function card(item) {
  const d = item.deal || {};
  return h('article', { class: 'card', tabindex: 0, onclick: () => openListing(item.id), onkeydown: e => e.key === 'Enter' && openListing(item.id) },
    h('div', { class: 'ph ' + item.property_type }, h('span', {}, item.type_label), d.label ? badge(d.label) : null),
    h('div', { class: 'price' }, zl(item.price_pln)),
    h('div', {}, item.title),
    h('div', { class: 'sub' }, `${item.locality_name} · ${m2(item.area_m2)} · ${item.per_m2.toLocaleString('pl-PL')} zł/m² · ${km(item.distance_to_sea_m)} do morza`),
    d.discount_pct !== undefined ? h('div', { class: 'sub' }, d.discount_pct > 0 ? `${d.discount_pct}% poniżej wyceny modelu` : `${-d.discount_pct}% powyżej wyceny modelu`) : null);
}
function ensureMap(el) {
  if (!window.L) { el.append(h('p', { class: 'note' }, 'Mapa niedostępna.')); return; }
  map = L.map(el, { scrollWheelZoom: true }).setView([54.35, 16.9], 7);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '© współtwórcy OpenStreetMap' }).addTo(map);
  layer = L.layerGroup().addTo(map);
}
function drawPoints(points) {
  if (!map) return;
  layer.clearLayers();
  const colour = { 'okazja': '#2e8b57', 'dobra cena': '#7ba428', 'powyżej rynku': '#c8483a', 'podejrzanie tanio': '#f2a541' };
  for (const p of points) L.circleMarker([p.lat, p.lon], { radius: 6, weight: 1, color: '#fff', fillColor: colour[p.label] || '#0f6e7a', fillOpacity: .85 })
    .on('click', () => openListing(p.id)).bindTooltip(zl(p.price)).addTo(layer);
  if (points.length) map.fitBounds(points.map(p => [p.lat, p.lon]), { maxZoom: 13, padding: [20, 20] });
}

// ---------- listing detail ----------
async function openListing(id) {
  const dlg = $('#detail'), body = $('#detailBody');
  body.replaceChildren(h('div', { class: 'dbody' }, 'Wczytuję…'));
  if (!dlg.open) dlg.showModal();
  const x = await api('/api/listings/' + encodeURIComponent(id));
  const v = x.valuation, d = x.deal;
  body.replaceChildren(
    h('div', { class: 'dhead' }, h('div', {}, h('div', { class: 'price' }, zl(x.price_pln)), h('div', {}, x.title)), d ? badge(d.label) : null,
      h('button', { class: 'btn ghost small close', onclick: () => dlg.close(), 'aria-label': 'Zamknij' }, '✕')),
    h('div', { class: 'dbody' },
      h('p', { class: 'sub' }, `${x.type_label} · ${x.locality_name} · ${m2(x.area_m2)}${x.rooms ? ' · ' + x.rooms + ' pok.' : ''}${x.year_built ? ' · rok ' + x.year_built : ''} · ${km(x.distance_to_sea_m)} do morza · źródło: ${x.source}${x.synthetic ? ' (dane syntetyczne)' : ''}`),
      x.features?.staged_photos ? h('p', { class: 'note' }, 'Zdjęcia wirtualnie zaaranżowane (oznaczone przez ogłoszeniodawcę).') : null,
      h('div', { class: 'cols' },
        h('section', { class: 'panel' }, h('h3', {}, 'Wycena AI'), bandView(v, x.price_pln),
          h('p', {}, `Środek: ${zl(v.mid_pln)} · ${v.per_m2.toLocaleString('pl-PL')} zł/m² · pewność: ${v.confidence}`),
          v.transaction_pln ? h('p', { class: 'sub' }, `Szacowana cena transakcyjna: ${zl(v.transaction_pln)} (na podstawie ${v.transaction_basis} transakcji)`) : null,
          factorsView(v.factors), h('p', { class: 'note' }, v.disclaimer)),
        h('section', { class: 'panel' }, h('h3', {}, 'Ocena oferty'), d ? h('ul', {}, d.reasons.map(r => h('li', {}, r)), d.flags.map(f => h('li', { class: 'err' }, f))) : null,
          x.history.length > 1 ? sparkline(x.history) : null,
          h('h3', {}, 'Koszty zakupu (maks.)'), costTable(x.purchase_costs))),
      h('div', { class: 'cols' },
        h('section', { class: 'panel' }, h('h3', {}, 'Sprawdź przed zakupem'), h('ul', {}, x.checklist.map(c => h('li', {}, h('b', {}, c.title + ': '), c.text, h('span', { class: 'note' }, ` (${c.law})`))))),
        h('section', { class: 'panel' }, h('h3', {}, 'Transakcje w okolicy'), txTable(x.transactions_nearby),
          h('h3', {}, 'Podobne oferty'), h('ul', {}, v.comparables.map(c => h('li', {}, h('a', { href: '#', onclick: e => { e.preventDefault(); openListing(c.id); } }, c.title), ` — ${zl(c.price_pln)} (${c.per_m2.toLocaleString('pl-PL')} zł/m²)`))))),
      x.description ? h('section', { class: 'panel' }, h('h3', {}, 'Opis'), h('p', {}, x.description)) : null,
      x.seller?.type === 'business' ? h('section', { class: 'panel' }, h('h3', {}, 'Sprzedawca'), h('p', {}, [x.seller.name, x.seller.address, 'NIP ' + x.seller.nip, x.seller.contact].filter(Boolean).join(' · ')),
        x.seller.price_list_url ? h('a', { href: x.seller.price_list_url, rel: 'noopener', target: '_blank' }, 'Cennik dewelopera') : null) : null,
      h('div', { class: 'filters' }, h('a', { class: 'btn', href: '#/doradca/' + encodeURIComponent(x.id), onclick: () => dlg.close() }, 'Zapytaj doradcę o tę ofertę'),
        h('button', { class: 'btn ghost', onclick: () => noticeForm(x.id, body) }, 'Zgłoś ogłoszenie'))));
}
function bandView(v, ask) {
  const lo = Math.min(v.low_pln, ask ?? v.low_pln) * .95, hi = Math.max(v.high_pln, ask ?? v.high_pln) * 1.05, pos = x => ((x - lo) / (hi - lo) * 100).toFixed(1) + '%';
  const mk = (x, label, cls = '') => { const m = h('div', { class: 'mark ' + cls }, h('span', {}, label)); m.style.left = pos(x); return m; };
  const bar = h('div', { class: 'bar' }); bar.style.left = pos(v.low_pln); bar.style.right = (100 - parseFloat(pos(v.high_pln))) + '%';
  return h('div', { class: 'band', role: 'img', 'aria-label': `Przedział 80%: ${zl(v.low_pln)} do ${zl(v.high_pln)}` }, bar, mk(v.low_pln, zl(v.low_pln)), mk(v.high_pln, zl(v.high_pln)), ask ? mk(ask, 'cena', 'ask') : null);
}
function factorsView(factors) {
  return h('div', {}, factors.map(f => {
    const w = Math.min(50, Math.abs(f.effect_pct)), bar = h('i'); bar.style.width = w + '%'; bar.style.left = f.effect_pct >= 0 ? '50%' : (50 - w) + '%'; bar.style.background = f.effect_pct >= 0 ? 'var(--green)' : 'var(--red)';
    return h('div', { class: 'factor' }, h('span', {}, `${f.factor}: ${f.detail}`), h('div', { class: 'fb' }, bar), h('b', {}, (f.effect_pct > 0 ? '+' : '') + f.effect_pct + '%'));
  }));
}
function sparkline(hist) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), ps = hist.map(x => x.price_pln), mn = Math.min(...ps), mx = Math.max(...ps);
  svg.setAttribute('viewBox', '0 0 300 60'); svg.setAttribute('class', 'spark'); svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'Historia ceny');
  const pts = ps.map((p, i) => `${10 + i * 280 / Math.max(1, ps.length - 1)},${50 - (mx === mn ? 20 : (p - mn) / (mx - mn) * 40)}`).join(' ');
  const line = document.createElementNS(ns, 'polyline'); line.setAttribute('points', pts); line.setAttribute('fill', 'none'); line.setAttribute('stroke', '#c8483a'); line.setAttribute('stroke-width', '3'); svg.append(line);
  return h('div', {}, h('b', {}, 'Historia ceny'), svg, h('p', { class: 'sub' }, hist.map(x => `${x.on_date}: ${zl(x.price_pln)}`).join(' → ')));
}
const costTable = c => h('table', {}, h('tbody', {}, c.items.map(i => h('tr', {}, h('td', {}, i.name), h('td', { class: 'n' }, zl(i.amount)))), h('tr', {}, h('th', {}, 'Razem'), h('th', { class: 'n' }, zl(c.total)))));
const txTable = rows => rows.length ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Data'), h('th', { class: 'n' }, 'Cena'), h('th', { class: 'n' }, 'zł/m²'), h('th', { class: 'n' }, 'Do morza'))),
  h('tbody', {}, rows.map(r => h('tr', {}, h('td', {}, r.date), h('td', { class: 'n' }, zl(r.price_pln)), h('td', { class: 'n' }, r.per_m2.toLocaleString('pl-PL')), h('td', { class: 'n' }, km(r.distance_to_sea_m)))))) : h('p', { class: 'sub' }, 'Brak transakcji tego typu w bazie dla tej miejscowości.');
function noticeForm(id, where) {
  const reason = h('select', {}, Object.entries(META.notice_reasons).map(([k, v]) => h('option', { value: k }, v)));
  const text = h('textarea', { rows: 4, required: true, minlength: 10, placeholder: 'Wyjaśnij, co jest nie tak (np. adres strony, fragment treści).' });
  const email = h('input', { type: 'email', placeholder: 'E-mail (opcjonalnie, do informacji o decyzji)' });
  const faith = h('input', { type: 'checkbox' }), out = h('p');
  where.append(h('form', { class: 'f panel', onsubmit: async e => { e.preventDefault();
    try { const r = await api(`/api/listings/${encodeURIComponent(id)}/notice`, { body: { reason: reason.value, explanation: text.value, email: email.value || null, good_faith: faith.checked } }); out.className = 'ok'; out.textContent = r.message; }
    catch (err) { out.className = 'err'; out.textContent = err.message; } } },
    h('h3', {}, 'Zgłoś ogłoszenie (DSA)'), h('label', {}, 'Powód'), reason, h('label', {}, 'Uzasadnienie'), text, h('label', {}, 'Kontakt'), email,
    h('label', { class: 'check' }, faith, 'Oświadczam, że zgłoszenie składam w dobrej wierze, a informacje są zgodne z moją wiedzą.'), h('button', { class: 'btn' }, 'Wyślij zgłoszenie'), out));
}

// ---------- deals ----------
async function viewDeals() {
  const loc = h('select', {}, locOptions('')), type = h('select', {}, typeOptions(''));
  const list = h('div', { class: 'grid' });
  const load = async () => {
    const p = new URLSearchParams({ locality: loc.value, property_type: type.value }); [...p.keys()].forEach(k => !p.get(k) && p.delete(k));
    const r = await api('/api/deals?' + p);
    list.replaceChildren(...r.items.map(d => { const c = card({ ...d.listing, deal: d }); c.append(h('p', { class: 'sub' }, d.reasons.slice(1).join(' '))); return c; }));
    if (!r.items.length) list.append(h('p', {}, 'Teraz nie ma ofert, które model uznaje za okazje w tym wyborze.'));
  };
  app.append(h('h1', {}, 'Okazje'), h('p', { class: 'lead' }, 'Oferty wyraźnie poniżej wyceny modelu (co najmniej 15% i poniżej dolnej granicy przedziału 80%). Wycena dla każdej oferty pochodzi z modelu, który tej oferty nie widział. Podejrzanie tanie ogłoszenia trafiają do moderacji, nie na tę listę.'),
    h('div', { class: 'filters' }, loc, type, h('button', { class: 'btn small', onclick: load }, 'Pokaż')), list);
  await load();
}

// ---------- valuation ----------
async function viewValuation() {
  const type = h('select', { name: 'property_type' }, typeOptions('plot_building', 'Wybierz typ'));
  const loc = h('select', { name: 'locality' }, locOptions('', 'Wybierz miejscowość'));
  const fields = h('div');
  const out = h('div');
  const form = h('form', { class: 'f panel', onsubmit: async e => { e.preventDefault(); out.replaceChildren(h('p', {}, 'Liczę…'));
    const fd = new FormData(form), s = { property_type: type.value, locality: loc.value || null, area_m2: +fd.get('area_m2'), features: {} };
    for (const k of ['distance_to_sea_m', 'year_built', 'rooms', 'asking_price']) if (fd.get(k)) s[k] = +fd.get(k);
    if (fd.get('condition')) s.condition = fd.get('condition');
    if (fd.get('parcel_id')) s.parcel_id = fd.get('parcel_id');
    if (fd.get('sea_view')) s.features.sea_view = true;
    if (META.plot_types.includes(type.value)) { s.features.utilities = fd.getAll('utilities'); s.features.zoning = fd.get('zoning'); }
    try { showValuation(await api('/api/valuation', { body: s }), out, s); } catch (err) { out.replaceChildren(h('p', { class: 'err' }, err.message)); } } },
    h('h2', {}, 'Dane nieruchomości'), h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Typ'), type), h('div', {}, h('label', {}, 'Miejscowość'), loc)), fields,
    h('button', { class: 'btn' }, 'Wyceń'));
  const draw = () => {
    const plot = META.plot_types.includes(type.value);
    fields.replaceChildren(
      h('div', { class: 'row' }, h('div', {}, h('label', {}, plot ? 'Powierzchnia działki (m²)' : 'Powierzchnia użytkowa (m²)'), h('input', { name: 'area_m2', type: 'number', min: 1, step: 'any', required: !plot, placeholder: plot ? 'lub z ULDK' : '' })),
        h('div', {}, h('label', {}, 'Odległość od morza (m)'), h('input', { name: 'distance_to_sea_m', type: 'number', min: 0, placeholder: 'np. 800' }))),
      plot ? h('div', {}, h('label', {}, 'Numer działki (ULDK, np. 221201_1.0001.123 albo „Ustka 123/4”)'), h('input', { name: 'parcel_id', placeholder: 'opcjonalnie: pobierze powierzchnię i położenie' }),
        h('label', {}, 'Media'), h('div', { class: 'row' }, Object.entries(META.utilities).map(([k, v]) => h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'utilities', value: k }), v))),
        h('label', {}, 'Planowanie'), h('select', { name: 'zoning' }, Object.entries(META.zoning).map(([k, v]) => h('option', { value: k }, v))))
        : h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Stan'), h('select', { name: 'condition' }, h('option', { value: '' }, '—'), Object.entries(META.conditions).map(([k, v]) => h('option', { value: k }, v)))),
          h('div', {}, h('label', {}, 'Rok budowy'), h('input', { name: 'year_built', type: 'number', min: 1800, max: 2030 })),
          h('div', {}, h('label', {}, 'Pokoje'), h('input', { name: 'rooms', type: 'number', min: 1, max: 30 })),
          h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'sea_view' }), 'Widok na morze')),
      h('label', {}, 'Cena, którą rozważasz (opcjonalnie)'), h('input', { name: 'asking_price', type: 'number', min: 0, step: 1000 }));
  };
  type.addEventListener('change', draw); draw();
  app.append(h('h1', {}, 'Wyceń nieruchomość'), h('p', { class: 'lead' }, 'Mieszkanie, dom, garaż, miejsce parkingowe, lokal albo działka. Model podaje przedział 80% skalibrowany na danych, które były poza treningiem, porównywalne oferty, transakcje i to, co wpływa na wynik.'),
    h('div', { class: 'cols' }, form, out));
}
function showValuation(r, out, s) {
  const v = r.valuation;
  out.replaceChildren(h('section', { class: 'panel' }, h('h2', {}, 'Wynik'), h('div', { class: 'big' }, zl(v.mid_pln)),
    h('p', {}, `Przedział 80%: ${zl(v.low_pln)} – ${zl(v.high_pln)} · ${v.per_m2.toLocaleString('pl-PL')} zł/m² · pewność: ${v.confidence}`),
    bandView(v, s.asking_price), r.asking_check ? h('p', { class: r.asking_check.verdict === 'w przedziale rynkowym' ? 'ok' : 'err' }, `Twoja cena: ${r.asking_check.verdict} (${r.asking_check.gap_pct > 0 ? '+' : ''}${r.asking_check.gap_pct}%)`) : null,
    v.transaction_pln ? h('p', {}, `Szacowana cena transakcyjna: ${zl(v.transaction_pln)} (relacja z ${v.transaction_basis} transakcji)`) : null,
    r.parcel ? h('p', { class: 'sub' }, `Działka ${r.parcel.number}, obręb ${r.parcel.region}, gmina ${r.parcel.commune}: ${m2(r.parcel.area_m2)} (ULDK, GUGiK)`) : null,
    v.warnings.map(w => h('p', { class: 'err' }, w)), h('h3', {}, 'Co wpływa na wynik'), factorsView(v.factors),
    h('h3', {}, 'Porównywalne oferty'), h('ul', {}, v.comparables.map(c => h('li', {}, h('a', { href: '#', onclick: e => { e.preventDefault(); openListing(c.id); } }, c.title), ` — ${zl(c.price_pln)}`))),
    h('h3', {}, 'Transakcje w okolicy'), txTable(r.transactions_nearby),
    h('h3', {}, 'Sprawdź'), h('ul', {}, r.checklist.map(c => h('li', {}, h('b', {}, c.title), ': ', c.text))),
    h('p', { class: 'note' }, `${v.disclaimer} Model ${v.model_version}, dane z ${v.data_as_of}${v.synthetic_data ? ', dane syntetyczne (demo)' : ''}.`),
    h('div', { class: 'filters' }, h('a', { class: 'btn ghost', href: '#/sprzedaj' }, 'Wystaw ogłoszenie'), h('a', { class: 'btn ghost', href: '#/doradca' }, 'Policz koszty i podatek'))));
}

// ---------- sell: ad wizard ----------
async function viewSell() {
  app.append(h('h1', {}, 'Sprzedaj lub wynajmij'), h('p', { class: 'lead' }, 'Ogłoszenie z wyceną AI, kontrolą wymaganych informacji (świadectwo energetyczne, dane firmy, cennik dewelopera) i moderacją chroniącą kupujących przed oszustwami.'));
  if (!ME) { app.append(h('p', {}, 'Aby dodać ogłoszenie, ', h('a', { href: '#/konto' }, 'zaloguj się lub załóż konto'), '.')); return; }
  const type = h('select', { name: 'property_type' }, typeOptions('apartment', 'Wybierz typ'));
  const sellerType = h('select', { name: 'seller_type' }, h('option', { value: 'private' }, 'Osoba prywatna'), h('option', { value: 'business' }, 'Firma / pośrednik / deweloper'));
  const business = h('div'), extra = h('div'), out = h('div');
  const drawBiz = () => business.replaceChildren(sellerType.value !== 'business' ? '' : h('div', { class: 'row' },
    ...[['name', 'Nazwa firmy'], ['address', 'Adres'], ['nip', 'NIP'], ['contact', 'Telefon lub e-mail']].map(([n, l]) => h('div', {}, h('label', {}, l), h('input', { name: 'seller_' + n }))),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'developer' }), 'Jestem deweloperem (rynek pierwotny)'), h('div', {}, h('label', {}, 'Strona z cennikiem (deweloper)'), h('input', { name: 'price_list_url', type: 'url', placeholder: 'https://' }))));
  const drawExtra = () => {
    const plot = META.plot_types.includes(type.value), building = !plot && type.value !== 'parking' && type.value !== 'garage';
    extra.replaceChildren(plot ? h('div', {}, h('label', {}, 'Planowanie'), h('select', { name: 'zoning' }, Object.entries(META.zoning).map(([k, v]) => h('option', { value: k }, v))),
      h('label', {}, 'Media'), h('div', { class: 'row' }, Object.entries(META.utilities).map(([k, v]) => h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'utilities', value: k }), v)))) : '',
      building ? h('div', {}, h('h3', {}, 'Świadectwo charakterystyki energetycznej'), h('div', { class: 'row' }, ['ep', 'ek', 'eu'].map(k => h('div', {}, h('label', {}, k.toUpperCase() + ' [kWh/(m²·rok)]'), h('input', { name: k, type: 'number', min: 0, step: 'any' })))),
        h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'none_declared' }), 'Świadectwa jeszcze nie sporządzono (przekażę je kupującemu przy sprzedaży)'),
        h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Stan'), h('select', { name: 'condition' }, Object.entries(META.conditions).map(([k, v]) => h('option', { value: k }, v)))),
          h('div', {}, h('label', {}, 'Pokoje'), h('input', { name: 'rooms', type: 'number', min: 1 })), h('div', {}, h('label', {}, 'Rok budowy'), h('input', { name: 'year_built', type: 'number' })))) : '');
  };
  sellerType.addEventListener('change', drawBiz); type.addEventListener('change', drawExtra); drawBiz(); drawExtra();
  const form = h('form', { class: 'f panel', onsubmit: async e => { e.preventDefault(); const fd = new FormData(form);
    const ad = { property_type: type.value, title: fd.get('title'), description: fd.get('description'), locality: fd.get('locality'), area_m2: +fd.get('area_m2'), price_pln: +fd.get('price_pln'),
      features: {}, energy: {}, seller: { type: sellerType.value }, kw: fd.get('kw') || null, photos_edited: !!fd.get('photos_edited'), photos_edited_disclosed: !!fd.get('photos_edited_disclosed') };
    for (const k of ['rooms', 'year_built']) if (fd.get(k)) ad[k] = +fd.get(k);
    if (fd.get('condition')) ad.condition = fd.get('condition');
    if (fd.get('zoning')) { ad.features.zoning = fd.get('zoning'); ad.features.utilities = fd.getAll('utilities'); }
    for (const k of ['ep', 'ek', 'eu']) if (fd.get(k)) ad.energy[k] = +fd.get(k);
    if (fd.get('none_declared')) ad.energy.none_declared = true;
    if (sellerType.value === 'business') { for (const k of ['name', 'address', 'nip', 'contact']) ad.seller[k] = fd.get('seller_' + k); ad.seller.developer = !!fd.get('developer'); ad.seller.price_list_url = fd.get('price_list_url'); }
    try { const r = await api('/api/ads', { body: ad }); out.replaceChildren(h('section', { class: 'panel' }, h('p', { class: 'ok' }, r.message), r.warnings.map(w => h('p', { class: 'note' }, w)), r.moderation.map(w => h('p', { class: 'err' }, w)),
      h('p', {}, `Wycena modelu: ${zl(r.valuation.mid_pln)} (80%: ${zl(r.valuation.low_pln)}–${zl(r.valuation.high_pln)})`), h('a', { href: '#', onclick: ev => { ev.preventDefault(); openListing(r.id); } }, 'Zobacz ogłoszenie')));
    } catch (err) { out.replaceChildren(h('section', { class: 'panel' }, (err.detail?.errors || [err.message]).map(m => h('p', { class: 'err' }, m)))); } } },
    h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Typ'), type), h('div', {}, h('label', {}, 'Miejscowość'), h('select', { name: 'locality', required: true }, locOptions('', 'Wybierz')))),
    h('label', {}, 'Tytuł'), h('input', { name: 'title', required: true, minlength: 10, maxlength: 120 }),
    h('label', {}, 'Opis'), h('textarea', { name: 'description', rows: 6, required: true, minlength: 40 }),
    h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Powierzchnia (m²)'), h('input', { name: 'area_m2', type: 'number', min: 1, step: 'any', required: true })),
      h('div', {}, h('label', {}, 'Cena (zł)'), h('input', { name: 'price_pln', type: 'number', min: 0, step: 1000, required: true })),
      h('div', {}, h('label', {}, 'Numer księgi wieczystej (opcjonalnie)'), h('input', { name: 'kw', placeholder: 'GD1G/00012345/6' }))),
    extra, h('h3', {}, 'Sprzedający'), sellerType, business,
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'photos_edited' }), 'Zdjęcia są wirtualnie zaaranżowane lub zmienione przez AI'),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'photos_edited_disclosed' }), 'Oznaczyłem to w opisie i przy zdjęciach'),
    h('button', { class: 'btn' }, 'Opublikuj'));
  app.append(h('div', { class: 'cols' }, form, out));
}

// ---------- advisor ----------
async function viewAdvisor(listingId) {
  const chat = h('div', { class: 'chat', 'aria-live': 'polite' }), q = h('input', { placeholder: 'Zadaj pytanie, np. „Co sprawdzić przy działce 200 m od plaży?”', 'aria-label': 'Pytanie' });
  const add = (text, who, label) => chat.append(h('div', { class: 'msg ' + who }, text, label ? h('span', { class: 'lbl' }, label) : null));
  if (listingId) add('Pytasz o ogłoszenie ' + listingId + '. Doradca zna jego wycenę i położenie.', 'ai', 'kontekst');
  const send = async e => { e?.preventDefault(); if (!q.value.trim()) return; const text = q.value; q.value = ''; add(text, 'me');
    try { const r = await api('/api/advisor', { body: { question: text, listing_id: listingId || null } });
      add(r.answer.replace(/\*\*|_/g, ''), 'ai', `${r.ai_generated ? 'Odpowiedź wygenerowana automatycznie' : ''} · silnik: ${r.engine} · źródła: ${r.sources.map(s => s.law).join('; ')}. ${r.disclaimer}`);
    } catch (err) { add(err.message, 'ai'); } chat.scrollTop = chat.scrollHeight; };
  const process = await api('/api/process');
  const saved = JSON.parse(localStorage.getItem('steps') || '{}');
  const steps = (key) => h('ol', { class: 'steps' }, process[key].map((s, i) => { const id = key + i, box = h('input', { type: 'checkbox', checked: !!saved[id], class: 'sr' });
    const li = h('li', { class: saved[id] ? 'done' : '' }, h('label', {}, box, h('b', {}, s.step), h('div', { class: 'sub' }, s.detail)));
    box.addEventListener('change', () => { saved[id] = box.checked; li.classList.toggle('done', box.checked); try { localStorage.setItem('steps', JSON.stringify(saved)); } catch { } }); return li; }));
  const costsOut = h('div'), taxOut = h('div');
  const costForm = h('form', { class: 'f', onsubmit: async e => { e.preventDefault(); const fd = new FormData(costForm);
    const r = await api('/api/costs/purchase', { body: { price: +fd.get('price'), property_type: fd.get('type'), market: fd.get('market'), first_home: !!fd.get('first'), mortgage: !!fd.get('mortgage'), agent_pct: +(fd.get('agent') || 0) } });
    costsOut.replaceChildren(costTable(r), h('p', {}, `Razem z ceną: ${zl(r.total_with_price)} (${r.share_pct}% ceny)`), h('ul', { class: 'note' }, r.notes.map(n => h('li', {}, n)))); } },
    h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Cena'), h('input', { name: 'price', type: 'number', min: 1, value: 600000 })),
      h('div', {}, h('label', {}, 'Typ'), h('select', { name: 'type' }, typeOptions('apartment', '—'))),
      h('div', {}, h('label', {}, 'Rynek'), h('select', { name: 'market' }, h('option', { value: 'secondary' }, 'wtórny'), h('option', { value: 'primary' }, 'pierwotny'))),
      h('div', {}, h('label', {}, 'Prowizja %'), h('input', { name: 'agent', type: 'number', min: 0, max: 10, step: .1, value: 0 }))),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'first' }), 'Pierwsze mieszkanie lub dom (zwolnienie z PCC)'),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'mortgage' }), 'Kredyt hipoteczny'), h('button', { class: 'btn small' }, 'Policz'));
  const taxForm = h('form', { class: 'f', onsubmit: async e => { e.preventDefault(); const fd = new FormData(taxForm);
    try { const r = await api('/api/costs/sale', { body: Object.fromEntries(['acquired_on', 'sold_on', 'sale_price', 'acquisition_cost', 'improvements', 'own_housing_spend'].map(k => [k, ['acquired_on', 'sold_on'].includes(k) ? fd.get(k) : +(fd.get(k) || 0)])) });
      taxOut.replaceChildren(h('p', { class: 'big' }, zl(r.tax)), h('p', {}, r.explanation)); } catch (err) { taxOut.replaceChildren(h('p', { class: 'err' }, err.message)); } } },
    h('div', { class: 'row' }, h('div', {}, h('label', {}, 'Data nabycia'), h('input', { name: 'acquired_on', type: 'date', required: true, value: '2023-05-10' })),
      h('div', {}, h('label', {}, 'Data sprzedaży'), h('input', { name: 'sold_on', type: 'date', required: true, value: '2026-12-18' })),
      h('div', {}, h('label', {}, 'Cena sprzedaży'), h('input', { name: 'sale_price', type: 'number', value: 750000 })),
      h('div', {}, h('label', {}, 'Koszt nabycia'), h('input', { name: 'acquisition_cost', type: 'number', value: 520000 })),
      h('div', {}, h('label', {}, 'Nakłady (remont)'), h('input', { name: 'improvements', type: 'number', value: 0 })),
      h('div', {}, h('label', {}, 'Wydane na własne cele mieszkaniowe'), h('input', { name: 'own_housing_spend', type: 'number', value: 0 }))), h('button', { class: 'btn small' }, 'Policz podatek'));
  app.append(h('h1', {}, 'Doradca'), h('p', { class: 'lead' }, 'Prowadzi przez zakup i sprzedaż: pytania i odpowiedzi z podstawą prawną, listy kontrolne, koszty i podatek. Odpowiedzi są generowane automatycznie i oznaczone; to informacja, nie porada prawna.'),
    h('div', { class: 'cols' }, h('section', { class: 'panel' }, h('h2', {}, 'Zapytaj'), chat, h('form', { class: 'searchbox', onsubmit: send }, q, h('button', { class: 'btn' }, 'Wyślij'))),
      h('section', { class: 'panel' }, h('h2', {}, 'Zakup krok po kroku'), steps('buy'), h('h2', {}, 'Sprzedaż krok po kroku'), steps('sell'))),
    h('div', { class: 'cols' }, h('section', { class: 'panel' }, h('h2', {}, 'Koszty zakupu'), costForm, costsOut), h('section', { class: 'panel' }, h('h2', {}, 'Podatek przy sprzedaży'), taxForm, taxOut)));
}

// ---------- market ----------
async function viewMarket(slug = 'kolobrzeg') {
  const loc = h('select', { onchange: () => location.hash = '#/rynek/' + loc.value }, locOptions(slug, '—'));
  const r = await api('/api/market/' + encodeURIComponent(slug));
  const rows = Object.entries(r.types).map(([k, t]) => h('tr', {}, h('td', {}, t.label), h('td', { class: 'n' }, t.offers), h('td', { class: 'n' }, t.asking_median_m2?.toLocaleString('pl-PL') ?? '—'),
    h('td', { class: 'n' }, t.transactions), h('td', { class: 'n' }, t.transaction_median_m2?.toLocaleString('pl-PL') ?? '—'),
    h('td', { class: 'n' }, t.asking_median_m2 && t.transaction_median_m2 ? Math.round(100 * (t.transaction_median_m2 / t.asking_median_m2 - 1)) + '%' : '—')));
  app.append(h('h1', {}, 'Rynek: ' + r.locality), h('p', { class: 'lead' }, 'Mediany cen ofertowych i transakcyjnych za m² według typu. Ceny ofertowe i transakcyjne są liczone osobno i nigdy nie są mieszane.'),
    h('div', { class: 'filters' }, loc),
    h('section', { class: 'panel' }, h('table', {}, h('thead', {}, h('tr', {}, ['Typ', 'Oferty', 'Mediana ofert zł/m²', 'Transakcje', 'Mediana transakcji zł/m²', 'Transakcje vs oferty'].map((c, i) => h('th', { class: i ? 'n' : '' }, c)))), h('tbody', {}, rows))),
    h('p', { class: 'note' }, META.model.synthetic_data ? 'Uwaga: wersja demonstracyjna działa na danych syntetycznych. Po podłączeniu RCN w tabeli pojawią się prawdziwe transakcje.' : ''));
}

// ---------- sources ----------
async function viewSources() {
  const r = await api('/api/sources'), url = h('input', { type: 'url', placeholder: 'https://… link do ogłoszenia na stronie, która na to pozwala' }), out = h('div');
  app.append(h('h1', {}, 'Źródła danych'), h('p', { class: 'lead' }, r.policy),
    h('section', { class: 'panel' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Źródło'), h('th', {}, 'Rodzaj'), h('th', {}, 'Licencja / podstawa'), h('th', {}, 'Stan'))),
      h('tbody', {}, r.sources.map(s => h('tr', {}, h('td', {}, s.name), h('td', {}, s.kind), h('td', {}, `${s.license}; ${s.legal_basis}`), h('td', {}, s.enabled ? 'włączone' : 'wymaga umowy')))))),
    h('section', { class: 'panel' }, h('h2', {}, 'Przeanalizuj link'), h('p', { class: 'sub' }, 'Wklej adres ogłoszenia ze strony, która nie zabrania automatycznego odczytu. Odczytamy dane strukturalne (cena, powierzchnia, miejsce) raz, na Twoje żądanie, i porównamy z wyceną.'),
      h('form', { class: 'searchbox', onsubmit: async e => { e.preventDefault(); out.replaceChildren(h('p', {}, 'Sprawdzam…'));
        try { const a = await api('/api/sources/analyze', { body: { url: url.value } });
          out.replaceChildren(h('p', {}, `Odczytano: ${a.facts.title || '—'} · ${zl(a.facts.price_pln)} · ${a.facts.area_m2 ? m2(a.facts.area_m2) : '—'} · ${a.facts.locality || 'miejscowość nieznana'}`),
            a.valuation ? h('p', {}, `Wycena: ${zl(a.valuation.mid_pln)} (80%: ${zl(a.valuation.low_pln)}–${zl(a.valuation.high_pln)})${a.gap_pct !== undefined ? ` · cena ${a.gap_pct > 0 ? 'wyższa' : 'niższa'} o ${Math.abs(a.gap_pct)}%` : ''}`) : h('p', { class: 'sub' }, 'Za mało danych do wyceny.'), h('p', { class: 'note' }, a.note));
        } catch (err) { out.replaceChildren(h('p', { class: 'err' }, err.message)); } } }, url, h('button', { class: 'btn' }, 'Analizuj')), out),
    h('section', { class: 'panel' }, h('h2', {}, 'Model wyceny'), h('div', { class: 'kpi' },
      h('div', {}, h('span', { class: 'sub' }, 'Wersja'), h('b', {}, META.model.model_version)), h('div', {}, h('span', { class: 'sub' }, 'Ofert w modelu'), h('b', {}, META.model.offers)),
      h('div', {}, h('span', { class: 'sub' }, 'Mediana błędu (walidacja krzyżowa)'), h('b', {}, META.model.cv_median_ape_pct + '%')), h('div', {}, h('span', { class: 'sub' }, 'Przedział'), h('b', {}, Math.round(META.model.interval_coverage * 100) + '%')))));
}

// ---------- account ----------
async function viewAccount() {
  if (!ME) {
    const out = h('p'), form = h('form', { class: 'f panel' },
      h('h2', {}, 'Logowanie i rejestracja'), h('label', {}, 'E-mail'), h('input', { name: 'email', type: 'email', required: true, autocomplete: 'email' }),
      h('label', {}, 'Hasło (min. 10 znaków)'), h('input', { name: 'password', type: 'password', required: true, minlength: 10, autocomplete: 'current-password' }),
      h('label', {}, 'Imię (rejestracja)'), h('input', { name: 'name' }),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'accept_terms' }), h('span', {}, 'Akceptuję ', h('a', { href: '/legal/regulamin' }, 'regulamin'), ' i ', h('a', { href: '/legal/prywatnosc' }, 'politykę prywatności'), ' (rejestracja)')),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'marketing_consent' }), 'Chcę dostawać informacje o nowych okazjach e-mailem (dobrowolne)'),
      h('div', { class: 'filters' }, h('button', { class: 'btn', value: 'login' }, 'Zaloguj'), h('button', { class: 'btn ghost', value: 'register' }, 'Załóż konto')), out);
    form.addEventListener('submit', async e => { e.preventDefault(); const fd = new FormData(form), action = e.submitter?.value || 'login';
      try { await api('/api/auth/' + action, { body: { email: fd.get('email'), password: fd.get('password'), name: fd.get('name') || '', accept_terms: !!fd.get('accept_terms'), marketing_consent: !!fd.get('marketing_consent') } }); await whoami(); location.hash = '#/konto'; route(); }
      catch (err) { out.className = 'err'; out.textContent = err.message; } });
    app.append(h('h1', {}, 'Konto'), form); return;
  }
  const ads = await api('/api/me/ads'), alerts = await api('/api/me/alerts');
  app.append(h('h1', {}, 'Witaj, ' + ME.name), h('div', { class: 'cols' },
    h('section', { class: 'panel' }, h('h2', {}, 'Moje ogłoszenia'), ads.items.length ? h('ul', {}, ads.items.map(a => h('li', {}, h('a', { href: '#', onclick: e => { e.preventDefault(); openListing(a.id); } }, a.title), ` — ${zl(a.price_pln)} · ${a.status}`))) : h('p', { class: 'sub' }, 'Brak.'), h('a', { class: 'btn small', href: '#/sprzedaj' }, 'Dodaj ogłoszenie')),
    h('section', { class: 'panel' }, h('h2', {}, 'Obserwowane wyszukiwania'), alerts.items.length ? alerts.items.map(a => h('div', {}, h('b', {}, a.query), h('span', { class: 'sub' }, ` — ${a.total} ofert`), h('ul', {}, a.top.map(t => h('li', {}, t.title, ' ', t.deal ? badge(t.deal.label) : ''))))) : h('p', { class: 'sub' }, 'Zapisz wyszukiwanie w zakładce Szukaj.'))),
    h('section', { class: 'panel' }, h('h2', {}, 'Twoje dane (RODO)'), h('div', { class: 'filters' },
      h('a', { class: 'btn ghost', href: '/api/me/export' }, 'Pobierz moje dane (JSON)'),
      h('button', { class: 'btn ghost', onclick: async () => { await api('/api/auth/logout', { body: {} }); ME = null; await whoami(); route(); } }, 'Wyloguj'),
      h('button', { class: 'btn warn', onclick: async () => { if (confirm('Usunąć konto? Ogłoszenia zostaną wycofane.')) { await api('/api/me', { method: 'DELETE', body: {} }); ME = null; await whoami(); location.hash = '#/szukaj'; } } }, 'Usuń konto')),
      ME.role === 'admin' ? h('p', {}, h('a', { href: '#/moderacja' }, 'Panel moderacji')) : null));
}
async function viewModeration() {
  const r = await api('/api/admin/notices'), t = await api('/api/transparency');
  app.append(h('h1', {}, 'Moderacja'), h('p', { class: 'lead' }, 'Zgłoszenia (DSA art. 16) i ogłoszenia zatrzymane przez automatyczne sygnały. Decyzję podejmuje człowiek i podaje uzasadnienie.'),
    h('section', { class: 'panel' }, h('h2', {}, 'Zgłoszenia'), r.items.map(n => { const st = h('input', { placeholder: 'Uzasadnienie decyzji (trafi do zgłaszającego i ogłoszeniodawcy)' });
      return h('div', { class: 'panel' }, h('b', {}, n.title), h('p', {}, `${META.notice_reasons[n.reason]}: ${n.explanation}`), h('p', { class: 'sub' }, `status: ${n.status}`),
        n.status === 'open' ? h('div', { class: 'filters' }, st, h('button', { class: 'btn warn small', onclick: async () => { await api(`/api/admin/notices/${n.id}/decision`, { body: { action: 'block', statement: st.value } }); route(); } }, 'Zablokuj'),
          h('button', { class: 'btn ghost small', onclick: async () => { await api(`/api/admin/notices/${n.id}/decision`, { body: { action: 'keep', statement: st.value } }); route(); } }, 'Pozostaw')) : null); })),
    h('section', { class: 'panel' }, h('h2', {}, 'Wstrzymane ogłoszenia'), r.drafts.map(d => h('div', {}, d.title, ' ', h('button', { class: 'btn small', onclick: async () => { await api(`/api/admin/ads/${d.id}/publish`, { body: {} }); route(); } }, 'Opublikuj')))),
    h('section', { class: 'panel' }, h('h2', {}, 'Raport przejrzystości'), h('pre', {}, JSON.stringify(t, null, 2))));
}

// ---------- start ----------
function flash(text) { const b = $('#banner'); b.textContent = text; b.classList.add('show'); setTimeout(() => b.classList.remove('show'), 5000); }
async function whoami() { ME = (await api('/api/me')).user; $('#account').textContent = ME ? ME.name : 'Zaloguj'; }
(async () => {
  META = await api('/api/meta');
  await whoami();
  if (META.model.synthetic_data) { const b = $('#banner'); b.textContent = 'Wersja demonstracyjna: oferty i transakcje są syntetyczne. Wyceny pokazują działanie modelu, nie rzeczywisty rynek.'; b.classList.add('show'); }
  addEventListener('hashchange', route);
  $('#detail').addEventListener('click', e => { if (e.target.id === 'detail') e.target.close(); });
  route();
})();
window.reai = { openListing, api };
