'use strict';
// The hover tips of a project glossary (GLOSSARY.md, read by viewkit/glossarykit.py on the server).
// One global, `Glossary`. It does not change the DOM of the page: a dotted underline marks each code with the CSS
// Highlight API (ranges only), and the tip finds the word under the pointer with elementsFromPoint. Thus the text
// nodes of the page stay as they are, and the comments and the marks of a viewer keep their places.
//   Glossary.attach(root, entries, {href, skip}) -> {stop(), used(within, leave)}
//     entries: [{code, name, definition, source, anchor, family}] (family: the prefix of a range row, D1–D17 -> "D")
//     href(entry): optional; a click on a code opens this link (mdview: the entry in GLOSSARY.md)
//     skip: a CSS selector of more parts of the page with no tips
//   Glossary.lookup(entries, word) -> the entry of a word, or null
(() => {
  const WORD = /[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/g;  // codes and acronyms: A1, E0a, LR2, CI, ETIA-JAX
  const SKIP = 'script, style, pre, textarea, input, select, button, a, svg, math, mjx-container, .MathJax, '
    + '.katex, [contenteditable="true"], .kit-gloss-tip';
  let tip = null, styled = false;

  function index(entries) {
    const exact = new Map(), fam = new Map();
    for (const e of entries || []) {
      if (e.family) { if (!fam.has(e.family)) fam.set(e.family, e); }
      else if (!exact.has(e.code)) exact.set(e.code, e);
    }
    return {exact, fam};
  }
  function find(ix, w) {
    if (!w || !/[A-Z]/.test(w[0])) return null;
    if (ix.exact.has(w)) return ix.exact.get(w);
    const m = /^([A-Z]+)\d+[a-z]?$/.exec(w);
    return m && ix.fam.has(m[1]) ? ix.fam.get(m[1]) : null;
  }
  function style() {
    if (styled) return;
    styled = true;
    const s = document.createElement('style');
    s.textContent = `
::highlight(kit-gloss) { text-decoration: underline dotted; text-decoration-thickness: 1px;
  text-underline-offset: 2px; text-decoration-color: color-mix(in srgb, currentColor 55%, transparent); }
.kit-gloss-tip { position: fixed; z-index: 2147483000; max-width: 360px; padding: 7px 10px; border-radius: 6px;
  font: 13px/1.4 system-ui, -apple-system, sans-serif; background: Canvas; color: CanvasText;
  border: 1px solid color-mix(in srgb, CanvasText 25%, transparent); box-shadow: 0 4px 16px rgba(0,0,0,.18);
  pointer-events: none; }
.kit-gloss-tip b { font-weight: 600; }
.kit-gloss-tip .src { display: block; margin-top: 3px; opacity: .65; font-size: 12px; }
.kit-gloss-hot { cursor: help; }
.kit-gloss-link { cursor: pointer; }`;
    document.head.append(s);
  }
  function wordAt(x, y, root) {  // the text node and the word under the point (x, y) inside root, or null
    // elementsFromPoint gives all the elements at the point, the top one first. Thus a button or a panel of the viewer
    // over the text (for example the hover tools of a block) does not hide the word below it.
    for (const el of document.elementsFromPoint(x, y)) {
      if (!root.contains(el)) continue;
      for (const node of el.childNodes) {
        if (node.nodeType !== 3) continue;
        for (const m of node.nodeValue.matchAll(WORD)) {
          const r = document.createRange();
          r.setStart(node, m.index); r.setEnd(node, m.index + m[0].length);
          for (const b of r.getClientRects())
            if (x >= b.left - 1 && x <= b.right + 1 && y >= b.top - 1 && y <= b.bottom + 1) return {node, word: m[0]};
        }
      }
    }
    return null;
  }
  function showTip(e, x, y) {
    if (!tip) { tip = document.createElement('div'); tip.className = 'kit-gloss-tip'; tip.setAttribute('role', 'tooltip'); }
    tip.replaceChildren();
    const head = document.createElement('b');
    head.textContent = e.name && e.name !== e.code ? `${e.code} — ${e.name}` : e.code;
    tip.append(head);
    if (e.definition) tip.append(document.createTextNode(': ' + e.definition));
    if (e.source) { const s = document.createElement('span'); s.className = 'src'; s.textContent = e.source; tip.append(s); }
    document.body.append(tip);
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.max(4, Math.min(x + 12, innerWidth - w - 4)) + 'px';
    tip.style.top = (y + 18 + h > innerHeight ? Math.max(4, y - h - 10) : y + 18) + 'px';
  }
  function hideTip() { if (tip) tip.remove(); }

  function attach(root, entries, opts = {}) {
    const ix = index(entries);
    const skip = SKIP + (opts.skip ? ', ' + opts.skip : '');
    const ok = n => n.parentElement && !n.parentElement.closest(skip) && root.contains(n);
    if (!ix.exact.size && !ix.fam.size) return {stop() {}, used: () => []};
    style();
    const hasHL = typeof Highlight === 'function' && window.CSS && CSS.highlights;
    let timer = null, cur = null, stopped = false;
    function scan() {
      if (stopped || !hasHL) return;
      const ranges = [];
      const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT,
        {acceptNode: n => ok(n) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT});
      for (let n; (n = walk.nextNode());) {
        for (const m of n.nodeValue.matchAll(WORD)) {
          if (!find(ix, m[0])) continue;
          const r = new Range();
          r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
          ranges.push(r);
        }
      }
      CSS.highlights.set('kit-gloss', new Highlight(...ranges));
    }
    const mo = new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(scan, 120); });
    mo.observe(root, {subtree: true, childList: true, characterData: true});
    let raf = 0, last = null;
    function onMove(ev) {
      last = ev;
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        const hit = wordAt(last.clientX, last.clientY, root);
        const e = hit && ok(hit.node) ? find(ix, hit.word) : null;
        cur = e;
        document.documentElement.classList.toggle('kit-gloss-hot', !!e);
        document.documentElement.classList.toggle('kit-gloss-link', !!(e && opts.href));
        if (e) showTip(e, last.clientX, last.clientY); else hideTip();
      });
    }
    function onClick(ev) {
      if (!cur || !opts.href || ev.button !== 0 || ev.defaultPrevented) return;
      const sel = getSelection();
      if (sel && !sel.isCollapsed) return;  // a selection (for a comment) is not a click on the code
      const url = opts.href(cur);
      if (url) { ev.preventDefault(); location.href = url; }
    }
    const onLeave = () => { cur = null; hideTip(); };
    root.addEventListener('mousemove', onMove);
    root.addEventListener('mouseleave', onLeave);
    root.addEventListener('click', onClick);
    addEventListener('scroll', hideTip, {passive: true});
    scan();
    return {
      stop() {
        stopped = true;
        mo.disconnect();
        root.removeEventListener('mousemove', onMove);
        root.removeEventListener('mouseleave', onLeave);
        root.removeEventListener('click', onClick);
        removeEventListener('scroll', hideTip);
        hideTip();
        if (hasHL) CSS.highlights.delete('kit-gloss');
      },
      used(within, leave) {  // the entries whose codes occur in the text of `within` (default: the root), not in `leave`
        const seen = new Map();
        const top = within || root;
        const walk = document.createTreeWalker(top, NodeFilter.SHOW_TEXT,
          {acceptNode: n => (n.parentElement && !n.parentElement.closest(skip) && !(leave && leave.contains(n)))
            ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT});
        for (let n; (n = walk.nextNode());) {
          for (const m of n.nodeValue.matchAll(WORD)) {
            const e = find(ix, m[0]);
            if (e && !seen.has(m[0])) seen.set(m[0], e);
          }
        }
        return [...seen].map(([word, e]) => ({word, ...e}));
      },
    };
  }
  window.Glossary = {attach, lookup: (entries, w) => find(index(entries), w)};
})();
