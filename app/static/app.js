'use strict';
const $ = s => document.querySelector(s);
const f = $('#f'), list = $('#list'), docEl = $('#doc'), panel = $('#panel'), statusEl = $('#status');
const el = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k in e && k !== 'list' ? e[k] = v : e.setAttribute(k, v);
  e.append(...kids.filter(x => x != null && x !== ''));
  return e;
};
const nf = new Intl.NumberFormat('pl-PL');
const num = n => nf.format(n);
const plural = (n, a, b, c) => n === 1 ? a : (n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14)) ? b : c;
const day = s => s ? s.split('-').reverse().join('.') : '';
const stamp = s => s ? new Date(s).toLocaleString('pl-PL', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'}) : '';
const FILTERS = ['sad', 'rodzaj', 'wynik', 'od', 'do', 'sort'];
let info = {}, lastList = null, seq = 0;

async function api(url, opt) {
  const r = await fetch(url, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Coś poszło nie tak (' + r.status + ').');
  return j;
}
// Adres strony trzyma całe wyszukiwanie, więc działa "wstecz" i zakładki.
const params = () => new URLSearchParams(location.hash.slice(1));
const go = p => { const h = '#' + p; h === location.hash ? route(true) : location.hash = h; };
function formParams() {
  const p = new URLSearchParams(), q = f.q.value.trim();
  if (q) p.set('q', q);
  for (const k of FILTERS) { const v = f.elements[k].value.trim(); if (v && v !== 'trafnosc') p.set(k, v); }
  if (!f.odmiana.checked) p.set('odmiana', '0');
  return p;
}
function fill(p) {
  f.q.value = p.get('q') || '';
  for (const k of FILTERS) {
    const e = f.elements[k], v = p.get(k) || (k === 'sort' ? 'trafnosc' : '');
    if (e.tagName === 'SELECT' && v && ![...e.options].some(o => o.value === v)) e.append(new Option(v, v));
    e.value = v;
  }
  f.odmiana.checked = p.get('odmiana') !== '0';
  const n = FILTERS.filter(k => p.get(k)).length + (p.get('odmiana') === '0');
  $('#fcount').textContent = n ? ' (' + n + ')' : '';
  $('#clear').hidden = !n;
  for (const k of FILTERS) f.elements[k].classList.toggle('set', !!p.get(k));
}
function marked(t, hits, sygn = []) {
  const out = [], ev = [...hits.map(h => [...h, 'm']), ...sygn.filter(s => !hits.some(h => h[0] < s[1] && h[1] > s[0])).map(s => [...s, 's'])].sort((a, b) => a[0] - b[0]);
  let i = 0;
  for (const [a, b, k] of ev) {
    if (a < i) continue;
    out.push(t.slice(i, a));
    const s = t.slice(a, b);
    out.push(k === 'm' ? el('mark', {}, s) : el('a', {href: '#' + new URLSearchParams({q: s.replace(/\s+/g, ' ')})}, s));
    i = b;
  }
  out.push(t.slice(i));
  return out;
}
const outcome = d => d.wynik ? el('span', {className: 'w ' + d.wynik.split(' ')[0]}, d.wynik) : null;
const msg = (h, ...p) => el('div', {className: 'msg'}, el('h2', {}, h), ...p.map(x => typeof x === 'string' ? el('p', {}, x) : x));

function hint() {
  const row = (q, d) => el('li', {}, el('a', {href: '#' + new URLSearchParams({q})}, el('b', {}, q), el('span', {}, d)));
  return el('div', {className: 'home'},
    el('h1', {}, 'Orzeczenia sądów administracyjnych'),
    el('p', {id: 'home-n'}, homeText()),
    el('h2', {}, 'Jak szukać'),
    el('ul', {},
      row('opłata dodatkowa parkowanie', 'Wszystkie słowa naraz, także odmienione'),
      row('"numer rejestracyjny"', 'Dokładnie taka fraza'),
      row('zarzut "art. 34 § 2"', 'Słowo i konkretny przepis'),
      row('parkowanie -"karta parkingowa"', 'Minus wyklucza'),
      row('omyłka LUB pomyłka', 'Wystarczy jedno z dwóch'),
      row('I GSK 1087/24', 'Sygnatura prowadzi prosto do sprawy')));
}
function homeText() {
  const s = info.stan;
  return s?.n ? `${num(s.n)} orzeczeń NSA i WSA, najnowsze z ${day(s.do)}. Całość leży na tym serwerze.` : 'Pełna baza NSA i WSA na własnym serwerze.';
}
async function search(p) {
  const my = ++seq, key = [...p].filter(([k]) => k !== 'id').map(x => x.join('=')).join('&');
    const blank = ![...p.keys()].some(k => !['id', 'strona', 'sort', 'odmiana'].includes(k));
  document.body.classList.toggle('start', blank && !p.get('id'));
  if (key === lastList) return;
  if (blank) {
    lastList = key; list.replaceChildren(hint()); return;
  }
  const a = new URLSearchParams(p); a.delete('id');
  const slow = setTimeout(() => list.replaceChildren(el('p', {className: 'count'}, 'Szukam…')), 250);
  try {
    const r = await api('/api/szukaj?' + a);
    if (my !== seq) return;
    clearTimeout(slow); lastList = key;
    if (!r.ile) {
      list.replaceChildren(msg('Nic nie znalazłem', 'Spróbuj mniejszej liczby słów, wyrzuć cudzysłów albo poluzuj filtry.'));
      return;
    }
    const n = (r.wiecej ? 'Ponad ' : '') + num(r.ile) + ' ' + plural(r.ile, 'orzeczenie', 'orzeczenia', 'orzeczeń');
    const link = (d, t) => {
      const x = new URLSearchParams(a); x.set('strona', r.strona + d);
      const ok = r.strona + d >= 1 && r.strona + d <= r.stron;
      return ok ? el('a', {className: 'btn', href: '#' + x}, t) : el('span');
    };
    list.replaceChildren(el('p', {className: 'count'}, n), ...r.wyniki.map(d => {
      const x = new URLSearchParams(a); x.set('id', d.id);
      const h = el('a', {className: 'hit', href: '#' + x},
        el('div', {className: 'top'}, el('b', {}, d.sygnatura || 'bez sygnatury'), el('span', {className: 'when'}, day(d.data))),
        el('div', {className: 'sub'}, [d.rodzaj, d.sad].filter(Boolean).join(', '), d.wynik ? ' · ' : '', outcome(d)),
        ...d.frag.map(s => el('p', {className: 'frag'}, s.pre ? '… ' : '', ...marked(s.t, s.h), s.post ? ' …' : '')));
      h.dataset.id = d.id;
      return h;
    }), r.stron > 1 ? el('nav', {className: 'pages'}, link(-1, 'Poprzednie'), `${r.strona} z ${r.stron}`, link(1, 'Następne')) : '');
    list.scrollTop = 0;
    current(p.get('id'));
  } catch (e) {
    clearTimeout(slow);
    if (my === seq) { lastList = null; list.replaceChildren(msg('Nie wyszło', e.message)); }
  }
}
function current(id) {
  list.querySelectorAll('.hit').forEach(h => h.setAttribute('aria-current', String(h.dataset.id === id)));
}
let openKey = '';
async function open(p) {
  const id = p.get('id');
  document.body.classList.toggle('reading', !!id);
  current(id);
  if (!id) { openKey = ''; docEl.replaceChildren(el('p', {className: 'empty'}, 'Wybierz orzeczenie z listy')); document.title = 'Orzeczenia NSA i WSA'; return; }
  const a = new URLSearchParams({q: p.get('q') || '', odmiana: p.get('odmiana') || '1'}), key = id + a;
  if (key === openKey) return;
  openKey = key;
  const back = new URLSearchParams(p); back.delete('id');
  const backBtn = el('a', {className: 'btn back', href: '#' + back}, 'Lista');
  try {
    const d = await api(`/api/orzeczenie/${encodeURIComponent(id)}?${a}`);
    if (openKey !== key) return;
    document.title = d.sygnatura || 'Orzeczenie';
    const paras = s => {
      const out = []; let pos = 0;
      for (const line of s.t.split('\n')) {
        const end = pos + line.length, inl = r => r.filter(x => x[0] >= pos && x[1] <= end).map(x => [x[0] - pos, x[1] - pos]);
        if (line.trim()) out.push(el('p', {}, ...marked(line, inl(s.h), inl(s.s))));
        pos = end + 1;
      }
      return out;
    };
    const cite = [d.rodzaj, d.sad, d.data && 'z ' + day(d.data), d.sygnatura && 'sygn. ' + d.sygnatura].filter(Boolean).join(' ');
    const nav = el('div', {className: 'nav'}), copy = el('button', {className: 'btn', type: 'button', title: 'Kopiuje sąd, datę i sygnaturę'}, 'Kopiuj');
    copy.onclick = async () => {
      const ta = el('textarea', {value: cite}); docEl.append(ta); ta.select();
      const ok = document.execCommand('copy'); ta.remove();
      copy.textContent = ok ? 'Skopiowane' : cite; setTimeout(() => copy.textContent = 'Kopiuj', 1800);
    };
    docEl.replaceChildren(
      el('div', {className: 'bar'}, backBtn, el('span', {className: 'short'}, d.sygnatura), nav, el('span', {className: 'grow'}), copy,
        d.zrodlo ? el('a', {className: 'btn', href: d.zrodlo, target: '_blank', rel: 'noreferrer'}, el('span', {className: 'long'}, 'Zobacz w\u00a0'), 'CBOSA') : ''),
      el('div', {className: 'body'},
        el('h1', {}, d.sygnatura || 'Bez sygnatury'),
        el('div', {className: 'sub'}, [d.rodzaj, d.sad, day(d.data)].filter(Boolean).join(', ')),
        d.wynik_txt || d.wynik ? el('p', {className: 'res ' + (d.wynik || '').split(' ')[0]}, d.wynik_txt || d.wynik) : '',
        el('p', {className: 'save'}, 'Zapisz: ', el('a', {href: `/api/plik/${d.id}.pdf`, download: ''}, 'PDF'),
          el('a', {href: `/api/plik/${d.id}.md`, download: ''}, 'Markdown')),
        d.meta.length ? el('details', {className: 'meta'}, el('summary', {}, 'Skład, organ i powołane przepisy'),
          el('dl', {}, ...d.meta.flatMap(([k, v, s]) => [el('dt', {}, k), el('dd', {}, ...marked(v, [], s))]))) : '',
        d.inne.length ? el('details', {className: 'meta'}, el('summary', {}, `Inne orzeczenia w tej sprawie (${d.inne.length})`),
          el('ul', {}, ...d.inne.map(x => { const n = new URLSearchParams(p); n.set('id', x.id);
            return el('li', {}, el('a', {href: '#' + n}, [x.rodzaj, day(x.data)].filter(Boolean).join(', ')), x.wynik ? ' · ' : '', outcome(x)); }))) : '',
        ...d.sekcje.flatMap(s => [el('h2', {}, s.l), el('div', {className: 'txt'}, ...paras(s))])));
    docEl.scrollTop = 0;
    const marks = [...docEl.querySelectorAll('.txt mark')];
    if (marks.length) {
      let i = -1;
      const pos = el('span', {}, `0 z ${marks.length}`);
      const step = n => {
        marks[i]?.classList.remove('on');
        i = (Math.max(i, n < 0 ? 0 : -1) + n + marks.length) % marks.length;
        marks[i].classList.add('on'); marks[i].scrollIntoView({block: 'center'});
        pos.textContent = `${i + 1} z ${marks.length}`;
      };
      nav.append(el('button', {className: 'btn', type: 'button', ariaLabel: 'Poprzednie trafienie', onclick: () => step(-1)}, '↑'),
        el('button', {className: 'btn', type: 'button', ariaLabel: 'Następne trafienie', onclick: () => step(1)}, '↓'), pos);
    }
  } catch (e) {
    openKey = '';
    docEl.replaceChildren(el('div', {className: 'bar back'}, backBtn), msg('Nie udało się otworzyć', e.message));
  }
}
function route(force) {
  const p = params();
  if (force === true) lastList = null;
  fill(p); search(p); open(p);
}
addEventListener('hashchange', route);
f.addEventListener('submit', e => { e.preventDefault(); f.q.blur(); go(formParams()); });
$('#filters').addEventListener('change', () => { if (f.reportValidity()) go(formParams()); });

const gb = n => (n / 1e9).toLocaleString('pl-PL', {maximumFractionDigits: 1, minimumFractionDigits: 1}) + ' GB';
function drawStatus() {
  const s = info, w = s.praca, n = s.stan?.n || 0;
  let cls = 'ok', t = `do ${day(s.stan?.do)}`, lead = `${num(n)} orzeczeń, `;
  if (w?.co === 'pobieranie') { cls = 'busy'; t = `Pobieram ${w.z ? Math.floor(100 * w.ile / w.z) : 0}%`; }
  else if (w?.co === 'sprawy') { cls = 'busy'; t = `Czytam sprawy: ${num(w.ile)}`; }
  else if (w?.co === 'import') { cls = 'busy'; t = `Importuję ${w.z ? Math.floor(100 * w.ile / w.z) : 0}%`; }
  else if (s.blad) { cls = 'err'; t = 'Aktualizacja nie poszła'; }
  else if (s.uwaga) { cls = 'busy'; t = `Dawno nic nowego, do ${day(s.stan?.do)}`; }
  else if (!n) { cls = 'busy'; t = 'Startuję'; }
  statusEl.className = cls;
  statusEl.lastElementChild.replaceChildren(cls === 'ok' ? el('span', {className: 'lead'}, lead) : '', t);
  const hn = $('#home-n'); if (hn) hn.textContent = homeText();
  if (panel.hidden) return;
  const k = [];
  if (s.blad) k.push(el('p', {className: 'err-t'}, s.blad.tekst));
  if (s.uwaga) k.push(el('p', {className: 'err-t'}, s.uwaga));
  if (w?.co === 'pobieranie') k.push(el('p', {}, `Pobieram ${w.plik}: ${gb(w.ile)} z ${gb(w.z)}`), el('progress', {max: w.z || 1, value: w.ile}));
  if (w?.co === 'sprawy') k.push(el('p', {}, `Czytam sygnatury spraw z ${w.plik}: ${num(w.ile)}. Zaraz potem ruszą orzeczenia.`));
  if (w?.co === 'import') k.push(el('progress', {max: w.z || 1, value: w.ile}), el('p', {}, `Importuję ${w.plik}: ${num(w.ile)} z ${num(w.z || 0)} orzeczeń` + (w.tempo ? `, ${num(w.tempo)} na sekundę` : '') + '. Możesz już szukać w tym, co weszło.'));
  if (n) k.push(el('p', {}, `W bazie: ${num(n)} orzeczeń, od ${day(s.stan.od)} do ${day(s.stan.do)}.`));
  if (s.sprawdzono) k.push(el('p', {}, `Ostatnie udane sprawdzenie: ${stamp(s.sprawdzono)}.` + (!w && s.nastepne ? ` Następne: ${stamp(s.nastepne)}.` : '')));
  if (s.pliki?.length) k.push(el('table', {}, el('tr', {}, ...['Paczka', 'Orzeczeń', 'Nowe i zmienione', 'Stan'].map(x => el('th', {}, x))),
    ...s.pliki.map(p => el('tr', {}, el('td', {}, p.name), el('td', {}, num(p.ile)), el('td', {}, num(p.nowe)), el('td', {}, p.status)))));
  const b = el('button', {className: 'btn', type: 'button', disabled: !!w}, 'Sprawdź teraz');
  b.onclick = async () => { b.disabled = true; try { await api('/api/sprawdz', {method: 'POST'}); setTimeout(poll, 6000); } catch (e) { b.textContent = e.message; } };
  panel.replaceChildren(...k, b);
}
let timer;
async function poll() {
  clearTimeout(timer);
  try {
    info = await api('/api/stan');
    const sel = $('#sad'), have = new Set([...sel.options].map(o => o.value));
    for (const x of info.sady || []) if (!have.has(x.sad)) sel.append(new Option(x.sad, x.sad));
    drawStatus();
  } catch { statusEl.className = 'err'; statusEl.lastElementChild.textContent = 'Brak połączenia'; }
  timer = setTimeout(poll, info.praca ? 4000 : 60000);
}
statusEl.onclick = () => { panel.hidden = !panel.hidden; statusEl.setAttribute('aria-expanded', String(!panel.hidden)); drawStatus(); };
const closePanel = () => { panel.hidden = true; statusEl.setAttribute('aria-expanded', 'false'); };
addEventListener('click', e => { if (!panel.hidden && !e.composedPath().some(x => x === panel || x === statusEl)) closePanel(); });
addEventListener('keydown', e => { if (e.key === 'Escape' && !panel.hidden) { closePanel(); statusEl.focus(); } });
$('#clear').onclick = () => { const p = new URLSearchParams(), q = params().get('q'); if (q) p.set('q', q); go(p); };

// Filtry: na szerokim ekranie zawsze widoczne, na telefonie zwinięte.
const wide = matchMedia('(min-width:861px)');
const fold = () => { $('#filters').open = wide.matches; };
wide.addEventListener('change', fold); fold();

const THEMES = {auto: 'jak w systemie', light: 'jasny', dark: 'ciemny'}, themeBtn = $('#theme');
function theme(t, save) {
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  themeBtn.dataset.t = t;
  themeBtn.title = 'Motyw: ' + THEMES[t]; themeBtn.setAttribute('aria-label', themeBtn.title + '. Zmień');
  if (save) try { localStorage.setItem('motyw', t); } catch {}
}
theme(document.documentElement.dataset.theme || 'auto');
themeBtn.onclick = () => {
  const k = Object.keys(THEMES); theme(k[(k.indexOf(themeBtn.dataset.t) + 1) % 3], true);
};
addEventListener('keydown', e => { if (e.key === '/' && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); f.q.select(); } });
if (wide.matches && !params().size) f.q.focus();
route(); poll();
