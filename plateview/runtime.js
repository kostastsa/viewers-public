'use strict';
// plateview: the pv library inside a plate. The plate runs in a sandbox with no network. pv asks the frame of plateview
// for data files and images by messages, and the frame asks the server, which gives only the files that the plate may
// read. In an exported plate (window.__PV_BUNDLE), the data and the images are in the file itself.
// The components are viewkit/web/components.js (PV). README.md lists the pv functions.
(() => {
  const BUNDLE = window.__PV_BUNDLE || null;
  const pending = new Map();
  let seq = 0;
  const watchers = new Map();  // path -> Set of functions that get the data again when the file changes
  const cache = new Map();     // path -> Promise of the data
  const urls = new Map();      // path -> Promise of a blob URL

  function ask(op, path) {
    if (BUNDLE) {
      if (op === 'data') {
        const d = BUNDLE.data[path];
        if (!d) return Promise.reject(new Error(`This export has no data for ${path}.`));
        return d.error ? Promise.reject(new Error(d.error)) : Promise.resolve(d);
      }
      if (op === 'glossary') {
        const g = (BUNDLE.glossary || {})[path];
        return g ? Promise.resolve(g.entries) : Promise.reject(new Error(`This export has no glossary ${path}.`));
      }
      if (op === 'json') {
        const j = (BUNDLE.json || {})[path];
        if (!j) return Promise.reject(new Error(`This export has no JSON file ${path}.`));
        return j.error ? Promise.reject(new Error(j.error)) : Promise.resolve(j.json);
      }
      const f = BUNDLE.files[path];
      if (!f) return Promise.reject(new Error(`This export has no file ${path}.`));
      const bin = atob(f.b64), buf = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      return Promise.resolve({type: f.type, buf: buf.buffer});
    }
    if (parent === window) return Promise.reject(new Error('This plate has no data here. Open it with plateview, or use its Export.'));
    return new Promise((resolve, reject) => {
      const id = ++seq;
      pending.set(id, {resolve, reject});
      parent.postMessage({pv: 1, id, op, path}, '*');
    });
  }

  addEventListener('message', ev => {
    if (ev.source !== parent) return;
    const m = ev.data;
    if (!m || m.pv !== 1) return;
    if (m.id && !m.op) {  // a reply to ask() has no op (the message 'show' of a comment has an id too)
      const p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      if (m.error) p.reject(new Error(m.error)); else p.resolve(m.value);
      return;
    }
    if (m.op === 'changed') {
      for (const path of m.paths || []) {
        cache.delete(path);
        if (urls.has(path)) { urls.get(path).then(u => URL.revokeObjectURL(u), () => {}); urls.delete(path); }
        for (const fn of watchers.get(path) || []) fn();
      }
    } else if (m.op === 'theme') setTheme(m.theme);
    else if (m.op === 'fonts') setFonts(m.fonts);
    else if (C.onMessage) C.onMessage(m);  // the comments (bridge, below)
  });

  // ------------------------------------------------------------ theme
  function setTheme(t) {
    if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
    document.dispatchEvent(new CustomEvent('pv:theme'));
  }
  setTheme(new URLSearchParams(location.search).get('theme'));

  // ------------------------------------------------------------ the fonts (the Aa menu of the frame)
  // {title, text: a name of FONTS; ts, xs: the steps of the size of the titles (10 % each) and of the text (1 px of
  // 15 px each)}. Only these names and steps in their limits: the default of a value removes its token, so the plate
  // keeps its own fonts and sizes. A deck keeps the look of its stylesheet.
  const FONTS = {
    condensed: '"IBM Plex Sans Condensed", "Avenir Next Condensed", "Arial Narrow", system-ui, sans-serif',
    sans: '"IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif',
    serif: '"Iowan Old Style", Charter, "Palatino Linotype", Georgia, serif',
    mono: '"IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace',
  };
  let fonts = {};
  function setFonts(f) {
    if (!f || typeof f !== 'object') return;
    fonts = f;
    if (document.querySelector('main.pv-deck')) f = {};
    const st = document.documentElement.style;
    const step = (v, lo, hi) => Number.isInteger(v) ? Math.max(lo, Math.min(hi, v)) : 0;
    const set = (k, v) => { if (v == null) st.removeProperty(k); else st.setProperty(k, v); };
    set('--display', f.title !== 'condensed' && FONTS[f.title] || null);
    set('--body', f.text !== 'sans' && FONTS[f.text] || null);
    const ts = step(f.ts, -3, 6), xs = step(f.xs, -3, 7);
    set('--pv-title', ts ? String(1 + ts / 10) : null);
    set('--pv-text', xs ? String((15 + xs) / 15) : null);
  }
  try { setFonts(JSON.parse(new URLSearchParams(location.search).get('fonts') || 'null')); } catch (e) { /* the default fonts */ }
  document.addEventListener('DOMContentLoaded', () => setFonts(fonts));  // now it is known if the plate is a deck
  const theme = () => document.documentElement.dataset.theme ||
    (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');

  // ------------------------------------------------------------ errors go to the frame, so you see them
  const report = msg => { if (!BUNDLE) parent.postMessage({pv: 1, op: 'error', message: String(msg).slice(0, 600)}, '*'); };
  // "ResizeObserver loop …" is a notice of the browser, not an error of the plate (a chart draws again in its resize).
  // Safari gives this notice to the sandboxed frame as "Script error." with no line. The scripts of a plate are inline,
  // so an error of the plate always has a line: "Script error." without a line never comes from the plate.
  addEventListener('error', e => {
    const m = e.message || '';
    if (/^ResizeObserver loop/.test(m) || (/^Script error\.?$/.test(m) && !e.lineno)) return;
    report(m + (e.lineno ? ` (line ${e.lineno})` : ''));
  });
  addEventListener('unhandledrejection', e => report(e.reason && e.reason.message || e.reason));

  // ------------------------------------------------------------ data
  const data = path => {
    if (!cache.has(path)) {
      const p = ask('data', path);
      cache.set(path, p);
      p.catch(() => cache.delete(path));
    }
    return cache.get(path);
  };
  // fn(data) now, and again each time the file changes. Returns a function that stops it.
  function watch(path, fn, onError) {
    const run = () => data(path).then(fn, e => (onError ? onError(e) : report(e.message)));
    if (!watchers.has(path)) watchers.set(path, new Set());
    watchers.get(path).add(run);
    run();
    return () => watchers.get(path).delete(run);
  }
  // Any JSON file (a JSON Lines file as a list), as it is. Its key in the caches is "json:" and the path.
  const json = path => {
    const key = 'json:' + path;
    if (!cache.has(key)) {
      const p = ask('json', path);
      cache.set(key, p);
      p.catch(() => cache.delete(key));
    }
    return cache.get(key);
  };
  function watchJSON(path, fn, onError) {
    const key = 'json:' + path, run = () => json(path).then(fn, e => (onError ? onError(e) : report(e.message)));
    if (!watchers.has(key)) watchers.set(key, new Set());
    watchers.get(key).add(run);
    run();
    return () => watchers.get(key).delete(run);
  }
  const records = d => d.rows.map(r => Object.fromEntries(d.columns.map((c, i) => [c, r[i]])));
  function fromRecords(list, columns) {
    const cols = columns || [...new Set(list.flatMap(o => Object.keys(o)))];
    return {columns: cols, rows: list.map(o => cols.map(c => o[c] ?? null))};
  }
  // A blob URL of an image (a PDF figure becomes a PNG on the server).
  const url = path => {
    if (!urls.has(path)) {
      const p = ask('file', path).then(f => URL.createObjectURL(new Blob([f.buf], {type: f.type})));
      urls.set(path, p);
      p.catch(() => urls.delete(path));
    }
    return urls.get(path);
  };
  // Load files now, so that Export has them (Export holds the files that the plate has loaded).
  const need = paths => Promise.allSettled([].concat(paths).map(p => /\.(csv|tsv|json|jsonl)$/i.test(p) ? data(p) : url(p)));

  // ------------------------------------------------------------ components
  const target = t => (typeof t === 'string' ? document.querySelector(t) : t);
  const toast = msg => {
    let box = document.getElementById('pv-toast');
    if (!box) { box = document.createElement('div'); box.id = 'pv-toast'; document.body.append(box); }
    const t = document.createElement('div');
    t.className = 'pv-toastmsg';
    t.textContent = msg;
    box.append(t);
    setTimeout(() => t.remove(), 3000);
  };
  const CTX = {toast, theme, data: p => data(p),
               cellThreads: a => C.marks.filter(m => m.anchor.col != null && sameCell(m.anchor, a)).map(m => m.id),
               cellClick: (a, td, text) => { if (BRIDGE) post({op: 'cell', anchor: a, text, rect: rectOf(td)}); },
               cellClear: () => { if (BRIDGE) post({op: 'uncell'}); }};
  function errorIn(host, e) {
    const b = document.createElement('div');
    b.className = 'pv-error';
    b.textContent = e && e.message ? e.message : String(e);
    host.replaceChildren(b);
  }
  // One component in each box: a new pv.table, pv.grid, pv.chart or pv.figure in the same element (for example after a
  // click on a control) stops the watch of the old one, and a late answer for the old file does not draw. Else the old
  // file draws over the new view when it changes or when its answer comes last.
  function claim(host) {
    if (host.pvStop) host.pvStop();
    const gen = (host.pvGen || 0) + 1;
    host.pvGen = gen;
    return () => host.pvGen === gen;
  }
  // A table, grid or chart of a data file (a path) or of data ({columns, rows}). It draws again when the file changes.
  // opts: the options of the component (see README.md), and prepare(d) -> d, a function that changes the data first.
  function component(kind) {
    return (where, source, opts = {}) => {
      const host = target(where);
      if (!host) { report(`pv.${kind}: no element ${where}`); return null; }
      const current = claim(host);
      const draw = d => {
        if (!current()) return;
        try {
          const dd = opts.prepare ? opts.prepare(d) : d;
          // the key of a table names it in a cell comment: the data file, or opts.key
          PV.make(kind, host, dd, {...opts, key: opts.key || (typeof source === 'string' ? source : undefined)}, CTX);
        } catch (e) { errorIn(host, e); report(`pv.${kind}: ${e.message}`); }
      };
      if (typeof source === 'string') {
        const stop = watch(source, draw, e => { if (current()) errorIn(host, e); });
        host.pvStop = stop;
        return stop;
      }
      host.pvStop = null;
      draw(source);
      return () => {};
    };
  }
  // A figure: an image file (PNG, JPEG, GIF, WebP, SVG, or the first page of a PDF). A click opens it large.
  function figure(where, path, opts = {}) {
    const host = target(where);
    if (!host) { report(`pv.figure: no element ${where}`); return null; }
    const f = document.createElement('figure'), img = document.createElement('img');
    f.className = 'pv-figure' + (opts.plain ? ' plain' : '');
    img.alt = opts.alt || opts.caption || path;
    f.append(img);
    if (opts.caption) { const c = document.createElement('figcaption'); c.textContent = opts.caption; f.append(c); }
    img.addEventListener('click', () => PV.lightbox(img));
    const current = claim(host);
    host.replaceChildren(f);
    const load = () => url(path).then(u => { if (current()) img.src = u; }, e => { if (current()) errorIn(host, e); });
    if (!watchers.has(path)) watchers.set(path, new Set());
    watchers.get(path).add(load);
    host.pvStop = () => watchers.get(path).delete(load);
    load();
    return f;
  }

  // ------------------------------------------------------------ controls
  // Segmented buttons: options [[value, label], ...]. onChange(value). Returns {value, set(v)}.
  function seg(where, {options, value, onChange, label}) {
    const host = target(where), box = document.createElement('div');
    box.className = 'pv-seg';
    box.setAttribute('role', 'group');
    if (label) box.setAttribute('aria-label', label);
    const ctl = {value};
    const paint = () => box.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === String(ctl.value))));
    for (const o of options) {
      const [v, text] = Array.isArray(o) ? o : [o, o];
      const b = document.createElement('button');
      b.type = 'button'; b.dataset.v = String(v); b.innerHTML = String(text);
      b.addEventListener('click', () => { ctl.value = v; paint(); if (onChange) onChange(v); });
      box.append(b);
    }
    ctl.set = v => { ctl.value = v; paint(); if (onChange) onChange(v); };
    paint();
    host.replaceChildren(box);
    return ctl;
  }
  // A select: options [[value, label], ...].
  function select(where, {options, value, onChange, label}) {
    const host = target(where), s = document.createElement('select');
    s.className = 'pv-select';
    if (label) s.setAttribute('aria-label', label);
    for (const o of options) {
      const [v, text] = Array.isArray(o) ? o : [o, o];
      const op = document.createElement('option');
      op.value = String(v); op.textContent = String(text);
      s.append(op);
    }
    if (value != null) s.value = String(value);
    s.addEventListener('change', () => onChange && onChange(s.value));
    host.replaceChildren(s);
    return {get value() { return s.value; }, set(v) { s.value = String(v); if (onChange) onChange(s.value); }};
  }

  // ------------------------------------------------------------ comments: the bridge to the frame
  // The frame cannot see into the sandbox. The plate tells the frame what the user selects (words, or a cell of a
  // table), and paints the marks of the comments that the frame sends. The plate never changes the comments: only the
  // frame does, from its own buttons. An exported plate has no frame and no bridge.
  function bridge() {
    const SKIP = 'script, style, textarea, select, option, .pv-ui, #pv-toast, .pv-error';
    const CONTEXT = 40;
    const HL = typeof CSS !== 'undefined' && CSS.highlights && typeof Highlight !== 'undefined';
    let T = null, lost = '', sel = false, timer = 0;
    const ranges = new Map();  // thread id -> the Range of its words
    function plateText() {
      if (T) return T;
      const segs = [];
      let s = '';
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
        acceptNode: n => (n.parentElement && n.parentElement.closest(SKIP)) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT});
      for (let n = w.nextNode(); n; n = w.nextNode()) { segs.push({node: n, start: s.length, len: n.data.length}); s += n.data; }
      T = {s, segs};
      return T;
    }
    function offsetOf(node, off) {
      const t = plateText();
      if (node.nodeType === 3) { const g = t.segs.find(x => x.node === node); if (g) return g.start + off; }
      const r = document.createRange();
      r.setStart(node, off);
      for (const g of t.segs) if (r.comparePoint(g.node, 0) >= 0) return g.start;
      return t.s.length;
    }
    function pointAt(off, end) {
      const t = plateText();
      for (const g of t.segs) if (off < g.start + g.len || (end && off === g.start + g.len)) return [g.node, Math.min(g.len, Math.max(0, off - g.start))];
      const last = t.segs[t.segs.length - 1];
      return last ? [last.node, last.len] : [document.body, 0];
    }
    function rangeOf(a, b) { const r = document.createRange(); r.setStart(...pointAt(a, false)); r.setEnd(...pointAt(b, true)); return r; }
    const commonEnd = (x, y) => { let k = 0; while (k < x.length && k < y.length && x[x.length - 1 - k] === y[y.length - 1 - k]) k++; return k; };
    const commonStart = (x, y) => { let k = 0; while (k < x.length && k < y.length && x[k] === y[k]) k++; return k; };
    // The words of an anchor: the exact words with the best fit of the words before and after them, else the same
    // letters without spaces.
    function locate(an) {
      const text = plateText().s, q = an.quote;
      let best = null;
      for (let i = text.indexOf(q); i >= 0; i = text.indexOf(q, i + 1)) {
        const score = commonEnd(text.slice(Math.max(0, i - CONTEXT), i), an.prefix || '') +
                      commonStart(text.slice(i + q.length, i + q.length + CONTEXT), an.suffix || '');
        if (!best || score > best.score) best = {a: i, b: i + q.length, score};
      }
      if (best) return best;
      const squeeze = s => { const c = [], idx = []; for (let i = 0; i < s.length; i++) { if (/\s/.test(s[i])) continue; c.push(s[i].toLowerCase()); idx.push(i); } return {s: c.join(''), idx}; };
      const Tq = squeeze(text), Q = squeeze(q).s;
      if (!Q) return null;
      const i = Tq.s.indexOf(Q);
      return i < 0 ? null : {a: Tq.idx[i], b: Tq.idx[i + Q.length - 1] + 1};
    }
    function findCell(a) {
      for (const box of document.querySelectorAll('.pv-table, .pv-grid')) {
        if (box.dataset.table !== a.table || !box.pvFind) continue;
        const td = box.pvFind(a);
        if (td) return td;
      }
      return null;
    }
    // Paint the marks, and tell the frame which comments have no place in the plate now.
    function paint() {
      ranges.clear();
      const marks = [], act = [], dr = [], gone = [];
      for (const m of C.marks) {
        if (m.anchor.col != null) { if (!findCell(m.anchor)) gone.push(m.id); continue; }
        const loc = locate(m.anchor);
        if (!loc) { gone.push(m.id); continue; }
        const r = rangeOf(loc.a, loc.b);
        ranges.set(m.id, r);
        (m.id === C.active ? act : marks).push(r);
      }
      if (C.draft && C.draft.quote) { const loc = locate(C.draft); if (loc) dr.push(rangeOf(loc.a, loc.b)); }
      if (HL) {
        CSS.highlights.set('pv-mark', new Highlight(...marks));
        CSS.highlights.set('pv-active', new Highlight(...act));
        CSS.highlights.set('pv-draft', new Highlight(...dr));
      }
      document.querySelectorAll('td.cact').forEach(td => td.classList.remove('cact'));
      const am = C.marks.find(m => m.id === C.active && m.anchor.col != null);
      if (am) { const td = findCell(am.anchor); if (td) td.classList.add('cact'); }
      const key = gone.sort((x, y) => x - y).join(',');
      if (key !== lost) { lost = key; post({op: 'lost', ids: gone}); }
    }
    const later = () => { clearTimeout(timer); timer = setTimeout(() => { T = null; paint(); }, 150); };
    // The plate draws its tables and charts late, and again when a file changes: find the words again.
    new MutationObserver(later).observe(document.body, {subtree: true, childList: true, characterData: true});
    addEventListener('resize', later);

    function anchorOfSelection() {
      const s = getSelection();
      if (!s.rangeCount || s.isCollapsed) return null;
      const r = s.getRangeAt(0), start = r.startContainer.nodeType === 3 ? r.startContainer.parentElement : r.startContainer;
      if (!start || start.closest(SKIP)) return null;
      const t = plateText();
      let a = offsetOf(r.startContainer, r.startOffset), b = offsetOf(r.endContainer, r.endOffset);
      while (a < b && /\s/.test(t.s[a])) a++;
      while (b > a && /\s/.test(t.s[b - 1])) b--;
      if (b <= a) return null;
      const rects = r.getClientRects();
      return {anchor: {quote: t.s.slice(a, b), prefix: t.s.slice(Math.max(0, a - CONTEXT), a), suffix: t.s.slice(b, b + CONTEXT)},
              rect: rectOf(rects[rects.length - 1] || r)};
    }
    document.addEventListener('selectionchange', () => {
      const x = anchorOfSelection();
      if (x) { sel = true; post({op: 'sel', ...x}); }
      else if (sel) { sel = false; post({op: 'sel', anchor: null}); }
    });
    // A click on marked words selects their comment.
    document.addEventListener('click', ev => {
      if (!ranges.size || !getSelection().isCollapsed || ev.target.closest('a, button, input, select, textarea')) return;
      let node, off;
      if (document.caretPositionFromPoint) { const p = document.caretPositionFromPoint(ev.clientX, ev.clientY); if (p) { node = p.offsetNode; off = p.offset; } }
      else if (document.caretRangeFromPoint) { const r = document.caretRangeFromPoint(ev.clientX, ev.clientY); if (r) { node = r.startContainer; off = r.startOffset; } }
      if (!node) return;
      for (const [id, r] of ranges) {
        try { if (r.isPointInRange(node, off)) { post({op: 'pick', id}); return; } } catch (e) { /* another node */ }
      }
    });
    // The place of the new comment, so the comment box of the frame stays under the words when the plate scrolls.
    function draftRect() {
      if (!C.draft) return null;
      if (C.draft.col != null) { const td = findCell(C.draft); return td ? rectOf(td) : null; }
      const loc = locate(C.draft);
      if (!loc) return null;
      const rs = [...rangeOf(loc.a, loc.b).getClientRects()].filter(r => r.width >= 1);
      return rs.length ? rectOf(rs[rs.length - 1]) : null;
    }
    let raf = 0;
    addEventListener('scroll', () => {
      if (!C.draft || raf) return;
      raf = requestAnimationFrame(() => { raf = 0; post({op: 'draft', rect: draftRect()}); });
    }, {capture: true, passive: true});
    // The keys of the frame work also when the plate has the focus: the chat (⌘/Ctrl+S), the comment (⌘/Ctrl+Shift+M),
    // the sidebar (⌘/Ctrl+\), the dashboard (⌘/Ctrl+Shift+.) and the PDF (⌘/Ctrl+P).
    addEventListener('keydown', ev => {
      if (!(ev.metaKey || ev.ctrlKey) || ev.altKey) return;
      const c = ev.code;
      if (!((!ev.shiftKey && (c === 'KeyS' || c === 'KeyP')) || (ev.shiftKey && (c === 'KeyM' || c === 'Period')) || c === 'Backslash')) return;
      ev.preventDefault();
      post({op: 'key', code: c, key: ev.key, shift: ev.shiftKey, meta: ev.metaKey, ctrl: ev.ctrlKey});
    }, true);

    C.onMessage = m => {
      if (m.op === 'marks') {
        const cells = JSON.stringify(C.marks.filter(x => x.anchor.col != null).map(x => x.id));
        C.marks = Array.isArray(m.marks) ? m.marks.filter(x => x && x.anchor) : [];
        C.active = m.active || null;
        C.draft = m.draft || null;
        if (JSON.stringify(C.marks.filter(x => x.anchor.col != null).map(x => x.id)) !== cells) PV.refresh(document.body);
        T = null;
        paint();
        if (C.draft) post({op: 'draft', rect: draftRect()});
      } else if (m.op === 'show') {
        const mk = C.marks.find(x => x.id === m.id);
        if (!mk) return;
        const target = mk.anchor.col != null ? findCell(mk.anchor) : ranges.get(mk.id);
        if (!target) return;
        // a deck (deck.js) shows the slide of the comment first
        document.dispatchEvent(new CustomEvent('pv:reveal', {detail: mk.anchor.col != null ? target : target.startContainer}));
        const r = target.getBoundingClientRect();
        if (r.top < 40 || r.bottom > innerHeight - 40) scrollBy({top: r.top - innerHeight / 3});
        if (mk.anchor.col != null) { target.classList.remove('flash'); void target.offsetWidth; target.classList.add('flash'); }
      } else if (m.op === 'unselect') getSelection().removeAllRanges();
    };
  }
  const C = {marks: [], active: null, draft: null, onMessage: null};  // the comments that the frame sends
  const BRIDGE = !BUNDLE && parent !== window;
  const post = m => parent.postMessage({pv: 1, ...m}, '*');
  const sameCell = (x, y) => x.table === y.table && String(x.row) === String(y.row) && String(x.col) === String(y.col);
  const rectOf = e => { const r = e.getBoundingClientRect ? e.getBoundingClientRect() : e; return {left: r.left, top: r.top, right: r.right, bottom: r.bottom}; };
  if (BRIDGE) {
    if (document.body) bridge(); else addEventListener('DOMContentLoaded', bridge);
  }

  // ------------------------------------------------------------ the views
  // A plate shows one view at a time, with a sidebar of the views on the left, so the page is not long.
  //  - Views of the author: <div class="view" data-view="ID" data-title="Title" data-group="Group"> around the panels
  //    of one topic. The sidebar shows the titles under their group headings.
  //  - Automatic views (a plate with no div.view, and 3 sections or more): a section starts at each block of the plate
  //    column that is an h2 or holds an h2 (a .panel, a .row2 of panels), and the blocks after it go with it. The
  //    sidebar shows the h2 titles, with no groups.
  // The blocks above the first view (the header, the stat cards) and the footer stay on all views. A view only hides
  // the blocks of the other views (the class pv-view-off): no new elements around them, so the CSS of the plate stays
  // valid. pv.view(ID, fn) draws a view the first time it opens. <body data-tabs="off"> turns the views off, and
  // data-tabs="on" makes automatic views for 2 sections. A deck, and a plate with its own sidebar script (nav.side of
  // PLATE_HOWTO.md) or tab list, keep their own way. In print, all the views show. The frame keeps the open view when
  // the plate loads again (the message 'tab', and ?tab= in the URL of the plate). A link <a href="#ID"> opens view ID.
  const DRAWS = new Map(), DRAWN = new Set();
  let VIEW = {cur: null, ids: null};
  // pv.view: draw now if the view is open or the plate has no such view, else on its first open. The script of a plate
  // runs before the views exist: then the draw waits for them (flushViews, after views() at DOMContentLoaded).
  function view(id, fn) {
    id = String(id);
    if (document.readyState === 'loading' || (VIEW.ids && VIEW.ids.includes(id) && VIEW.cur !== id)) { DRAWS.set(id, [...(DRAWS.get(id) || []), fn]); return; }  // more calls for one view: all draw
    DRAWN.add(id);
    fn();
  }
  function flushViews() {
    for (const [id, fns] of [...DRAWS]) {
      if (VIEW.ids && VIEW.ids.includes(id) && VIEW.cur !== id) continue;
      DRAWS.delete(id); DRAWN.add(id);
      for (const fn of fns) try { fn(); } catch (e) { report(`pv.view ${id}: ${e.message}`); }
    }
  }
  function views() {
    const OWN = 'main.pv-deck, nav.side, [role="tablist"]:not(.pv-views-nav)';
    if (document.body.dataset.tabs === 'off' || document.querySelector(OWN)) return;
    const SKIP_H = '.pv-ui, .pv-gen, .pv-howto, aside';
    const label = h => {  // the words of a heading, without its tags (the data file) and its controls
      const c = h.cloneNode(true);
      c.querySelectorAll('.tag, .pv-ui, button').forEach(x => x.remove());
      return c.textContent.replace(/\s+/g, ' ').trim();
    };
    const slug = t => t.toLowerCase().replace(/[^\w]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48) || 'view';
    const heads = el => (el.matches('h2') ? [el] : [...el.querySelectorAll('h2')]).filter(h => !h.closest(SKIP_H) && label(h));
    const q = new URLSearchParams(location.search);
    let nav = null, list = null, box = null, groups = [], sig = null, timer = null, ro = null;
    let want = q.get('tab') || decodeURIComponent(location.hash.slice(1));
    function clear() {
      document.querySelectorAll('[data-pv-view]').forEach(e => { e.classList.remove('pv-view-off', 'pv-in-view'); delete e.dataset.pvView; });
      if (nav) nav.remove();
      if (pad) pad.remove();
      if (ro) ro.disconnect();
      if (box) box.classList.remove('pv-views-box');
      nav = list = box = ro = null; groups = [];
      VIEW.ids = null;
      document.body.classList.remove('pv-has-views');
    }
    function plan() {  // the views: [{id, name, group, els}] and the column that holds them
      const own = [...document.querySelectorAll('.view[data-view], .view[data-title]')].filter(v => !v.parentElement.closest('.view'));
      if (own.length) {
        return {box: own[0].parentElement, groups: own.map(v => ({id: v.dataset.view || '', rubric: isRubric(v),
                                                                 name: v.dataset.title || (isRubric(v) ? 'Rubric' : heads(v).map(label).join(' · ') || v.dataset.view || 'View'),
                                                                 group: v.dataset.group || '', els: [v]})), sig: 'own:' + own.map(v => v.dataset.view + v.dataset.title + v.dataset.group).join('|')};
      }
      const hs = [...document.querySelectorAll('h2')].filter(h => !h.closest(SKIP_H) && label(h));
      if (!hs.length) return null;
      let b = hs[0].parentElement;  // the column: the smallest element that holds all the headings
      while (b && !hs.every(h => b.contains(h))) b = b.parentElement;
      if (!b) return null;
      const gs = [];
      for (const k of [...b.children].filter(k => !k.matches('script, style, template, .pv-ui, #pv-toast'))) {
        if (k.matches('footer')) continue;
        const h = heads(k);
        if (isRubric(k)) gs.push({id: 'rubric', rubric: true, name: k.dataset.title || 'Rubric', group: '', els: [k]});
        else if (h.length) gs.push({id: '', name: h.map(label).join(' · '), group: '', els: [k]});
        else if (gs.length) gs[gs.length - 1].els.push(k);
      }
      if (gs.filter(g => !g.rubric).length < (document.body.dataset.tabs === 'on' ? 2 : 3)) return {box: null, groups: [], sig: 'auto:none:' + hs.map(label).join('|')};
      return {box: b, groups: gs, sig: 'auto:' + hs.map(label).join('|')};
    }
    const isRubric = e => e.classList.contains('rubric') || e.dataset.view === 'rubric';
    // The abbreviations of the plate that the rubric does not define: a word of 2 capitals or more (SHD, AUROC,
    // ETIA-JAX, L-BFGS). The rubric defines one when its <dt> (or its text) has it as a word. The list shows at the end
    // of the rubric, so the author sees what is missing. A word of a view that has not drawn yet is not in the list.
    const ABBR = /\b(?:[A-Z0-9]+-)*[A-Z0-9]*[A-Z][A-Z0-9]*[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*\b/g;  // with a prefix: L-BFGS
    function rubricCheck(g) {
      const rub = g.els[0];
      glossaryRubric(rub);
      const words = new Set(), skip = 'script, style, .pv-ui, code, pre';
      const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT,
        {acceptNode: n => (!n.parentElement || n.parentElement.closest(skip) || rub.contains(n)) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT});
      for (let n; (n = walk.nextNode());) for (const m of n.nodeValue.matchAll(ABBR)) if (!/^\d+$/.test(m[0].replace(/-/g, ''))) words.add(m[0]);
      const dts = [...rub.querySelectorAll('dt')].map(d => d.textContent);
      const defs = (dts.length ? dts : [rub.textContent]).join(' \n ');
      const has = w => new RegExp(`(^|[^\\w-])${w.replace(/[-]/g, '\\-')}($|[^\\w-])`).test(defs);
      const miss = [...words].filter(w => !has(w) && !(w.includes('-') && w.split('-').every(x => x.length < 2 || has(x)))).sort();
      let note = rub.querySelector('.pv-rubric-missing');
      if (!miss.length) { if (note) note.remove(); return; }
      if (!note) { note = document.createElement('p'); note.className = 'pv-rubric-missing pv-ui'; rub.append(note); }
      note.textContent = `Not defined in this rubric: ${miss.join(', ')}.`;
    }
    function build() {
      const p = plan();
      const s = p ? p.sig : '';
      if (s === sig) return;
      sig = s;
      if (nav) want = VIEW.cur || want;
      clear();
      if (!p || !p.groups.length) return;
      box = p.box; groups = [...p.groups.filter(g => !g.rubric), ...p.groups.filter(g => g.rubric)];  // the rubric last
      const used = new Set();
      groups.forEach((g, i) => {
        let id = g.id || slug(g.name), n = 2;
        while (used.has(id)) id = `${g.id || slug(g.name)}-${n++}`;
        used.add(id);
        g.id = id;
        g.els.forEach(e => { e.dataset.pvView = String(i); e.classList.add('pv-in-view'); });
      });
      VIEW.ids = groups.map(g => g.id);
      VIEW.recheck = () => { const r = groups.find(x => x.rubric); if (r && VIEW.cur === r.id) rubricCheck(r); };
      nav = document.createElement('nav');
      nav.className = 'pv-views-nav pv-ui';
      nav.setAttribute('aria-label', 'Views');
      list = document.createElement('div');
      list.className = 'pv-views-list';
      list.setAttribute('role', 'tablist');
      list.setAttribute('aria-orientation', 'vertical');
      let grp = null;
      groups.forEach((g, i) => {
        if (g.rubric && !list.querySelector('.sep')) {  // a thin line above the rubric
          const hr = document.createElement('div');
          hr.className = 'sep';
          hr.setAttribute('role', 'separator');
          list.append(hr);
          grp = null;
        }
        if (g.group && g.group !== grp && !g.rubric) {
          const h = document.createElement('div');
          h.className = 'grp';
          h.textContent = g.group;
          list.append(h);
        }
        grp = g.group;
        const b = document.createElement('button');
        b.type = 'button';
        b.setAttribute('role', 'tab');
        b.textContent = g.name;
        b.title = g.name;
        b.dataset.i = String(i);
        if (g.rubric) b.classList.add('rubric');
        b.addEventListener('click', () => show(i, true));
        list.append(b);
      });
      list.addEventListener('keydown', ev => {  // ↑ ↓ (and ← →) go to the view before or after
        const d = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[ev.key];
        if (!d) return;
        const k = groups.findIndex(g => g.id === VIEW.cur), n = (k + d + groups.length) % groups.length;
        show(n, true);
        list.querySelector(`button[data-i="${n}"]`).focus();
        ev.preventDefault();
      });
      nav.append(list);
      box.classList.add('pv-views-box');
      box.insertBefore(nav, groups[0].els[0]);
      document.body.classList.add('pv-has-views');
      place();
      ro = new ResizeObserver(place);
      ro.observe(box);
      const k = groups.findIndex(g => g.id === want);
      show(k < 0 ? 0 : k, false);
    }
    // The sidebar is beside the views: from the top of the first view to the bottom of the last one. Its list stays at
    // the top of the window when the page scrolls (position: sticky in the CSS).
    // A view that is shorter than the list of the sidebar gets a spacer below it (.pv-views-pad), so the blocks after
    // the views (the footer) start below the list and the list does not cover them.
    let pad = null;
    function place() {
      const absolute = nav && getComputedStyle(nav).position === 'absolute';
      const els = absolute ? groups.flatMap(g => g.els).filter(e => !e.classList.contains('pv-view-off')) : [];
      if (!els.length) { if (pad) pad.remove(); return; }
      const br = box.getBoundingClientRect(), rs = els.map(e => e.getBoundingClientRect());
      const top = Math.min(...rs.map(r => r.top)), bottom = Math.max(...rs.map(r => r.bottom));
      const need = list.offsetHeight + 12;  // the list, and its sticky top of 12 px
      nav.style.top = (top - br.top) + 'px';
      nav.style.height = Math.max(bottom - top, need) + 'px';
      nav.style.left = getComputedStyle(box).paddingLeft;
      if (need > bottom - top) {
        if (!pad) { pad = document.createElement('div'); pad.className = 'pv-views-pad pv-ui'; pad.setAttribute('aria-hidden', 'true'); }
        const last = els[rs.findIndex(r => r.bottom === bottom)];
        if (last.nextElementSibling !== pad) last.after(pad);
        const gap = parseFloat(getComputedStyle(box).rowGap) || 0;  // a grid column adds its gap above the spacer
        pad.style.height = Math.max(0, need - (bottom - top) - gap) + 'px';
      } else if (pad) pad.remove();
    }
    function show(i, byUser) {
      const g = groups[i];
      if (!g) return;
      VIEW.cur = g.id;
      groups.forEach((h, j) => h.els.forEach(e => e.classList.toggle('pv-view-off', j !== i)));
      list.querySelectorAll('button').forEach(b => {
        const on = +b.dataset.i === i;
        b.setAttribute('aria-selected', String(on));
        b.tabIndex = on ? 0 : -1;
      });
      place();
      if (g.rubric) setTimeout(() => rubricCheck(g), 0);
      if (DRAWS.has(g.id)) { DRAWN.add(g.id); const fns = DRAWS.get(g.id); DRAWS.delete(g.id); for (const fn of fns) try { fn(); } catch (e) { report(`pv.view ${g.id}: ${e.message}`); } }
      // the tables and charts of a hidden view had no width: draw them again
      requestAnimationFrame(() => { g.els.forEach(e => { PV.redrawCharts(e); PV.refresh(e); }); place(); });
      if (byUser) {
        const top = nav.getBoundingClientRect().top + scrollY - 12;
        if (scrollY > top) scrollTo(0, top);
        if (BRIDGE) post({op: 'tab', tab: g.id});
      }
    }
    // a comment in a hidden view (a click in the sidebar of the comments): open its view first
    document.addEventListener('pv:reveal', ev => {
      const n = ev.detail && (ev.detail.nodeType === 1 ? ev.detail : ev.detail.parentElement);
      const host = n && n.closest('[data-pv-view]');
      if (host && host.classList.contains('pv-view-off')) show(+host.dataset.pvView, false);
    });
    // a link to a view in the plate: <a href="#ID">
    document.addEventListener('click', ev => {
      const a = ev.target.closest && ev.target.closest('a[href^="#"]');
      const k = a && VIEW.ids ? VIEW.ids.indexOf(decodeURIComponent(a.getAttribute('href').slice(1))) : -1;
      if (k >= 0) { ev.preventDefault(); show(k, true); }
    });
    // A plate writes its headings late (a script, a file): make the views again when the headings change.
    new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(build, 150); })
      .observe(document.body, {subtree: true, childList: true, characterData: true});
    addEventListener('resize', place);
    build();
  }
  // after the whole plate is parsed: then the views know all the blocks, and the draws of pv.view can wait for them
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', () => { views(); flushViews(); });
  else { views(); flushViews(); }

  // The project glossary (GLOSSARY.md, viewkit/glossary.js): hover tips on the codes of the plate, and a section
  // "Glossary" in the rubric with the glossary terms that the plate uses. A <dt> of the author wins over the glossary.
  let GLOSS = null;  // {path, entries, handle}
  function glossary(path) {
    path = String(path);
    const load = () => ask('glossary', path).then(entries => {
      if (GLOSS && GLOSS.handle) GLOSS.handle.stop();
      GLOSS = {path, entries, handle: window.Glossary ? Glossary.attach(document.body, entries,
        {skip: '.pv-views-nav, .pv-rubric-missing, .pv-glossary'}) : null};
      if (VIEW.recheck) VIEW.recheck();
      return entries;
    });
    const key = 'glossary:' + path;
    if (!watchers.has(key)) watchers.set(key, new Set());
    watchers.get(key).add(() => load().catch(e => report(`pv.glossary: ${e.message}`)));
    return load().catch(e => { report(`pv.glossary: ${e.message}`); return []; });
  }
  function glossaryRubric(rub) {
    let sec = rub.querySelector('.pv-glossary');
    if (!GLOSS || !GLOSS.handle) { if (sec) sec.remove(); return; }
    const own = [...rub.querySelectorAll('dt')].filter(d => !d.closest('.pv-glossary')).map(d => d.textContent).join(' \n ');
    const has = w => new RegExp(`(^|[^\\w-])${w.replace(/[-]/g, '\\-')}($|[^\\w-])`).test(own);
    const terms = GLOSS.handle.used(document.body, rub).filter(t => !has(t.word))
      .sort((a, b) => a.word.localeCompare(b.word, undefined, {numeric: true}));
    if (!terms.length) { if (sec) sec.remove(); return; }
    if (!sec) { sec = document.createElement('div'); sec.className = 'pv-glossary pv-ui'; }
    const h = document.createElement('h3');
    h.textContent = 'Glossary';
    const note = document.createElement('p');
    note.className = 'note';
    note.textContent = `The terms of the plate that ${GLOSS.path.split('/').pop()} defines.`;
    const dl = document.createElement('dl');
    for (const t of terms) {
      const dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = t.word;
      dd.textContent = (t.name && t.name !== t.word && t.name !== t.code ? t.name + ': ' : '') + (t.definition || '')
        + (t.source ? ` (${t.source})` : '');
      dl.append(dt, dd);
    }
    sec.replaceChildren(h, note, dl);
    const missing = rub.querySelector('.pv-rubric-missing');
    if (sec.parentNode !== rub || (missing && sec.nextSibling !== missing)) rub.insertBefore(sec, missing);
  }

  window.pv = {data, watch, json, watchJSON, records, fromRecords, url, need, figure, seg, select, toast, theme,
               table: component('table'), grid: component('grid'), chart: component('chart'),
               view, glossary, fmt: (x, dec) => PV.fmtNum(x, dec), exported: !!BUNDLE};
})();
