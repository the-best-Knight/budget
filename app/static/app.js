(function () {
  'use strict';

  /* ---------- state ---------- */
  var S = null;                 // last response from /api/state
  var month = null;             // 'YYYY-MM' being viewed
  var COLORS = ['var(--c1)', 'var(--c2)', 'var(--c3)'];

  /* ---------- small DOM helpers (text only, never innerHTML) ---------- */
  function $(id) { return document.getElementById(id); }
  function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); }
  function h(tag, props, kids) {
    var e = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        var v = props[k];
        if (v === undefined || v === null || v === false) return;
        if (k === 'class') e.className = v;
        else if (k === 'text') e.textContent = v;
        else if (k === 'value') e.value = v;
        else if (k === 'checked') e.checked = !!v;
        else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
        else e.setAttribute(k, v === true ? '' : v);
      });
    }
    (kids || []).forEach(function (c) {
      if (c === null || c === undefined) return;
      e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    });
    return e;
  }
  function s(tag, attrs, text) {
    var e = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function opt(value, label, selected) { return h('option', { value: String(value), text: label, selected: !!selected }); }

  /* ---------- money and dates (the API uses integer cents) ---------- */
  var fmt = new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD' }), fmtKey = '';
  // Money shows in the household's currency, with or without cents as each person prefers.
  function setMoneyFormat(currency, cents) {
    var key = currency + cents;
    if (key === fmtKey) return;
    fmtKey = key;
    var o = { style: 'currency', currency: currency };
    if (!cents) { o.minimumFractionDigits = 0; o.maximumFractionDigits = 0; }
    try { fmt = new Intl.NumberFormat(undefined, o); } catch (e) { fmt = new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD' }); }
  }
  function money(cents) { return fmt.format((cents || 0) / 100); }
  function toInput(cents) { return cents === null || cents === undefined ? '' : commas((cents / 100).toFixed(2)); }
  function toCents(raw) { var n = parseFloat(String(raw).replace(/[$,\s]/g, '')); return isFinite(n) ? Math.round(n * 100) : NaN; }
  // "1234.5" -> "1,234.5" while typing: digits and one dot, at most two decimals.
  function commas(v) {
    v = String(v);
    var neg = v.trim().charAt(0) === '-';
    v = v.replace(/[^\d.]/g, '');
    var dot = v.indexOf('.'), whole = dot < 0 ? v : v.slice(0, dot);
    var frac = dot < 0 ? '' : '.' + v.slice(dot + 1).replace(/\./g, '').slice(0, 2);
    whole = whole.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (neg ? '-' : '') + whole + frac;
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function monthDate(m) { var p = m.split('-'); return new Date(+p[0], +p[1] - 1, 1); }
  function monthName(m, style) { return monthDate(m).toLocaleString('en-US', { month: style || 'long' }); }
  function shiftMonth(m, by) { var d = monthDate(m); d.setMonth(d.getMonth() + by); return d.getFullYear() + '-' + pad(d.getMonth() + 1); }
  function usDate(iso) { return parseInt(iso.slice(5, 7), 10) + '/' + parseInt(iso.slice(8, 10), 10) + '/' + iso.slice(0, 4); }

  /* ---------- API ---------- */
  // Every message a person can see is plain English. The server's own sentences come through;
  // anything technical (a crash, a missing page, a form the server couldn't read) gets a calm
  // general message instead.
  // The catch-all message rotates through a few phrasings. They come out in a shuffled order and
  // every one is used before any repeats, so the same words don't show up twice in a row.
  var GENERIC_LINES = [
    'Uh oh, something went wrong. Try again, or refresh the page.',
    'That didn\u2019t work. Give it another try.',
    'Something went sideways. Refresh the page and try again.',
    'Hmm, that didn\u2019t go through. Try once more.',
    'We hit a snag. Refreshing the page usually fixes it.',
    'Sorry, something broke on our end. Try again in a moment.'
  ];
  var genericBag = [], lastGeneric = '';
  function genericMsg() {
    if (!genericBag.length) {
      genericBag = GENERIC_LINES.slice();
      for (var i = genericBag.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)), x = genericBag[i]; genericBag[i] = genericBag[j]; genericBag[j] = x; }
      if (genericBag[genericBag.length - 1] === lastGeneric) genericBag.unshift(genericBag.pop());   // no repeat across rounds
    }
    lastGeneric = genericBag.pop();
    return lastGeneric;
  }
  var OFFLINE = 'Can\u2019t reach the server right now. Check your connection and try again.';
  function plain(e) {
    if (!e || e instanceof TypeError || e instanceof ReferenceError || e instanceof RangeError || e instanceof SyntaxError) return genericMsg();
    return e.message || genericMsg();
  }
  function api(method, path, body) {
    var o = { method: method, headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin' };
    if (body !== undefined) o.body = JSON.stringify(body);
    return fetch(path, o).then(function (r) {
      var b = r.headers.get('X-Build');
      if (b && BUILD && b !== BUILD) newVersion();
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) {
          var d = data && data.detail, msg;
          if (Array.isArray(d)) msg = 'Something in that form isn\u2019t right. Check it and try again.';
          // a crash (500) or a proxy's error page stays general; the app's own sentences come through
          else if (r.status === 500 || typeof d !== 'string' || /^(Not Found|Method Not Allowed|Internal Server Error)$/.test(d)) msg = genericMsg();
          else msg = d;
          var err = new Error(msg);
          err.status = r.status;
          throw err;
        }
        return data;
      });
    }, function () { var e = new Error(OFFLINE); e.status = 0; throw e; });
  }
  // The banner at the top: errors stay until closed, good news goes away on its own after a few seconds.
  var bannerTimer = null;
  function banner(text, ok) {
    var b = $('banner'); clearTimeout(bannerTimer);
    clear(b);
    b.appendChild(h('span', { text: text }));
    b.appendChild(h('button', { 'class': 'banner-x', type: 'button', 'aria-label': 'Dismiss', text: '\u00d7', onclick: function () { b.hidden = true; clearTimeout(bannerTimer); } }));
    b.className = ok ? 'banner ok' : 'banner'; b.hidden = false;
    if (ok) bannerTimer = setTimeout(function () { b.hidden = true; }, Math.min(10000, 4000 + text.length * 50));   // longer messages stay a bit longer
  }
  function showError(e) { banner(plain(e), false); }
  // A crash we didn't catch still gets a calm message, never a code error.
  window.addEventListener('error', function (ev) {
    if (/ResizeObserver/.test(ev.message || '') || (ev.filename && ev.filename.indexOf(location.origin) !== 0)) return;   // browser noise, extensions
    banner(genericMsg(), false);
  });
  window.addEventListener('unhandledrejection', function (ev) { banner(plain(ev.reason), false); });

  /* An old copy of the app (a phone that kept it open, or a cached page) talking to a newer
     server: load the new one once, quietly; if that didn't take, say so with a Refresh button. */
  var BUILD = (document.querySelector('meta[name=build]') || {}).content || '';
  var NEW_SHOWN = false;
  function newVersion() {
    if (NEW_SHOWN) return; NEW_SHOWN = true;
    var b = $('banner'); clear(b);
    b.appendChild(h('span', { text: 'There\u2019s a newer version of the app.' }));
    b.appendChild(h('button', { 'class': 'btn small', type: 'button', text: 'Refresh', onclick: function () { location.reload(); } }));
    b.className = 'banner ok'; b.hidden = false;
  }
  // A phone keeps the app open for days, so look again whenever it comes back to the front, and now and then.
  function checkVersion() { if (!NEW_SHOWN && SESSION) api('GET', '/api/session').catch(function () {}); }
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'visible') checkVersion(); });
  setInterval(checkVersion, 15 * 60 * 1000);
  function notice(text) { banner(text, true); }
  function load() {
    var admin = SESSION && SESSION.user && SESSION.user.is_admin;
    return Promise.all([
      api('GET', '/api/state?month=' + encodeURIComponent(month)),
      admin ? api('GET', '/api/admin/users') : Promise.resolve(null)
    ]).then(function (res) {
      S = res[0]; S.admin = res[1]; REPORT = null; HERO_HIST = null; $('banner').hidden = true; render();
      if (!S.settings.onboarded && $('guideView').hidden) showGuide();
    }).catch(function (e) { if (e.status === 401 || e.status === 403) start(); else showError(e); });
  }
  function save(method, path, body) { return api(method, path, body).then(load).catch(function (e) { showError(e); load(); }); }

  /* ---------- lookups ---------- */
  function byId(list) { var m = {}; list.forEach(function (x) { m[x.id] = x; }); return m; }
  function catName(id) { var c = id !== null && S.catMap[id]; return c ? c.name : null; }

  /* ---------- show / hide password ---------- */
  // Every password field gets an eye button. It's added once per field, so it survives
  // re-renders of the static login and setup forms.
  function eyeIcon(open) {
    var svg = s('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
    svg.appendChild(s('path', { d: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z' }));
    svg.appendChild(s('circle', { cx: 12, cy: 12, r: 3 }));
    if (!open) svg.appendChild(s('path', { d: 'M3 3l18 18' }));
    return svg;
  }
  function addReveal(root) {
    [].forEach.call((root || document).querySelectorAll('input[type=password]'), function (inp) {
      if (inp.parentNode.classList.contains('pw-wrap')) return;
      var wrap = h('span', { 'class': 'pw-wrap' });
      inp.parentNode.insertBefore(wrap, inp); wrap.appendChild(inp);
      var btn = h('button', { 'class': 'pw-eye', type: 'button', 'aria-label': 'Show password', 'aria-pressed': 'false' }, [eyeIcon(true)]);
      btn.addEventListener('click', function () {
        var show = inp.type === 'password';
        inp.type = show ? 'text' : 'password';
        btn.setAttribute('aria-pressed', show ? 'true' : 'false');
        btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
        clear(btn); btn.appendChild(eyeIcon(!show));
        inp.focus();
      });
      wrap.appendChild(btn);
    });
  }
  function hideAllPasswords() {
    [].forEach.call(document.querySelectorAll('.pw-wrap input'), function (inp) {
      if (inp.type === 'text') inp.parentNode.querySelector('.pw-eye').click();
    });
  }

  /* ---------- motion ---------- */
  // Short and quiet: things fade in where they appear, numbers count to their new value, and
  // a tapped control gives a small pop. All of it is off when the device asks for less motion.
  var calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
  function countTo(el, cents) {
    var from = el.getAttribute('data-cents');
    el.setAttribute('data-cents', cents);
    var still = calm && calm.matches || document.documentElement.getAttribute('data-motion') === 'reduce';
    if (from === null || still || +from === cents) { el.textContent = money(cents); return; }
    from = +from;
    var start = null, dur = 300;
    function step(ts) {
      if (start === null) start = ts;
      var k = Math.min(1, (ts - start) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = money(Math.round(from + (cents - from) * e));
      if (k < 1 && +el.getAttribute('data-cents') === cents) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }
  var POP = null;   // id of the element to pop after the next render, e.g. a bill just marked paid
  function popAfterRender() {
    if (!POP) return;
    var el = $(POP); POP = null;
    if (el) { el.classList.remove('pop'); void el.offsetWidth; el.classList.add('pop'); }
  }

  /* ---------- hero + chart ---------- */
  function renderHero(t) {
    var name = monthName(month);
    $('heroLabel').textContent = 'Left to spend in ' + name;
    var big = $('heroLeft');
    countTo(big, t.left);
    big.className = 'hero-number num' + (t.left < 0 ? ' neg' : '');
    var sub;
    if (t.day === 0) sub = name + ' hasn\u2019t started yet.';
    else if (S.month < S.today.slice(0, 7)) sub = 'Spent ' + money(t.spent) + ' of ' + money(t.budget) + '.';
    else {
      var diff = t.expected - t.spent, daysLeft = t.days_in_month - t.day + 1;
      sub = money(Math.abs(diff)) + (diff >= 0 ? ' under' : ' over') + ' pace';
      if (t.left > 0) sub += ' \u00b7 about ' + money(t.left / daysLeft) + ' a day for ' + daysLeft + (daysLeft === 1 ? ' day' : ' days');
    }
    $('heroSub').textContent = sub;
    // the ring: how much of the budget is spent
    var pct = t.budget > 0 ? t.spent / t.budget : (t.spent > 0 ? 1 : 0), C = 2 * Math.PI * 40;
    $('heroRingFg').setAttribute('stroke-dasharray', (C * Math.min(1, pct)).toFixed(1) + ' ' + C.toFixed(1));
    $('heroRing').setAttribute('class', 'hero-ring ' + (pct > 1 ? 'over' : pct >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok'));
    $('heroRing').setAttribute('aria-label', Math.round(pct * 100) + ' percent of the budget spent');
    drawChart(t); drawFlowChart(t); drawCatChart(t);
    var cur = slideList()[SLIDE.i]; if (cur && cur.querySelector('#histChart')) drawHistChart();   // fresh numbers if it's on screen
  }
  // Charts are drawn at the width they show at, so text is always its real size.
  function chartSize(svgEl) {
    var w = Math.round(($('heroSlides') || {}).clientWidth || 0) || 640, h = w < 420 ? 160 : 210;
    svgEl.setAttribute('viewBox', '0 0 ' + w + ' ' + h); return [w, h];
  }
  function narrow() { return (($('heroSlides') || {}).clientWidth || 640) < 420; }
  function drawChart(t) {
    var svgEl = $('paceChart');
    clear(svgEl);
    var DIM = t.days_in_month, DAY = t.day, sz = chartSize(svgEl);
    var W = sz[0], H = sz[1], L = 10, R = 10, T = 22, B = 28;
    var cum = [], run = 0, i;
    for (i = 1; i <= DAY; i++) { run += t.daily[i]; cum[i] = run; }
    var maxV = Math.max(t.budget, run, 1) * 1.08;
    function x(d) { return L + (d - 1) / Math.max(DIM - 1, 1) * (W - L - R); }
    function y(v) { return T + (1 - Math.max(v, 0) / maxV) * (H - T - B); }
    svgEl.appendChild(s('line', { x1: L, x2: W - R, y1: H - B, y2: H - B, 'class': 'ch-axis' }));
    svgEl.appendChild(s('line', { x1: L, x2: W - R, y1: y(t.budget), y2: y(t.budget), 'class': 'ch-axis' }));
    svgEl.appendChild(s('text', { x: W - R, y: y(t.budget) - 6, 'text-anchor': 'end', 'class': 'ch-txt' }, 'Budget ' + money(t.budget)));
    svgEl.appendChild(s('line', { x1: x(1), y1: y(t.budget / DIM), x2: x(DIM), y2: y(t.budget), 'class': 'ch-pace' }));
    if (DAY >= 1) {
      var pts = [], area = 'M' + x(1) + ' ' + y(0);
      for (i = 1; i <= DAY; i++) { pts.push(x(i).toFixed(1) + ' ' + y(cum[i]).toFixed(1)); area += ' L' + x(i).toFixed(1) + ' ' + y(cum[i]).toFixed(1); }
      area += ' L' + x(DAY).toFixed(1) + ' ' + y(0) + ' Z';
      svgEl.appendChild(s('path', { d: area, 'class': 'ch-area' }));
      svgEl.appendChild(s('polyline', { points: pts.join(' '), 'class': 'ch-line' }));
      svgEl.appendChild(s('circle', { cx: x(DAY), cy: y(cum[DAY]), r: 6, 'class': 'ch-dot' }));
    }
    var short = monthName(month, 'short');
    (narrow() ? [1, 15, DIM] : [1, 8, 15, 22, DIM]).forEach(function (d) {
      svgEl.appendChild(s('text', { x: x(d), y: H - 8, 'text-anchor': d === 1 ? 'start' : (d === DIM ? 'end' : 'middle'), 'class': 'ch-txt' }, short + ' ' + d));
    });
    svgEl.setAttribute('aria-label', 'Spending so far this month is ' + money(t.spent) + ', against an even pace of ' + money(t.expected) + '.');
    $('chartCap').textContent = 'The solid line is what you have spent. The dashed line is an even pace toward your budget.';
  }

  /* Where your pay went: pay on the left flowing into bills, spending and what's left. */
  // Each spending category keeps one color everywhere, from its place in your list. Amber, green
  // and gray stay free for bills, left over and other spending.
  var CAT_ORDER = ['blue', 'teal', 'purple', 'orange', 'pink', 'sky', 'mint', 'rose', 'plum', 'indigo', 'olive', 'brown'];
  function catVar(id) {
    var counting = S.categories.filter(function (c) { return c.counts; }), k = counting.map(function (c) { return c.id; }).indexOf(id);
    return '--kc-' + CAT_ORDER[(k < 0 ? 0 : k) % CAT_ORDER.length];
  }
  function drawFlowChart(t) {
    var svgEl = $('flowChart'); clear(svgEl);
    var sz = chartSize(svgEl), W = sz[0], H = sz[1], cap = $('flowCap'), thin = narrow();
    var mv = S.month_values || {};
    var expected = (S.paydays || []).reduce(function (a, p) { return a + p.amount; }, 0) || (mv.paycheck1 || 0) + (mv.paycheck2 || 0);
    var pay = t.take_home > 0 ? t.take_home : expected, guessed = !(t.take_home > 0);
    var cats = t.by_category.filter(function (b) { return b.spent > 0; }).sort(function (a, b) { return b.spent - a.spent; });
    var keep = thin ? 3 : 4, outs = [];
    if (t.bills_total > 0) outs.push({ name: 'Bills', v: t.bills_total, c: '--fl-bills' });
    cats.slice(0, keep).forEach(function (b) { outs.push({ name: (S.catMap[b.id] || {}).name || 'Other', v: b.spent, c: catVar(b.id) }); });
    var rest = cats.slice(keep).reduce(function (a, b) { return a + b.spent; }, 0);
    if (rest > 0) outs.push({ name: 'Other spending', v: rest, c: '--fl-other' });
    var used = outs.reduce(function (a, o) { return a + o.v; }, 0), left = pay - used;
    if (!pay && !used) {
      svgEl.appendChild(s('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle', 'class': 'ch-txt' }, 'Set up your pay to see where it goes.'));
      svgEl.setAttribute('aria-label', 'No pay or spending yet this month.'); cap.textContent = ''; return;
    }
    // the left column: pay, plus what it doesn't cover yet. With no pay known, just what's gone out.
    var ins;
    if (!pay) ins = [{ name: 'Going out', v: used, c: '--fl-other' }];
    else {
      ins = [{ name: guessed ? 'Expected pay' : 'Pay', v: pay, c: '--fl-pay' }];
      if (left > 0) outs.push({ name: 'Left over', v: left, c: '--fl-left' });
      if (left < 0) ins.push({ name: 'Not covered', v: -left, c: '--fl-short' });
    }
    var total = Math.max(pay, used) || 1, gap = thin ? 5 : 7, barW = 8;
    // right column: proportional, with room for every label
    var minH = thin ? 15 : 18, avail = H - gap * (outs.length - 1), hts = outs.map(function (o) { return o.v / total * avail; });
    for (var pass = 0; pass < 3; pass++) {
      var need = hts.reduce(function (a, x) { return a + Math.max(0, minH - x); }, 0);
      if (need < 0.5) break;
      var big = hts.reduce(function (a, x) { return a + (x > minH ? x : 0); }, 0);
      hts = hts.map(function (x) { return x < minH ? minH : x - need * x / big; });
    }
    var labelW = thin ? W * 0.45 : W * 0.4, x0 = 0, x1 = W - labelW - barW, mid = (x0 + barW + x1) / 2;
    var col = function (v) { return 'var(' + v + ')'; };
    var defs = svgEl.appendChild(s('defs', {}));
    // left column at true proportions
    var ly = 0, segs = [];
    ins.forEach(function (n) {
      var hh = n.v / total * H;
      svgEl.appendChild(s('rect', { x: x0, y: (ly + 0.5).toFixed(1), width: barW, height: Math.max(2, hh - 1).toFixed(1), rx: 4, fill: col(n.c) }));
      segs.push({ from: ly, to: ly + hh, c: n.c }); ly += hh;
    });
    function srcColor(y) { for (var q = 0; q < segs.length; q++) if (y < segs[q].to - 0.01) return segs[q].c; return segs[segs.length - 1].c; }
    var src = 0, ry = 0, flowId = 'fl' + Math.random().toString(36).slice(2, 7);
    outs.forEach(function (o, i) {
      var sh = o.v / total * H, th = hts[i], a0 = src, a1 = src + sh, b0 = ry, b1 = ry + th;
      // each ribbon blends from where its money comes from into its own color
      var g = defs.appendChild(s('linearGradient', { id: flowId + i, gradientUnits: 'userSpaceOnUse', x1: x0 + barW, y1: 0, x2: x1, y2: 0 }));
      g.appendChild(s('stop', { offset: '0', 'stop-color': col(srcColor((a0 + a1) / 2)), 'class': 'fl-stop-a' }));
      g.appendChild(s('stop', { offset: '1', 'stop-color': col(o.c), 'class': 'fl-stop-b' }));
      svgEl.appendChild(s('path', { d: 'M' + (x0 + barW) + ' ' + a0.toFixed(1) + ' C' + mid + ' ' + a0.toFixed(1) + ' ' + mid + ' ' + b0.toFixed(1) + ' ' + x1 + ' ' + b0.toFixed(1) +
        ' L' + x1 + ' ' + b1.toFixed(1) + ' C' + mid + ' ' + b1.toFixed(1) + ' ' + mid + ' ' + a1.toFixed(1) + ' ' + (x0 + barW) + ' ' + a1.toFixed(1) + ' Z', fill: 'url(#' + flowId + i + ')', 'class': 'ch-flow' }));
      svgEl.appendChild(s('rect', { x: x1, y: b0.toFixed(1), width: barW, height: Math.max(3, th).toFixed(1), rx: 4, fill: col(o.c) }));
      var cy = b0 + th / 2, lx = x1 + barW + 10, pct = pay ? ' (' + Math.round(o.v / pay * 100) + '%)' : '';
      if (th >= 32 && !thin) {
        svgEl.appendChild(s('text', { x: lx, y: (cy - 3).toFixed(1), 'class': 'ch-name' }, o.name));
        svgEl.appendChild(s('text', { x: lx, y: (cy + 13).toFixed(1), 'class': 'ch-txt' }, money(o.v) + pct));
      } else {
        var room = Math.floor((W - lx - 46) / 7.4);
        svgEl.appendChild(s('text', { x: lx, y: (cy + 4).toFixed(1), 'class': 'ch-name' }, o.name.length > room ? o.name.slice(0, Math.max(4, room - 1)).trim() + '\u2026' : o.name));
        svgEl.appendChild(s('text', { x: W, y: (cy + 4).toFixed(1), 'text-anchor': 'end', 'class': 'ch-txt' }, thin ? shortMoney(o.v) : money(o.v)));
      }
      src = a1; ry = b1 + gap;
    });
    // the left column's name sits on the first ribbon
    svgEl.appendChild(s('text', { x: x0 + barW + 10, y: 17, 'class': 'ch-name' }, ins[0].name));
    svgEl.appendChild(s('text', { x: x0 + barW + 10, y: 33, 'class': 'ch-txt' }, money(ins[0].v)));
    svgEl.setAttribute('aria-label', (!pay ? 'Going out so far ' + money(used) : (guessed ? 'Expected pay ' : 'Pay so far ') + money(pay)) + ': ' +
      outs.map(function (o) { return o.name + ' ' + money(o.v); }).join(', ') + (pay && left < 0 ? '. That\u2019s ' + money(-left) + ' more than your pay.' : '.'));
    cap.textContent = !pay ? 'Log your pay to see what\u2019s left over.'
      : left < 0 ? 'Bills and spending are ' + money(-left) + ' more than ' + (guessed ? 'the pay you expect' : 'the pay that\u2019s come in') + ' so far.'
      : guessed ? 'Based on the pay you expect this month.' : 'From the pay that\u2019s come in so far.';
  }

  /* Slide 2: the categories with the most spending, against their limits */
  function drawCatChart(t) {
    var svgEl = $('catChart'); clear(svgEl);
    var sz = chartSize(svgEl), W = sz[0], H = sz[1];
    var rows = t.by_category.filter(function (b) { return b.spent > 0; }).sort(function (a, b) { return b.spent - a.spent; }).slice(0, narrow() ? 4 : 5);
    if (!rows.length) {
      svgEl.appendChild(s('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle', 'class': 'ch-txt' }, 'No spending yet this month.'));
      svgEl.setAttribute('aria-label', 'No spending yet this month.'); $('catCap').textContent = ''; return;
    }
    var rowH = (H - 8) / (narrow() ? 4 : 5), nameW = narrow() ? 0 : 150, amtW = narrow() ? 0 : 150, barX = nameW, barW = W - nameW - amtW - 10;
    var mx = Math.max.apply(null, rows.map(function (b) { var c = S.catMap[b.id]; return Math.max(b.spent, c ? c.monthly_limit : 0); }).concat([1]));
    var said = [];
    rows.forEach(function (b, i) {
      var c = S.catMap[b.id] || { name: '?', monthly_limit: 0 }, lim = c.monthly_limit, over = lim > 0 && b.spent > lim;
      var y0 = 4 + i * rowH, barY = narrow() ? y0 + 18 : y0 + rowH / 2 - 7, amt = money(b.spent) + (lim ? ' of ' + money(lim) : '');
      if (narrow()) {
        svgEl.appendChild(s('text', { x: 0, y: y0 + 12, 'class': 'ch-name' }, c.name));
        svgEl.appendChild(s('text', { x: W, y: y0 + 12, 'text-anchor': 'end', 'class': 'ch-txt' }, amt));
      } else {
        svgEl.appendChild(s('text', { x: 0, y: y0 + rowH / 2 + 5, 'class': 'ch-name' }, c.name.length > 18 ? c.name.slice(0, 17) + '\u2026' : c.name));
        svgEl.appendChild(s('text', { x: W, y: y0 + rowH / 2 + 5, 'text-anchor': 'end', 'class': 'ch-txt' }, amt));
      }
      if (lim) svgEl.appendChild(s('rect', { x: barX, y: barY, width: (lim / mx * barW).toFixed(1), height: 14, rx: 7, 'class': 'ch-track' }));
      svgEl.appendChild(s('rect', { x: barX, y: barY, width: Math.max(4, b.spent / mx * barW).toFixed(1), height: 14, rx: 7, 'class': over ? 'ch-bar over' : 'ch-bar', fill: over ? null : 'var(' + catVar(b.id) + ')' }));
      said.push(c.name + ' ' + amt);
    });
    svgEl.setAttribute('aria-label', 'Top spending this month: ' + said.join(', ') + '.');
    $('catCap').textContent = 'Your biggest categories this month. The pale bar is the limit.';
  }

  /* Slide 3: the last 6 months. Loaded the first time the slide is shown. */
  var HERO_HIST = null;
  function drawHistChart() {
    var svgEl = $('histChart'), cap = $('histCap');
    if (!HERO_HIST || HERO_HIST.month !== month) {
      clear(svgEl); cap.textContent = 'Loading\u2026';
      var want = month;
      return api('GET', '/api/reports?month=' + want + '&span=6').then(function (r) {
        HERO_HIST = { month: want, months: r.months };
        if (want === month) drawHistChart();
      }).catch(function () { cap.textContent = 'Couldn\u2019t load the last 6 months.'; });
    }
    clear(svgEl);
    var sz = chartSize(svgEl), W = sz[0], H = sz[1], T = 24, B = 26, ms = HERO_HIST.months;
    var mx = Math.max.apply(null, ms.map(function (m) { return Math.max(m.spent, m.budget); }).concat([1])) * 1.1;
    var slot = W / ms.length, bw = Math.min(56, slot * 0.56);
    function y(v) { return T + (1 - v / mx) * (H - T - B); }
    svgEl.appendChild(s('line', { x1: 0, x2: W, y1: H - B, y2: H - B, 'class': 'ch-axis' }));
    ms.forEach(function (m, i) {
      var cx = slot * i + slot / 2, top = y(m.spent), over = m.budget > 0 && m.spent > m.budget;
      svgEl.appendChild(s('rect', { x: (cx - bw / 2).toFixed(1), y: top.toFixed(1), width: bw.toFixed(1), height: Math.max(2, H - B - top).toFixed(1), rx: 5,
        'class': 'ch-bar' + (over ? ' over' : '') + (m.partial ? ' partial' : '') }));
      if (m.budget) svgEl.appendChild(s('line', { x1: (cx - bw / 2 - 4).toFixed(1), x2: (cx + bw / 2 + 4).toFixed(1), y1: y(m.budget).toFixed(1), y2: y(m.budget).toFixed(1), 'class': 'ch-pace' }));
      svgEl.appendChild(s('text', { x: cx.toFixed(1), y: (top - 6).toFixed(1), 'text-anchor': 'middle', 'class': 'ch-txt' }, shortMoney(m.spent)));
      svgEl.appendChild(s('text', { x: cx.toFixed(1), y: H - 8, 'text-anchor': 'middle', 'class': 'ch-txt' }, monthName(m.month, 'short')));
    });
    svgEl.setAttribute('aria-label', 'Spending by month: ' + ms.map(function (m) { return monthName(m.month) + ' ' + money(m.spent); }).join(', ') + '.');
    cap.textContent = 'What you spent each month. The dashed line is that month\u2019s budget.';
  }

  /* The chart slider: swipe on a phone, arrows or dots on a computer. It moves on its own every
     8 seconds, stops while you're pointing at it or using it, and never moves with reduced motion. */
  var SLIDE = { i: 0, timer: null, hold: false, drag: 0 };
  function slideList() { return [].slice.call($('heroSlides').children); }
  function slideCount() { return slideList().length; }
  // The slides sit in a row and the row moves; no browser scrolling, so it can't drift from the dots.
  function place(animate) {
    var box = $('heroSlides');
    box.classList.toggle('moving', !!animate && !calmMotion());
    box.style.transform = 'translateX(calc(' + (-SLIDE.i * 100) + '% + ' + SLIDE.drag + 'px))';
  }
  function showSlide(i, animate) {
    var n = slideCount();
    SLIDE.i = (i + n) % n; SLIDE.drag = 0;
    place(animate); markSlide();
  }
  function markSlide() {
    [].forEach.call($('slideDots').children, function (d, k) { d.setAttribute('aria-current', k === SLIDE.i ? 'true' : 'false'); });
    slideList().forEach(function (sl, k) { sl.setAttribute('aria-hidden', k === SLIDE.i ? 'false' : 'true'); sl.setAttribute('aria-label', (k + 1) + ' of ' + slideCount()); });
    var cur = slideList()[SLIDE.i];
    if (cur && cur.querySelector('#histChart')) drawHistChart();
  }
  function calmMotion() { return (calm && calm.matches) || document.documentElement.getAttribute('data-motion') === 'reduce'; }
  function slideTick() {
    clearInterval(SLIDE.timer);
    SLIDE.timer = setInterval(function () {
      if (SLIDE.hold || calmMotion() || document.hidden || $('appView').hidden || !$('heroSlides').offsetParent) return;
      showSlide(SLIDE.i + 1, true);
    }, 8000);
  }
  function drawDots() {
    var dots = $('slideDots'); clear(dots);
    slideList().forEach(function (sl, k) {
      dots.appendChild(h('button', { 'class': 'slide-dot', type: 'button', 'aria-label': k === 0 && sl.id === 'heroText' ? 'Left to spend' : 'Chart ' + (k + 1), onclick: function () { showSlide(k, true); slideTick(); } }));
    });
  }
  function setupSlides() {
    var box = $('heroSlides'), wrap = box.parentNode;
    drawDots();
    $('slidePrev').addEventListener('click', function () { showSlide(SLIDE.i - 1, true); slideTick(); });
    $('slideNext').addEventListener('click', function () { showSlide(SLIDE.i + 1, true); slideTick(); });
    // swipe: the row follows the finger, then lands on the next or previous slide
    var sx = 0, sy = 0, sideways = null;
    wrap.addEventListener('touchstart', function (e) { SLIDE.hold = true; sx = e.touches[0].clientX; sy = e.touches[0].clientY; sideways = null; }, { passive: true });
    wrap.addEventListener('touchmove', function (e) {
      var dx = e.touches[0].clientX - sx, dy = e.touches[0].clientY - sy;
      if (sideways === null && (Math.abs(dx) > 8 || Math.abs(dy) > 8)) sideways = Math.abs(dx) > Math.abs(dy);
      if (!sideways) return;
      e.preventDefault();
      SLIDE.drag = dx; place(false);
    }, { passive: false });
    wrap.addEventListener('touchend', function () {
      if (sideways) { var dx = SLIDE.drag; showSlide(SLIDE.i + (dx < -50 ? 1 : dx > 50 ? -1 : 0), true); }
      setTimeout(function () { SLIDE.hold = false; slideTick(); }, 4000);
    }, { passive: true });
    ['mouseenter', 'focusin'].forEach(function (e) { wrap.addEventListener(e, function () { SLIDE.hold = true; }); });
    ['mouseleave', 'focusout'].forEach(function (e) { wrap.addEventListener(e, function () { SLIDE.hold = false; }); });
    wrap.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowRight') { e.preventDefault(); showSlide(SLIDE.i + 1, true); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); showSlide(SLIDE.i - 1, true); }
    });
    // redraw the charts whenever their width changes
    var lastW = 0;
    if (window.ResizeObserver) new ResizeObserver(function () {
      var w = box.clientWidth; if (!w || w === lastW || !S) return; lastW = w;
      drawChart(S.overview); drawFlowChart(S.overview); drawCatChart(S.overview); if (HERO_HIST && HERO_HIST.month === month) drawHistChart();
    }).observe(box);
    markSlide(); slideTick();
  }

  /* ---------- overview ---------- */
  function meterRow(cls, name, amt, pct, aria, foot, color) {
    var fill = h('span');
    fill.style.width = Math.max(0, Math.min(100, pct * 100)) + '%';
    var dot = color ? h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' }) : null;
    if (dot) dot.style.background = 'var(' + color + ')';
    return h('div', { 'class': 'cat ' + cls }, [
      h('div', { 'class': 'cat-head' }, [h('span', { 'class': 'cat-name' }, [dot, name]), h('span', { 'class': 'cat-amt num', text: amt })]),
      h('div', { 'class': 'meter', role: 'img', 'aria-label': aria }, [fill]),
      h('div', { 'class': 'cat-foot num', text: foot })
    ]);
  }
  /* Coming up: the next 30 days of paydays, bills and subscriptions, and checking along the way. */
  var CHECKING_EDIT = false;
  function renderComingUp() {
    var box = $('comingUp'); clear(box);
    var fc = S.forecast, st = S.settings;
    box.appendChild(h('div', { 'class': 'card-head' }, [h('h2', { id: 'h-coming', text: 'Coming up' }),
      fc && !CHECKING_EDIT ? h('button', { 'class': 'btn ghost small', type: 'button', text: 'Update checking', onclick: function () { CHECKING_EDIT = true; renderComingUp(); $('chk-now').focus(); } }) : null]));
    if (!fc || CHECKING_EDIT) {
      var inp = h('input', { 'class': 'cell', type: 'text', id: 'chk-now', inputmode: 'decimal', value: st.checking_now !== null && st.checking_now !== undefined ? toInput(st.checking_now) : '' });
      box.appendChild(h('p', { 'class': 'lede', text: 'Add your checking balance to see the next 30 days of paydays, bills and subscriptions.' }));
      box.appendChild(h('div', { 'class': 'inline-form' }, [labeled('chk-now', 'Checking right now', inp), h('div', {}, [h('button', { 'class': 'btn', type: 'button', text: 'Save', onclick: function () {
        var n = toCents(inp.value.replace(/[$,]/g, ''));
        if (!isFinite(n)) return showError(new Error('Type your checking balance.'));
        CHECKING_EDIT = false;
        api('PUT', '/api/plan-prefs', { checking_now: n, debt_extra: st.debt_extra || 0 }).then(load).catch(showError);
      } })])]));
      if (!S.incomes.length) box.appendChild(h('p', { 'class': 'hint', text: 'Add your pay in Setup → Income so paydays show up here.' }));
      return;
    }
    var low = fc.lowest, bp = fc.before_payday;
    var rows = [['Checking on ' + shortDate(fc.as_of), money(st.checking_now)]];
    if (bp) rows.push(['Before payday on ' + shortDate(bp.date), money(bp.balance), bp.balance < 0 ? 'neg-row' : '']);
    rows.push(['Lowest point, ' + shortDate(low.date), money(low.balance), low.balance < 0 ? 'neg-row' : '']);
    rows.push(['In 30 days', money(fc.end_balance)]);
    box.appendChild(viewList(rows));
    if (low.balance < 0) box.appendChild(h('p', { 'class': 'warn-line money', text: 'Checking goes below $0 on ' + shortDate(low.date) + '. Move money in before then, or pay a bill later.' }));
    var ul = h('ul', { 'class': 'coming num' });
    fc.events.filter(function (e) { return e.date >= S.today; }).slice(0, 8).forEach(function (e) {
      ul.appendChild(h('li', { 'class': 'coming-' + e.kind }, [h('span', { 'class': 'c-date', text: shortDate(e.date) }), h('span', { 'class': 'c-name', text: e.name + (e.kind === 'pay-est' ? ' (about)' : '') }),
        h('span', { 'class': 'c-amt money' + (e.amount > 0 ? ' pos' : ''), text: (e.amount > 0 ? '+' : '') + money(e.amount) }),
        h('span', { 'class': 'c-bal money' + (e.balance < 0 ? ' neg' : ''), text: money(e.balance) })]));
    });
    if (ul.firstChild) box.appendChild(ul);
    if (!S.incomes.length) box.appendChild(h('p', { 'class': 'hint', text: 'Add your pay in Setup → Income so paydays show up here.' }));
    else if (S.incomes.every(function (i) { return i.schedule === 'irregular'; }))
      box.appendChild(h('p', { 'class': 'hint', text: 'You’re paid by the job, so there are no paydays to show. When you get paid, add it with + and pick Income.' }));
  }

  /* Card colors: a color picked in Setup stays put. "Auto" follows the theme: the first card
     takes the accent color and the rest take colors that go with it. */
  // One palette for cards, categories and charts: [name, light-mode shade, dark-mode shade]
  var CARD_COLOR_NAMES = { blue: ['Blue', '#4f7ae8', '#6b8ef5'], teal: ['Teal', '#1fa593', '#2fb5a3'], purple: ['Purple', '#8d68dc', '#a07be8'], orange: ['Coral', '#e8784f', '#f08a6c'], pink: ['Pink', '#db62a1', '#e77bb3'], gold: ['Amber', '#e0a020', '#f0b43c'], green: ['Green', '#2f9e68', '#43b37e'], sky: ['Sky', '#2b93d1', '#3fa9e0'], mint: ['Mint', '#36b894', '#5ccfae'], rose: ['Rose', '#e2607c', '#ec7c95'], plum: ['Plum', '#b05fc6', '#c77ad8'], indigo: ['Indigo', '#6c6fe6', '#8486f2'], olive: ['Lime', '#7fa83a', '#9cc04a'], brown: ['Sand', '#b38658', '#c69a72'], gray: ['Gray', '#8a96a3', '#98a3b0'] };
  var AUTO_ORDER = ['blue', 'teal', 'orange', 'purple', 'pink', 'gold', 'sky', 'mint', 'rose', 'plum', 'indigo', 'olive', 'brown', 'green', 'gray'];
  function cardColors(accounts) {
    var accent = document.documentElement.getAttribute('data-accent') || 'green', out = {}, used = {};
    accounts.forEach(function (a) { if (a.color) used[a.color] = true; });
    var auto = [accent].concat(AUTO_ORDER.filter(function (c) { return c !== accent; })).filter(function (c) { return !used[c]; });
    if (!auto.length) auto = AUTO_ORDER.slice();
    var i = 0;
    accounts.forEach(function (a) { out[a.id] = 'var(--kc-' + (a.color || auto[i++ % auto.length]) + ')'; });
    return out;
  }
  function colorSelect(id, value, onSet, aria) {
    var sel = selectInput(id, [['', 'Auto (follows theme)']].concat(Object.keys(CARD_COLOR_NAMES).map(function (k) { return [k, CARD_COLOR_NAMES[k][0]]; })), value || '', onSet, aria);
    [].forEach.call(sel.options, function (o) {
      var c = CARD_COLOR_NAMES[o.value]; if (c) { o.setAttribute('data-light', c[1]); o.setAttribute('data-dark', c[2]); }
    });
    return sel;
  }

  // Credit utilization: what you owe on a card as a share of its limit
  function utilClass(pct) { return pct > 0.5 ? 'bad' : pct > 0.3 ? 'warn' : 'ok'; }
  function utilChip(o) {
    var lim = (S.acctMap[o.account_id] || {}).credit_limit;
    if (!lim) return null;
    var pct = Math.max(0, o.owed) / lim;
    return h('span', { 'class': 'util-chip util ' + utilClass(pct), title: 'Using ' + Math.round(pct * 100) + '% of a ' + money(lim) + ' limit',
      'aria-label': Math.round(pct * 100) + ' percent of the ' + money(lim) + ' limit', text: Math.round(pct * 100) + '%' });
  }

  // "Show all 10 cards" under a list that starts short
  var SHOW_ALL = { cards: false, savings: false };
  function showAllRow(key, n, noun, redraw, tag) {
    return h(tag || 'li', { 'class': 'show-all' }, [h('button', { 'class': 'linkbtn small', type: 'button', 'aria-expanded': SHOW_ALL[key] ? 'true' : 'false',
      text: SHOW_ALL[key] ? 'Show fewer' : 'Show all ' + n + ' ' + noun, onclick: function () { SHOW_ALL[key] = !SHOW_ALL[key]; redraw(); } })]);
  }

  /* Paying a card: in full from one account, or split across several (checking and savings, say).
     Each part is saved as its own payment, so a part from savings comes out of that balance. */
  function cardPayForm(o) {
    var sources = S.accounts.filter(function (a) { return a.kind !== 'credit'; });
    var choices = sources.map(function (a) { return [a.id, a.name]; });
    var first = (sources.filter(function (a) { return a.kind === 'checking'; })[0] || sources[0] || {}).id;
    var split = PAYING.mode === 'split', n = 0;
    var rows = h('div', { 'class': 'pay-rows' });
    var left = h('p', { 'class': 'hint money pay-left' });
    function cents(inp) { var v = inp.value.trim(); return v === '' ? 0 : toCents(v.replace(/[$,]/g, '')); }
    function update() {
      if (!split) return;
      var sum = 0; rows.querySelectorAll('.pay-amt').forEach(function (i) { var c = cents(i); if (c > 0) sum += c; });
      var rest = Math.max(0, o.owed) - sum;
      left.textContent = rest > 0 ? money(rest) + ' left on the card' : rest < 0 ? money(-rest) + ' more than the balance' : 'That covers the whole balance.';
    }
    function addRow(amount) {
      var i = n++, id = 'pay-' + o.account_id + '-' + i;
      var amt = h('input', { 'class': 'cell pay-amt', type: 'text', id: id + '-amt', inputmode: 'decimal', value: amount ? toInput(amount) : '', placeholder: '0.00' });
      amt.addEventListener('input', update);
      var src = selectInput(id + '-from', choices, i === 0 || !sources[1] ? first : (sources.filter(function (a) { return a.id !== first; })[0] || {}).id, function () {}, 'Paid from');
      src.classList.add('pay-src');
      var row = h('div', { 'class': 'pay-part' }, [labeled(id + '-amt', i === 0 ? 'Amount' : 'And', amt), labeled(id + '-from', 'From', src)]);
      if (i > 1) row.appendChild(h('button', { 'class': 'linkbtn small', type: 'button', text: 'Remove', onclick: function () { row.remove(); update(); } }));
      rows.appendChild(row);
      return amt;
    }
    var day = h('input', { type: 'date', id: 'pay-date-' + o.account_id, value: S.today.slice(0, 7) === month ? S.today : month + '-01', 'aria-label': 'Date paid' });
    var firstAmt = addRow(split ? 0 : Math.max(0, o.owed));
    if (split) addRow(0);
    update();
    setTimeout(function () { firstAmt.focus(); }, 0);
    return h('div', { 'class': 'card-pay' }, [rows,
      split ? h('div', { 'class': 'pay-more' }, [left, h('button', { 'class': 'linkbtn small', type: 'button', text: '+ Another account', onclick: function () { addRow(0).focus(); } })]) : null,
      h('div', { 'class': 'pay-end' }, [labeled('pay-date-' + o.account_id, 'Date', day),
        h('button', { 'class': 'btn', type: 'button', text: 'Save payment', onclick: function () {
          var parts = [], bad = false;
          rows.querySelectorAll('.pay-part').forEach(function (r) {
            var c = cents(r.querySelector('.pay-amt'));
            if (!isFinite(c) || c < 0) bad = true; else if (c > 0) parts.push({ amount: c, from: +r.querySelector('select').value });
          });
          if (bad || !parts.length || !day.value) return showError(new Error('Type what you paid and pick the date.'));
          PAYING = null;
          var ids = [], total = parts.reduce(function (a, p) { return a + p.amount; }, 0);
          parts.reduce(function (pr, p) {
            return pr.then(function () {
              var src = S.acctMap[p.from];
              return api('POST', '/api/payments', { account_id: o.account_id, date: day.value, amount: p.amount, from_id: src && src.kind !== 'checking' ? p.from : null })
                .then(function (r) { ids.push(r.id); });
            });
          }, Promise.resolve()).then(load).then(function () {
            var how = parts.map(function (p) { return money(p.amount) + ' ' + (S.acctMap[p.from] || {}).name; }).join(' \u00b7 ');
            toast('Paid ' + money(total) + ' on ' + o.name, 'Undo', function () {
              ids.reduce(function (pr, id) { return pr.then(function () { return api('DELETE', '/api/payments/' + id); }); }, Promise.resolve()).then(load).catch(showError);
            }, parts.length > 1 ? how : 'From ' + (S.acctMap[parts[0].from] || {}).name);
          }).catch(function (e) { load(); showError(e); });
        } })])
    ]);
  }

  /* Cards to pay off: a running balance per card, and a Paid button to record a payment. */
  var PAYING = null, CARD_OPEN = {};
  function renderCards(t) {
    var bar = $('cardsBar'); clear(bar);
    var list = $('cardsList'); clear(list);
    var cards = t.cards || [], total = cards.reduce(function (a, c) { return a + Math.max(0, c.owed); }, 0), colors = cardColors(S.accounts);
    cards.forEach(function (o, idx) {
      var color = colors[o.account_id];
      if (total > 0 && o.owed > 0) { var seg = h('span'); seg.style.width = (o.owed / total * 100) + '%'; seg.style.background = color; bar.appendChild(seg); }
      if (!SHOW_ALL.cards && idx >= 6 && !(PAYING && PAYING.id === o.account_id)) return;   // long lists start short
      var sw = h('span', { 'class': 'sw' }); sw.style.background = color;
      var bits = [];
      if (o.carried) bits.push((o.carried > 0 ? money(o.carried) + ' left from ' : money(-o.carried) + ' credit from ') + monthName(shiftMonth(month, -1)));
      bits.push(money(o.charges) + ' charged');
      if (o.paid > 0) bits.push(money(o.paid) + ' paid'); else if (o.paid < 0) bits.push(money(-o.paid) + ' added to the balance');
      var payBtn = h('button', { 'class': 'btn ghost small pay-btn', type: 'button', id: 'pay-' + o.account_id, text: PAYING && PAYING.id === o.account_id ? 'Cancel' : 'Paid',
        onclick: function () { PAYING = PAYING && PAYING.id === o.account_id ? null : { id: o.account_id, mode: null }; renderCards(t); } });
      // One line per card: what's on it now. Tap the name for how it got there and to undo a payment.
      var open = !!CARD_OPEN[o.account_id];
      var nameBtn = h('button', { 'class': 'nm card-name', type: 'button', 'aria-expanded': open ? 'true' : 'false', text: o.name,
        onclick: function () { CARD_OPEN[o.account_id] = !open; renderCards(t); } });
      var li = h('li', { 'class': 'card-row' }, [
        h('div', { 'class': 'card-top' }, [sw, nameBtn, utilChip(o), h('span', { 'class': 'am num money' + (o.owed < 0 ? ' pos' : ''), text: o.owed < 0 ? money(-o.owed) + ' credit' : money(o.owed) }), payBtn])
      ]);
      if (open) {
        li.appendChild(h('div', { 'class': 'card-sub hint money', text: bits.join(' \u00b7 ') }));
        o.payments.forEach(function (p) {
          li.appendChild(h('div', { 'class': 'pay-line hint money' }, [(p.note === 'Balance check' ? 'Balance check: ' + (p.amount < 0 ? 'added ' + money(-p.amount) : 'took off ' + money(p.amount)) : p.amount < 0 ? 'Starting balance ' + money(-p.amount) : 'Paid ' + money(p.amount)) + (p.from_id && S.acctMap[p.from_id] ? ' from ' + S.acctMap[p.from_id].name : '') + ' on ' + shortDate(p.date) + (p.note && p.note !== 'Balance check' && p.note !== 'Starting balance' ? ' (' + p.note + ')' : ''),
            h('button', { 'class': 'linkbtn small', type: 'button', text: 'Undo', 'aria-label': p.note === 'Balance check' ? 'Remove the balance check' : p.amount < 0 ? 'Remove the starting balance' : 'Remove the ' + money(p.amount) + ' payment',
              onclick: function () { api('DELETE', '/api/payments/' + p.id).then(load).catch(showError); } })]));
        });
      }
      if (PAYING && PAYING.id === o.account_id) li.appendChild(PAYING.mode ? cardPayForm(o) : h('div', { 'class': 'pay-choice' }, [
        h('button', { 'class': 'btn', type: 'button', text: 'Paid in full', onclick: function () { PAYING.mode = 'full'; renderCards(t); } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Split it', onclick: function () { PAYING.mode = 'split'; renderCards(t); } })
      ]));
      list.appendChild(li);
    });
    if (cards.length > 6) list.appendChild(showAllRow('cards', cards.length, 'cards', function () { renderCards(t); }));
    if (!cards.length) list.appendChild(h('li', { 'class': 'hint', text: 'No credit cards yet. Add one in Setup.' }));
    else list.appendChild(h('li', { 'class': 'card-total' }, [h('span', { 'class': 'nm', text: 'Still to pay' }), h('span', { 'class': 'am num money', text: money(total) })]));
    // utilization across the cards that have a limit
    var limited = cards.filter(function (o) { return (S.acctMap[o.account_id] || {}).credit_limit > 0; });
    if (limited.length) {
      var lim = limited.reduce(function (a, o) { return a + S.acctMap[o.account_id].credit_limit; }, 0);
      var used = limited.reduce(function (a, o) { return a + Math.max(0, o.owed); }, 0), pct = used / lim;
      list.appendChild(h('li', { 'class': 'card-util' }, [
        h('span', { 'class': 'util-txt' }, ['Using ', h('strong', { 'class': 'util ' + utilClass(pct), text: Math.round(pct * 100) + '%' }),
          ' of ' + money(lim) + ' in card limits' + (limited.length < cards.length ? ' (' + limited.length + ' of ' + cards.length + ' cards have a limit)' : '') + '.']),
        h('span', { 'class': 'hint', text: 'Under 30% is good for your credit score. Under 10% is best.' })]));
    }
    bar.setAttribute('aria-label', 'Card balances total ' + money(total));
  }

  function renderOverview(t) {
    var box = $('catList'); clear(box);
    t.by_category.forEach(function (bc) {
      var c = S.catMap[bc.id], limit = c.monthly_limit, spent = bc.spent;
      var pct = limit > 0 ? spent / limit : (spent > 0 ? 2 : 0);
      var cls = pct > 1 ? 'over' : (pct >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok');
      var roll = (t.rollover || {})[bc.id] || 0;
      limit += roll;   // rollover adds last month's leftover (or takes last month's overspending)
      pct = limit > 0 ? spent / limit : (spent > 0 ? 2 : 0);
      cls = pct > 1 ? 'over' : (pct >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok');
      var left = limit - spent;
      var foot = (left >= 0 ? money(left) + ' left' : money(-left) + ' over the limit') +
        (roll ? ' \u00b7 ' + (roll > 0 ? 'includes ' + money(roll) + ' rolled over' : money(-roll) + ' overspent last month taken off') : '');
      box.appendChild(meterRow(cls, c.name, money(spent) + ' of ' + money(limit), pct,
        Math.round(pct * 100) + ' percent of the ' + c.name + ' limit used', foot, catVar(c.id)));
    });
    if (!t.by_category.length) box.appendChild(h('p', { 'class': 'lede', text: 'Add categories in Setup.' }));

    renderAttention(t);
    renderFeed(t);
    renderCards(t);
    renderSavings(t);
  }
  /* Coming up: paydays, bills and subscriptions for the next 30 days, in date order. */
  function renderFeed(t) {
    var box = $('feed'); clear(box);
    if (month !== S.today.slice(0, 7)) return;
    var today = new Date(S.today + 'T12:00:00'), end = new Date(today.getTime() + 30 * 864e5), items = [], status = byId(t.bills);
    function iso(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function acct(id) { return (S.acctMap[id] || {}).name || ''; }
    (S.paydays || []).forEach(function (p) { if (p.date >= S.today) items.push({ date: p.date, name: p.name, kind: 'Pay', amount: p.amount, cls: 'f-pay' }); });
    S.bills.forEach(function (b) {
      [0, 1].forEach(function (k) {
        var d = new Date(today.getFullYear(), today.getMonth() + k, 1), last = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
        d.setDate(Math.min(b.due_day, last));
        var ds = iso(d), st = status[b.id];
        if (ds < S.today || d > end || (k === 0 && st && st.paid)) return;
        items.push({ date: ds, name: b.name, kind: 'Bill', where: acct(b.account_id), amount: -b.amount, cls: 'f-bill' });
      });
    });
    S.subscriptions.forEach(function (x) {
      if (x.active && x.next_date && x.next_date >= S.today && x.next_date <= iso(end)) items.push({ date: x.next_date, name: x.name, kind: 'Subscription', where: acct(x.account_id), amount: -x.amount, cls: 'f-sub' });
    });
    items.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : b.amount - a.amount; });
    if (!items.length) return;
    var week = iso(new Date(today.getTime() + 7 * 864e5)), groups = [['This week', items.filter(function (x) { return x.date <= week; })], ['Later', items.filter(function (x) { return x.date > week; })]];
    groups.forEach(function (g) {
      if (!g[1].length) return;
      box.appendChild(h('h3', { 'class': 'feed-h', text: g[0] }));
      var ul = h('ul', { 'class': 'feed' });
      g[1].slice(0, 8).forEach(function (x) {
        var d = new Date(x.date + 'T12:00:00');
        ul.appendChild(h('li', { 'class': 'feed-row' }, [
          h('span', { 'class': 'feed-date', 'aria-hidden': 'true' }, [h('span', { 'class': 'feed-dow', text: d.toLocaleDateString(undefined, { weekday: 'short' }) }), h('span', { 'class': 'feed-day', text: String(d.getDate()) })]),
          h('span', { 'class': 'feed-main' }, [h('span', { 'class': 'feed-name', text: x.name }), h('span', { 'class': 'feed-sub ' + x.cls, text: x.kind + (x.where ? ' \u00b7 ' + x.where : '') + ' \u00b7 ' + shortDate(x.date) })]),
          h('span', { 'class': 'feed-amt money' + (x.amount > 0 ? ' pos' : ''), text: (x.amount > 0 ? '+' : '\u2212') + money(Math.abs(x.amount)) })]));
      });
      box.appendChild(ul);
    });
  }
  /* The Overview pills: one list at a time, remembered for this visit. */
  var OV_PANES = ['coming', 'spending', 'cards', 'savings'];
  function showPane(k, focus, auto) {
    OV_PANES.forEach(function (x) {
      var on = x === k, b = $('ovp-' + x);
      b.setAttribute('aria-selected', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1;
      $('ov-' + x).hidden = !on;
    });
    if (focus) $('ovp-' + k).focus();
    if (!auto) try { sessionStorage.setItem('budget.ovPane', k); } catch (e) { /* storage blocked */ }
  }
  function initPanes() {
    OV_PANES.forEach(function (x, i) {
      var b = $('ovp-' + x);
      b.addEventListener('click', function () { showPane(x, false); });
      b.addEventListener('keydown', function (e) {
        var n = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
        if (n) { e.preventDefault(); showPane(OV_PANES[(i + n + OV_PANES.length) % OV_PANES.length], true); }
      });
    });
    var kept = null; try { kept = sessionStorage.getItem('budget.ovPane'); } catch (e) { kept = null; }
    showPane(OV_PANES.indexOf(kept) >= 0 ? kept : 'coming', false);
    // The lists take turns on their own, like the charts: every 10 seconds, not while you're touching,
    // pointing at or typing in them, not once you've scrolled past the pills, and never with reduced motion.
    var view = $('view-overview'), hold = false, rest = 0;
    ['mouseenter', 'focusin'].forEach(function (e) { view.addEventListener(e, function () { hold = true; }); });
    ['mouseleave', 'focusout'].forEach(function (e) { view.addEventListener(e, function () { hold = false; }); });
    view.addEventListener('touchstart', function () { hold = true; }, { passive: true });
    view.addEventListener('touchend', function () { hold = false; rest = Date.now() + 10000; }, { passive: true });
    view.addEventListener('click', function () { rest = Date.now() + 20000; });   // you picked one: give it a while
    setInterval(function () {
      var bar = document.querySelector('.ov-pills'), top = bar.getBoundingClientRect().top;
      if (hold || Date.now() < rest || calmMotion() || document.hidden || !S || view.hidden || $('appView').hidden || top < 0 || top > window.innerHeight - 60 || document.querySelector('dialog[open]')) return;
      var cur = OV_PANES.filter(function (x) { return !$('ov-' + x).hidden; })[0];
      showPane(OV_PANES[(OV_PANES.indexOf(cur) + 1) % OV_PANES.length], false, true);
    }, 10000);
  }
  // The month's math. Lives on Reports, where the numbers are.
  function renderLedger(t) {
    var dl = $('ledger'); clear(dl);
    function row(label, value, cls, strong) {
      dl.appendChild(h('div', { 'class': strong ? 'strong' : '' }, [h('dt', { text: label }), h('dd', { 'class': cls || '', text: value })]));
    }
    row('Take-home pay so far', t.take_home > 0 ? money(t.take_home) + (t.income_logged ? ' (' + money(t.income_logged) + ' logged)' : '') : 'Not entered yet');
    row('Fixed bills', money(t.bills_total) + ' (' + t.bills_paid_count + ' of ' + S.bills.length + ' paid)');
    row('Spending budget', money(t.budget));
    row('Savings plan', money(S.settings.plan));
    if (t.from_savings) row('Paid from savings', money(t.from_savings) + ' (not in the budget)');
    if (t.left_over === null) row('If you spend the whole budget', 'Add both paychecks in Setup', '', true);
    else row('If you spend the whole budget', money(t.left_over), t.left_over < 0 ? 'neg' : 'pos', true);
    row('Checking after paying cards', t.checking_after === null ? 'Add your balance in Setup' : money(t.checking_after),
      t.checking_after !== null && t.checking_after < 0 ? 'neg' : '', true);
  }

  /* Needs attention: the few things to do now, newest worry first. Each one goes where it's handled. */
  function tabNamed(id) { return tabs.indexOf($(id)); }
  function renderAttention(t) {
    var ul = $('attention'); clear(ul);
    var items = [], isNow = month === S.today.slice(0, 7), today = +S.today.slice(8, 10);
    function add(kind, text, sub, go, btn) { items.push({ kind: kind, text: text, sub: sub, go: go, btn: btn }); }
    var fc = S.forecast;
    if (isNow && fc && fc.lowest && fc.lowest.balance < 0)
      add('bad', 'Checking goes below $0 on ' + shortDate(fc.lowest.date), 'Lowest point ' + money(fc.lowest.balance), function () { selectTab(tabNamed('tab-bills'), false); });
    if (t.unsorted_count > 0)
      add('warn', t.unsorted_count + (t.unsorted_count === 1 ? ' purchase needs' : ' purchases need') + ' a category', money(t.unsorted_amount), function () { selectTab(tabNamed('tab-purchases'), false); });
    if (isNow) {
      (S.pay_due || []).forEach(function (p) {
        var inc = S.incomes.filter(function (i) { return i.name === p.name; })[0] || {};
        var noHours = inc.hourly_rate > 0 && !p.estimate;
        add('ok', 'Did ' + p.name + ' come in on ' + shortDate(p.date) + '?', noHours ? 'Add your hours to see about how much' : (inc.varies || inc.hourly_rate ? 'About ' : '') + money(p.amount), null,
          { label: noHours ? 'Add hours' : 'Log it', act: function () { openPaySheet([p]); } });
      });
      // bills and subscriptions due soon show in the Coming up list right under this, so not twice
    }
    items.slice(0, 6).forEach(function (it) {
      var main = [h('span', { 'class': 'attn-dot ' + it.kind, 'aria-hidden': 'true' }),
        h('span', { 'class': 'attn-main' }, [h('span', { 'class': 'attn-text', text: it.text }), h('span', { 'class': 'attn-sub money', text: it.sub })])];
      if (it.btn) ul.appendChild(h('li', { 'class': 'attn-row' }, main.concat([h('button', { 'class': 'btn small', type: 'button', text: it.btn.label, onclick: it.btn.act })])));
      else {
        var b = h('button', { 'class': 'attn-row attn-go', type: 'button', onclick: it.go }, main.concat([s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })]));
        b.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
        ul.appendChild(h('li', {}, [b]));
      }
    });
    if (!items.length) ul.appendChild(h('li', { 'class': 'attn-empty' }, [h('span', { 'class': 'attn-dot ok', 'aria-hidden': 'true' }),
      isNow ? 'You\u2019re all caught up.' : 'Nothing to do for ' + monthName(month) + '.']));
  }

  function renderSavings(t) {
    var g = $('goals'); clear(g);
    var pots = savingsAccounts(), plan = S.settings.plan || 0;
    if (plan || pots.length) g.appendChild(h('div', { 'class': 'save-sum' }, [
      h('div', {}, [h('span', { 'class': 'hint', text: 'Planned each month' }), h('strong', { 'class': 'money', text: money(plan) })]),
      h('div', {}, [h('span', { 'class': 'hint', text: 'Total savings' }), h('strong', { 'class': 'money', text: money(pots.reduce(function (n, a) { return n + a.balance; }, 0)) })])]));
    pots.slice(0, SHOW_ALL.savings ? pots.length : 4).forEach(function (a) {
      var pct = a.goal > 0 ? Math.min(1, a.balance / a.goal) : 0;
      g.appendChild(meterRow('ok', a.name, money(a.balance) + (a.goal ? ' of ' + money(a.goal) : ''), pct,
        Math.round(pct * 100) + ' percent of the goal saved', a.goal ? (a.balance >= a.goal ? 'Goal reached' : money(a.goal - a.balance) + ' to go') : 'No goal set'));
    });
    if (pots.length > 4) g.appendChild(showAllRow('savings', pots.length, 'accounts', function () { renderSavings(t); }, 'div'));
    if (!pots.length) g.appendChild(h('p', { 'class': 'hint', text: 'No savings accounts yet. Add them in Setup → Savings.' }));
    var split = (t.savings_split || []).map(function (x) { return money(x.amount) + ' to ' + ((S.acctMap[x.account_id] || {}).name || 'savings'); });
    $('goalNote').textContent = t.savings_now && split.length ? 'If the month ended today you could move ' + money(t.savings_now) + ': ' + split.join(', then ') + '.' : '';
  }

  /* ---------- purchases ---------- */
  function txCat(tx) { return tx.category_id !== null ? tx.category_id : tx.auto_category_id; }
  function sorted(list, mode) {
    var out = list.slice();
    function cmpDate(a, b) { return a.date < b.date ? -1 : (a.date > b.date ? 1 : a.id - b.id); }
    function text(a, b) { return a < b ? -1 : (a > b ? 1 : 0); }
    function acct(tx) { return (S.acctMap[tx.account_id] || {}).name || ''; }
    out.sort(function (a, b) {
      switch (mode) {
        case 'date-asc': return cmpDate(a, b);
        case 'card': return text(acct(a), acct(b)) || cmpDate(a, b);
        case 'category': return text(catName(txCat(a)) || '~', catName(txCat(b)) || '~') || cmpDate(a, b);
        case 'store': return text(a.description.toLowerCase(), b.description.toLowerCase()) || cmpDate(a, b);
        case 'amount-asc': return (a.amount - b.amount) || cmpDate(a, b);
        case 'amount-desc': return (b.amount - a.amount) || cmpDate(a, b);
        default: return -cmpDate(a, b);
      }
    });
    return out;
  }
  function txBody(tx, changes) {
    var b = { date: tx.date, description: tx.description, amount: tx.amount, account_id: tx.account_id, category_id: tx.category_id, budget_month: tx.budget_month || null };
    Object.keys(changes).forEach(function (k) { b[k] = changes[k]; });
    return b;
  }
  var OPEN_TX = {};
  function dayLabel(iso) { return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }); }
  function txAmount(cents) { return cents < 0 ? '+' + money(-cents) : money(cents); }
  // A split purchase is several rows that share split_id. Show it as one: the first part,
  // with the full amount and every part in _parts.
  function joinSplits(list) {
    var parts = {};
    list.forEach(function (tx) { if (tx.split_id) (parts[tx.split_id] = parts[tx.split_id] || []).push(tx); });
    return list.filter(function (tx) { return !tx.split_id || tx.id === tx.split_id || !parts[tx.split_id].some(function (p) { return p.id === tx.split_id; }); })
      .map(function (tx) {
        if (!tx.split_id) return tx;
        var p = parts[tx.split_id];
        return Object.assign({}, tx, { amount: p.reduce(function (a, x) { return a + x.amount; }, 0), _parts: p });
      });
  }
  function spendOf(tx) {   // what counts toward the budget ("Not spending" parts don't)
    return (tx._parts || [tx]).reduce(function (a, p) { var c = S.catMap[txCat(p)]; return a + (!c || c.counts ? p.amount : 0); }, 0);
  }
  // Quick chips above the list: one tap instead of searching
  var PFILTER = 'all';
  function needsCat(tx) { return (tx._parts || [tx]).some(function (p) { return txCat(p) === null; }); }
  function weekAgo() { var d = new Date(S.today + 'T12:00:00'); d.setDate(d.getDate() - 6); return d.toISOString().slice(0, 10); }
  function drawChips(all) {
    var box = $('pChips'); clear(box);
    var isNow = month === S.today.slice(0, 7), unsorted = all.filter(needsCat).length;
    var chips = [['all', 'All']];
    if (isNow) chips.push(['week', 'Last 7 days']);
    if (unsorted) chips.push(['unsorted', 'Needs a category (' + unsorted + ')']);
    chips.push(['refunds', 'Refunds']);
    if (!chips.some(function (c) { return c[0] === PFILTER; })) PFILTER = 'all';
    chips.forEach(function (c) {
      box.appendChild(h('button', { 'class': 'chip', type: 'button', 'aria-pressed': PFILTER === c[0] ? 'true' : 'false', text: c[1],
        onclick: function () { PFILTER = c[0]; renderPurchases(); } }));
    });
    var custom = $('sortBy').value !== 'date-desc' || $('cardFilter').value !== 'all';
    $('filterBtn').classList.toggle('on', custom);
    $('filterBtn').setAttribute('aria-label', custom ? 'Sort and filter (changed)' : 'Sort and filter');
  }
  function renderPurchases() {
    var q = $('q').value.trim().toLowerCase(), cardF = $('cardFilter').value, mode = $('sortBy').value;
    var joined = joinSplits(S.transactions), since = weekAgo();
    drawChips(joined);
    var rows = joined.filter(function (tx) {
      if (cardF !== 'all' && String(tx.account_id) !== cardF) return false;
      if (PFILTER === 'week' && tx.date < since) return false;
      if (PFILTER === 'unsorted' && !needsCat(tx)) return false;
      if (PFILTER === 'refunds' && tx.amount >= 0) return false;
      if (!q) return true;
      var acct = (S.acctMap[tx.account_id] || {}).name || '';
      return tx.description.toLowerCase().indexOf(q) > -1 || acct.toLowerCase().indexOf(q) > -1 ||
        (tx._parts || [tx]).some(function (p) { return (catName(txCat(p)) || 'pick a category').toLowerCase().indexOf(q) > -1; });
    });
    rows = sorted(rows, mode);
    var body = $('purchBody'); clear(body);
    var sum = 0, byDate = mode === 'date-desc' || mode === 'date-asc', group = null, dayTotal = null;
    // income logged this month sits with the purchases of its day, in green, outside the spending total
    var incomes = (S.overview.received || []).filter(function (r) { return cardF === 'all' && (!q || ('income ' + r.source).toLowerCase().indexOf(q) > -1); });
    if (byDate) {
      var mixed = rows.map(function (tx) { return { d: tx.date, tx: tx }; }).concat(incomes.map(function (r) { return { d: r.date, inc: r }; }));
      mixed.sort(function (a, b) { return mode === 'date-asc' ? (a.d < b.d ? -1 : a.d > b.d ? 1 : 0) : (a.d > b.d ? -1 : a.d < b.d ? 1 : 0); });
      rows = mixed;
    } else {
      rows = rows.map(function (tx) { return { d: tx.date, tx: tx }; }).concat(incomes.map(function (r) { return { d: r.date, inc: r }; }));
    }
    rows.forEach(function (item) {
      if (item.inc) {
        if (byDate && item.d !== group) { group = item.d; dayTotal = h('span', { 'class': 'tx-day-total money' }); dayTotal._sum = 0;
          body.appendChild(h('li', { 'class': 'tx-day' }, [h('span', { text: dayLabel(item.d) }), dayTotal])); }
        body.appendChild(incomeRow(item.inc, byDate));
        return;
      }
      var tx = item.tx, spend = spendOf(tx);
      sum += spend;   // "Not spending" rows like payroll and card payments are left out
      if (byDate && tx.date !== group) {
        group = tx.date;
        dayTotal = h('span', { 'class': 'tx-day-total money' });
        body.appendChild(h('li', { 'class': 'tx-day' }, [h('span', { text: dayLabel(tx.date) }), dayTotal]));
        dayTotal._sum = 0;
      }
      if (byDate && spend) { dayTotal._sum += spend; dayTotal.textContent = money(dayTotal._sum); }
      body.appendChild(txRow(tx, byDate));
    });
    if (!rows.length) body.appendChild(h('li', { 'class': 'empty', text: S.transactions.length ? 'Nothing this month matches.' : 'Nothing for ' + monthName(month) + ' yet. Tap + to add one.' }));
    $('listCount').textContent = rows.length + (rows.length === 1 ? ' purchase' : ' purchases');
    $('listTotal').textContent = 'Spent ' + money(sum) + (q || cardF !== 'all' || PFILTER !== 'all' ? '' : ' \u00b7 ' + money(S.overview.left) + ' left');
    searchOtherMonths();
  }

  /* Search reaches past this month: matches from every other month show below, by month. */
  var SEARCH = { q: '', timer: null, results: [] };
  function searchOtherMonths() {
    var q = $('q').value.trim(), box = $('otherMonths');
    if (q.length < 2) { box.hidden = true; clear(box); SEARCH.q = ''; return; }
    if (q === SEARCH.q) return drawOtherMonths();
    clearTimeout(SEARCH.timer);
    SEARCH.timer = setTimeout(function () {
      api('GET', '/api/search?q=' + encodeURIComponent(q)).then(function (r) {
        if ($('q').value.trim() !== q) return;   // they kept typing
        SEARCH.q = q; SEARCH.results = r.results; SEARCH.more = r.more; drawOtherMonths();
      }).catch(showError);
    }, 250);
  }
  function drawOtherMonths() {
    var box = $('otherMonths'); clear(box);
    var cardF = $('cardFilter').value, byMonth = {};
    joinSplits(SEARCH.results).forEach(function (tx) {
      var m = tx.budget_month || tx.date.slice(0, 7);
      if (m === month || (cardF !== 'all' && String(tx.account_id) !== cardF)) return;
      (byMonth[m] = byMonth[m] || []).push(tx);
    });
    var months = Object.keys(byMonth).sort().reverse();
    box.hidden = false;
    box.appendChild(h('h3', { 'class': 'om-head', text: months.length ? 'Other months' : 'Nothing in other months' }));
    months.forEach(function (m) {
      var list = byMonth[m], total = list.reduce(function (a, tx) { return a + spendOf(tx); }, 0);
      box.appendChild(h('div', { 'class': 'tx-day' }, [h('span', { text: monthName(m) + ' \u00b7 ' + list.length }), h('span', { 'class': 'tx-day-total money', text: money(total) })]));
      var ul = h('ul', { 'class': 'txlist num' });
      list.forEach(function (tx) {
        var cats = (tx._parts || [tx]).map(function (p) { return catName(txCat(p)) || 'No category'; });
        ul.appendChild(h('li', { 'class': 'tx' }, [h('button', { type: 'button', 'class': 'tx-row', onclick: function () {
          OPEN_TX[tx.id] = true;
          setMonth(m).then(function () { var r = $('tx-' + tx.id); if (r) { r.scrollIntoView({ block: 'center' }); r.focus(); } });
        } }, [h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: tx.description }),
            h('span', { 'class': 'tx-sub', text: dayLabel(tx.date) + ' \u00b7 ' + (tx._parts ? 'Split: ' : '') + cats.join(', ') })]),
          h('span', { 'class': 'tx-amt money' + (tx.amount < 0 ? ' pos' : ''), text: txAmount(tx.amount) }),
          s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })])]));
        ul.lastChild.querySelector('svg').appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
      });
      box.appendChild(ul);
    });
    if (SEARCH.more) box.appendChild(h('p', { 'class': 'hint', text: 'Showing the newest 500 matches. Type more to narrow it down.' }));
  }
  function incomeRow(r, byDate) {
    var open = !!OPEN_TX['inc' + r.id];
    var toggle = h('button', { type: 'button', 'class': 'tx-row', id: 'inc-' + r.id, 'aria-expanded': open ? 'true' : 'false' }, [
      h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: r.source || 'Income' }),
        h('span', { 'class': 'tx-sub' }, [byDate ? null : dayLabel(r.date) + ' · ', h('span', { 'class': 'tx-income', text: 'Income' })])]),
      h('span', { 'class': 'tx-amt money pos', text: '+' + money(r.amount) }),
      s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })
    ]);
    toggle.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
    toggle.addEventListener('click', function () { if (OPEN_TX['inc' + r.id]) delete OPEN_TX['inc' + r.id]; else OPEN_TX['inc' + r.id] = true; renderPurchases(); if ($('inc-' + r.id)) $('inc-' + r.id).focus(); });
    var li = h('li', { 'class': 'tx' + (open ? ' open' : '') }, [toggle]);
    if (open) li.appendChild(h('div', { 'class': 'tx-more' }, [h('p', { 'class': 'hint', text: 'Counts toward ' + monthName(r.date.slice(0, 7)) + '’s pay. It doesn’t change your spending.' }),
      h('div', { 'class': 'tx-actions' }, [h('button', { 'class': 'btn ghost small danger', type: 'button', text: 'Remove income', onclick: function () {
        if (sure((r.source || 'this income') + ' on ' + usDate(r.date))) { delete OPEN_TX['inc' + r.id]; save('DELETE', '/api/income_log/' + r.id); } } })])]));
    return li;
  }
  function txRow(tx, byDate) {
    var open = !!OPEN_TX[tx.id], cid = txCat(tx), cname = catName(cid), acct = (S.acctMap[tx.account_id] || {}).name || '';
    var sub = [];
    if (!byDate) sub.push(dayLabel(tx.date));
    if (tx.budget_month && tx.budget_month !== tx.date.slice(0, 7)) sub.push(h('span', { 'class': 'tx-moved', text: 'Counts in ' + monthName(tx.budget_month) }));
    var ak = (S.acctMap[tx.account_id] || {}).kind;
    if (ak === 'emergency' || ak === 'hysa') sub.push(h('span', { 'class': 'tx-saved', text: 'From ' + (S.acctMap[tx.account_id] || {}).name }));
    else if (tx._parts) sub.push(h('span', { 'class': 'tx-split', text: 'Split: ' + tx._parts.map(function (p) { return catName(txCat(p)) || 'No category'; }).join(', ') }));
    else if (cid === null) sub.push(h('span', { 'class': 'tx-pick', text: 'Pick a category' }));
    var subLine = sub.length ? h('span', { 'class': 'tx-sub' }, sub.reduce(function (a, x, i) { if (i) a.push(' · '); a.push(x); return a; }, [])) : null;
    var toggle = h('button', { type: 'button', 'class': 'tx-row', id: 'tx-' + tx.id, 'aria-expanded': open ? 'true' : 'false', 'aria-controls': 'tx-more-' + tx.id }, [
      h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: tx.description }), subLine]),
      h('span', { 'class': 'tx-amt money' + (tx.amount < 0 ? ' pos' : ''), text: txAmount(tx.amount) }),
      s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })
    ]);
    toggle.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
    toggle.addEventListener('click', function () {
      if (OPEN_TX[tx.id]) delete OPEN_TX[tx.id]; else OPEN_TX[tx.id] = true;
      var li = toggle.parentNode, fresh = txRow(tx, byDate);
      li.replaceWith(fresh); $('tx-' + tx.id).focus();
    });
    var li = h('li', { 'class': 'tx' + (open ? ' open' : '') }, [toggle]);
    if (!open) return li;

    // details: everything about the purchase, changeable in place
    function upd(changes) {   // a split purchase changes every part
      (tx._parts || [tx]).reduce(function (pr, p) { return pr.then(function () { return api('PUT', '/api/transactions/' + p.id, txBody(p, changes)); }); }, Promise.resolve())
        .then(load).catch(function (e) { showError(e); load(); });
    }
    var auto = catName(tx.auto_category_id);
    var cat = h('select', { id: 'tx-cat-' + tx.id, 'class': cid === null ? 'pick' : '' });
    cat.appendChild(opt('', auto ? 'Automatic (' + auto + ')' : 'Pick a category', tx.category_id === null));
    S.categories.forEach(function (c) { cat.appendChild(opt(c.id, c.name, tx.category_id === c.id)); });
    cat.addEventListener('change', function () { upd({ category_id: cat.value ? +cat.value : null }); });
    var date = h('input', { type: 'date', id: 'tx-date-' + tx.id, value: tx.date });
    date.addEventListener('change', function () { if (date.value) upd({ date: date.value }); });
    var rm = h('button', { 'class': 'btn ghost small danger', type: 'button', text: 'Remove purchase' });
    rm.addEventListener('click', function () {
      if (!sure(tx.description + ' on ' + usDate(tx.date))) return;
      delete OPEN_TX[tx.id];
      (tx._parts || [tx]).reduce(function (pr, p) { return pr.then(function () { return api('DELETE', '/api/transactions/' + p.id); }); }, Promise.resolve())
        .then(load).catch(function (e) { showError(e); load(); });
    });
    var splitting = tx._parts || SPLITTING[tx.id];
    var splitBtn = splitting ? null : h('button', { 'class': 'btn ghost small', type: 'button', text: 'Split into categories', onclick: function () {
      SPLITTING[tx.id] = true; var li2 = $('tx-' + tx.id).parentNode; li2.replaceWith(txRow(tx, byDate)); } });
    li.appendChild(h('div', { 'class': 'tx-more', id: 'tx-more-' + tx.id }, [
      h('div', { 'class': 'fields' }, [
        labeled('tx-desc-' + tx.id, 'Store or note', textInput('tx-desc-' + tx.id, tx.description, function (v) { upd({ description: v }); }, { max: 120 })),
        splitting ? null : labeled('tx-amt-' + tx.id, tx.amount < 0 ? 'Amount (a refund)' : 'Amount', moneyInput('tx-amt-' + tx.id, tx.amount, function (n) { if (n) upd({ amount: n }); }, { min: -1e9 })),
        splitting ? null : h('div', {}, [h('label', { 'for': 'tx-cat-' + tx.id, text: 'Category' }), cat]),
        h('div', {}, [h('label', { 'for': 'tx-acct-' + tx.id, text: 'Paid with' }),
          selectInput('tx-acct-' + tx.id, acctItems(), tx.account_id, function (v) { upd({ account_id: +v }); }, 'Paid with')]),
        labeled('tx-date-' + tx.id, 'Date', date),
        h('div', {}, [h('label', { 'for': 'tx-bm-' + tx.id, text: 'Budget month' }),
          selectInput('tx-bm-' + tx.id, [[tx.date.slice(0, 7), monthName(tx.date.slice(0, 7)) + ' (its date)'],
            [shiftMonth(tx.date.slice(0, 7), 1), monthName(shiftMonth(tx.date.slice(0, 7), 1))]],
            tx.budget_month || tx.date.slice(0, 7), function (v) { upd({ budget_month: v === tx.date.slice(0, 7) ? null : v }); }, 'Budget month')])
      ]),
      splitting ? splitEditor(tx, byDate) : null,
      h('p', { 'class': 'hint', text: 'Changes save on their own.' }),
      h('div', { 'class': 'tx-actions' }, [splitBtn, rm])
    ]));
    return li;
  }

  /* Splitting one purchase across categories (a store run that's part groceries, part household).
     The first line takes whatever the others don't, until you change it yourself. */
  var SPLITTING = {};
  function splitEditor(tx, byDate) {
    var sign = tx.amount < 0 ? -1 : 1, total = Math.abs(tx.amount), n = 0, firstTouched = !!tx._parts;
    var start = tx._parts ? tx._parts.map(function (p) { return { cat: p.category_id, amt: Math.abs(p.amount) }; })
      : [{ cat: tx.category_id, amt: total }, { cat: null, amt: 0 }];
    var rows = h('div', { 'class': 'split-rows' }), left = h('p', { 'class': 'hint money split-left' });
    function cents(inp) { var v = inp.value.trim(); return v === '' ? 0 : toCents(v.replace(/[$,]/g, '')); }
    function amts() { return [].slice.call(rows.querySelectorAll('.split-amt')); }
    function update() {
      var a = amts();
      if (!firstTouched && a.length > 1) {
        var others = a.slice(1).reduce(function (x, i) { var c = cents(i); return x + (c > 0 ? c : 0); }, 0);
        a[0].value = toInput(Math.max(0, total - others));
      }
      var rest = total - a.reduce(function (x, i) { var c = cents(i); return x + (c > 0 ? c : 0); }, 0);
      left.textContent = rest > 0 ? money(rest) + ' still needs a category' : rest < 0 ? money(-rest) + ' more than the purchase' : 'Adds up to ' + money(total) + '.';
      left.classList.toggle('neg', rest !== 0);
    }
    function addRow(cat, amt) {
      var i = n++, id = 'sp-' + tx.id + '-' + i;
      var sel = selectInput(id + '-cat', [['', 'Pick a category']].concat(catItems()), cat === null || cat === undefined ? '' : cat, function () {}, 'Category for this part');
      var inp = h('input', { 'class': 'cell split-amt', type: 'text', id: id + '-amt', inputmode: 'decimal', value: amt ? toInput(amt) : '', placeholder: '0.00', 'aria-label': 'Amount for this part' });
      inp.addEventListener('input', function () { if (i === 0) firstTouched = true; update(); });
      var row = h('div', { 'class': 'split-row' }, [sel, inp, i === 0 ? h('span') : h('button', { 'class': 'split-x', type: 'button', 'aria-label': 'Remove this part', text: '\u00d7',
        onclick: function () { row.remove(); update(); } })]);
      rows.appendChild(row);
      return inp;
    }
    start.forEach(function (p) { addRow(p.cat, p.amt); });
    update();
    function send(parts, msg, undoParts) {
      api('POST', '/api/transactions/' + (tx.split_id || tx.id) + '/split', { parts: parts }).then(function () {
        delete SPLITTING[tx.id];
        return load().then(function () {
          toast(msg, 'Undo', function () { save('POST', '/api/transactions/' + (tx.split_id || tx.id) + '/split', { parts: undoParts }); });
        });
      }).catch(showError);
    }
    var before = (tx._parts || [tx]).map(function (p) { return { amount: p.amount, category_id: p.category_id }; });
    return h('div', { 'class': 'split' }, [
      h('div', { 'class': 'split-head' }, [h('strong', { text: 'Split ' + money(total) }), left]),
      rows,
      h('button', { 'class': 'linkbtn small', type: 'button', text: '+ Add a category', onclick: function () { addRow(null, 0).focus(); } }),
      h('div', { 'class': 'split-actions' }, [
        tx._parts ? h('button', { 'class': 'btn ghost small', type: 'button', text: 'Put back together', onclick: function () {
          send([{ amount: tx.amount, category_id: tx._parts[0].category_id }], tx.description + ' is one purchase again.', before);
        } }) : h('button', { 'class': 'btn ghost small', type: 'button', text: 'Cancel', onclick: function () {
          delete SPLITTING[tx.id]; $('tx-' + tx.id).parentNode.replaceWith(txRow(tx, byDate)); } }),
        h('button', { 'class': 'btn small', type: 'button', text: 'Save split', onclick: function () {
          var parts = [];
          [].forEach.call(rows.querySelectorAll('.split-row'), function (r) {
            var c = cents(r.querySelector('.split-amt')), v = r.querySelector('select').value;
            if (c > 0) parts.push({ amount: sign * c, category_id: v ? +v : null });
          });
          if (parts.reduce(function (a, p) { return a + p.amount; }, 0) !== tx.amount) return showError(new Error('The parts need to add up to ' + money(total) + '.'));
          if (parts.length < 2 && !tx._parts) return showError(new Error('Give at least two categories an amount.'));
          send(parts, parts.length > 1 ? 'Split ' + tx.description + ' into ' + parts.length + ' categories.' : tx.description + ' is one purchase again.', before);
        } })
      ])
    ]);
  }
  function setMsg(id, text, isErr) { var m = $(id); m.textContent = text; m.className = 'status' + (isErr ? ' err' : ''); }
  // The last card used is remembered on this device only, so the next entry is one less tap.
  var LAST_CARD = 'budget.lastCard';
  function remember(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked */ } }
  function recall(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  // Same matching as the server: substring, later rule wins. Only used to label the default option.
  function autoLabel() {
    var name = $('f-store').value.toLowerCase(), found = null;
    if (name) S.rules.forEach(function (r) { if (name.indexOf(r.pattern) > -1) found = r.category_id; });
    var first = $('f-cat').options[0];
    if (first) first.textContent = found !== null && S.catMap[found] ? 'Auto: ' + S.catMap[found].name : 'Automatic';
  }
  /* ---------- the add sheet (+ button) and a toast for what just happened ---------- */
  /* ---------- payday check-in ----------
     On a payday (or the first time the app opens after one), a sheet asks if the paycheck came
     in. Fixed pay is one tap; pay that changes asks what landed; hourly pay shows the hours
     estimate and lets you fix the hours right there. Needs attention and Setup open the same sheet. */
  var PAY = { queue: [], mode: {}, asked: false };
  function payKey(p) { return p.income_id + '|' + p.date; }
  function gotPay(p) {
    if ((S.overview.received || []).some(function (r) { return r.source === p.name && r.date === p.date; })) return true;
    var recent = p.date <= S.today && daysSince(p.date) <= 10;   // the server lists every unlogged payday of the last 10 days
    return recent && !(S.pay_due || []).some(function (x) { return payKey(x) === payKey(p); });
  }
  function snoozeKey(p) { return 'budget.payNotYet.' + payKey(p); }
  function snoozed(p) { try { return (localStorage.getItem(snoozeKey(p)) || '') > S.today; } catch (e) { return false; } }
  function daysSince(iso) { return Math.round((new Date(S.today + 'T12:00:00') - new Date(iso + 'T12:00:00')) / 864e5); }
  function maybeAskPayday() {
    if (PAY.asked || !S || month !== S.today.slice(0, 7) || SESSION.user.role === 'viewer' || $('appView').hidden || !$('guideView').hidden || $('addSheet').open) return;
    var due = (S.pay_due || []).filter(function (p) { return !snoozed(p); });
    if (!due.length) return;
    PAY.asked = true;   // once per visit; Needs attention keeps the rest
    openPaySheet(due);
  }
  function openPaySheet(list) {
    PAY.queue = list.map(payKey); PAY.mode = {}; PAY.last = null;
    renderPaySheet();
    var d = $('paySheet'); if (!d.open) d.showModal();
  }
  function closePaySheet() { var d = $('paySheet'); if (d.open) d.close(); }
  function renderPaySheet() {
    var root = $('payRoot'); clear(root);
    var pool = (S.pay_due || []).concat(S.paydays || []);   // recent unlogged paydays first, then this month's
    var items = PAY.queue.map(function (k) { return pool.filter(function (p) { return payKey(p) === k; })[0]; })
      .filter(function (p) { return p && !gotPay(p); });
    if (!items.length) return closePaySheet();
    // one payday at a time, like a short conversation
    $('h-pay').textContent = items.length > 1 ? 'Payday \u00b7 1 of ' + items.length : 'Payday';
    if (PAY.last) root.appendChild(h('div', { 'class': 'pay-done', role: 'status' }, [
      h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713' }), h('span', { 'class': 'money', text: PAY.last.text }),
      h('button', { 'class': 'pay-link inline', type: 'button', text: 'Undo', onclick: PAY.last.undo })]));
    var item = payItem(items[0], true);
    root.appendChild(item);
    if (PAY.shown !== payKey(items[0])) { PAY.shown = payKey(items[0]); item.classList.add('pay-in'); }
  }
  function payItem(p, first) {
    var inc = S.incomes.filter(function (i) { return i.id === p.income_id; })[0] || {};
    var k = payKey(p), hourly = inc.hourly_rate > 0, changes = !!inc.varies || hourly;
    var mode = PAY.mode[k] || (hourly && !p.estimate ? 'hours' : changes ? 'amount' : 'ask');
    var box = h('div', { 'class': 'pay-item' });
    box.appendChild(h('p', { 'class': 'pay-when', text: p.name + ' \u00b7 ' + dayLabel(p.date) }));
    function notYet() {
      try { var t = new Date(S.today + 'T12:00:00'); t.setDate(t.getDate() + 1); localStorage.setItem(snoozeKey(p), t.toISOString().slice(0, 10)); } catch (e) { /* storage blocked */ }
      PAY.queue = PAY.queue.filter(function (x) { return x !== k; }); renderPaySheet();
    }
    function log(amount, makeUsual) {
      api('POST', '/api/payday', { income_id: p.income_id, payday: p.date, amount: amount, make_usual: !!makeUsual }).then(function (r) {
        return load().then(function () {
          var sub = r.usual !== r.prev_amount ? (changes ? 'Your typical paycheck is now ' + money(r.usual) + '.' : 'Your usual paycheck is now ' + money(r.usual) + '.') : null;
          var undo = function () { PAY.last = null; if (PAY.queue.indexOf(k) < 0) PAY.queue.unshift(k); save('POST', '/api/payday/undo', r); };
          // more paydays waiting: confirm inside the sheet, where Undo can be reached
          if ($('paySheet').open) { PAY.last = { text: 'Logged ' + money(amount) + ' from ' + p.name + '.', undo: undo }; renderPaySheet(); }
          else toast('Logged ' + money(amount) + ' from ' + p.name + '.', 'Undo', undo, sub);
        });
      }).catch(showError);
    }
    var notYetBtn = h('button', { 'class': 'pay-link', type: 'button', text: 'Not yet', onclick: notYet });
    if (mode === 'ask') {   // fixed pay: one tap
      box.appendChild(h('p', { 'class': 'pay-q', text: 'Did your paycheck come in?' }));
      box.appendChild(h('p', { 'class': 'pay-big money', text: money(p.amount) }));
      box.appendChild(h('div', { 'class': 'pay-actions' }, [
        h('button', { 'class': 'btn pay-main', type: 'button', id: first ? 'payYes' : null, text: 'Yes, it came in', onclick: function () { log(p.amount, false); } }),
        h('button', { 'class': 'btn ghost pay-main', type: 'button', text: 'It was different', onclick: function () { PAY.mode[k] = 'different'; renderPaySheet(); var a = $('pay-amt-' + p.date); if (a) a.focus(); } }),
        notYetBtn]));
      return box;
    }
    if (mode === 'hours') {   // hourly with no hours yet: work it out first
      box.appendChild(h('p', { 'class': 'pay-q', text: 'Add the hours you worked' }));
      box.appendChild(h('p', { 'class': 'pay-sub', text: 'The app works out about what you should take home.' }));
      box.appendChild(workItOut(inc, p));
      box.appendChild(h('div', { 'class': 'pay-actions' }, [
        h('button', { 'class': 'pay-link', type: 'button', text: 'Skip, I know the amount', onclick: function () { PAY.mode[k] = 'amount'; renderPaySheet(); } }), notYetBtn]));
      return box;
    }
    // what came in: pay that changes, or fixed pay that was different this time
    var amt = h('input', { 'class': 'pay-input money', type: 'text', id: 'pay-amt-' + p.date, inputmode: 'decimal', value: toInput(p.amount), 'aria-label': 'Take-home pay' });
    var usual = mode === 'different' ? checkInput('pay-usual-' + p.date, false, function () {}, 'Make this my usual paycheck') : null;
    var go = h('button', { 'class': 'btn pay-main', type: 'button', text: 'Log ' + money(p.amount) });
    amt.addEventListener('input', function () { var n = toCents(amt.value.replace(/[$,]/g, '')); go.textContent = isFinite(n) && n > 0 ? 'Log ' + money(n) : 'Log paycheck'; });
    go.addEventListener('click', function () {
      var n = toCents(amt.value.replace(/[$,]/g, ''));
      if (!isFinite(n) || n <= 0) return showError(new Error('Type what landed in your account.'));
      log(n, usual && usual.checked);
    });
    box.appendChild(h('p', { 'class': 'pay-q', text: mode === 'different' ? 'What came in instead?' : 'What did you take home?' }));
    box.appendChild(h('label', { 'class': 'sr-only', 'for': 'pay-amt-' + p.date, text: 'Take-home pay' }));
    box.appendChild(amt);
    if (hourly && p.estimate) box.appendChild(h('p', { 'class': 'pay-sub money' }, [hoursText(p.estimate.hours) + ', about ' + money(p.estimate.net) + '. ',
      h('button', { 'class': 'pay-link inline', type: 'button', text: 'Change hours', onclick: function () { PAY.mode[k] = 'hours'; renderPaySheet(); } })]));
    else if (changes) box.appendChild(h('p', { 'class': 'pay-sub', text: 'Your typical paycheck follows your last 3 checks, so plans stay close to what you really make.' }));
    if (usual) box.appendChild(h('label', { 'class': 'check pay-check' }, [usual, ' Make this my usual paycheck']));
    box.appendChild(h('div', { 'class': 'pay-actions' }, [go, notYetBtn]));
    return box;
  }

  function openAdd() {
    var d = $('addSheet');
    setMsg('addMsg', '', false);
    savingsHint(); nextLabel();
    if (!d.open) d.showModal();   // the amount field has autofocus, so the phone keyboard opens with it
  }
  function nextLabel() {
    var d = $('f-date').value;
    $('f-next-label').textContent = 'Count it in ' + (d ? monthName(shiftMonth(d.slice(0, 7), 1)) : 'next month') + '\u2019s budget instead';
  }
  function savingsAccounts() { return S.accounts.filter(function (a) { return a.kind === 'emergency' || a.kind === 'hysa'; }); }
  function savingsHint() {
    var a = S && S.acctMap[$('f-card').value], hint = $('f-card-hint'), pot = a && (a.kind === 'emergency' || a.kind === 'hysa');
    hint.hidden = !pot;
    if (pot) hint.textContent = 'Comes out of ' + a.name + ' (' + money(a.balance) + ' now) and doesn\u2019t count against this month\u2019s budget.';
  }
  function closeAdd() { var d = $('addSheet'); if (d.open) d.close(); }
  var toastTimer = null;
  function toast(text, actionLabel, action, sub) {
    var t = $('toast'); clear(t);
    var ico = t.appendChild(s('svg', { viewBox: '0 0 24 24', 'class': 'toast-ico', 'aria-hidden': 'true' }));
    ico.appendChild(s('path', { d: 'm6 12.5 4 4 8-9' }));
    t.appendChild(h('span', { 'class': 'toast-txt money' }, [text].concat(sub ? [h('small', { text: sub })] : [])));
    if (action) t.appendChild(h('button', { 'class': 'toast-btn', type: 'button', text: actionLabel, onclick: function () { t.hidden = true; action(); } }));
    t.appendChild(h('button', { 'class': 'toast-x', type: 'button', 'aria-label': 'Dismiss', text: '\u00d7', onclick: function () { t.hidden = true; clearTimeout(toastTimer); } }));
    t.appendChild(h('span', { 'class': 'toast-time', 'aria-hidden': 'true' }));   // shrinks as the time runs out
    t.hidden = false; t.classList.remove('show'); void t.offsetWidth; t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 6000);
  }
  // The sheet adds a purchase, a refund, or income (a job payment, a bonus, side money).
  var ADD_MODE = 'spent';
  function isRefund() { return ADD_MODE === 'refund'; }
  function setMode(m) {
    ADD_MODE = m;
    ['spent', 'refund', 'income'].forEach(function (k) { $('f-' + k).setAttribute('aria-pressed', k === m ? 'true' : 'false'); });
    var inc = m === 'income';
    $('h-add').textContent = inc ? 'Add income' : 'Add a purchase';
    $('f-store-label').textContent = inc ? 'From (a job, a client, a bonus)' : 'Store or note';
    $('f-submit').textContent = inc ? 'Add income' : m === 'refund' ? 'Add refund' : 'Add purchase';
    [].forEach.call(document.querySelectorAll('#addSheet .q-cat, #addSheet .q-card, #addSheet .q-next'), function (el) { el.hidden = inc; });
    if (inc) $('f-card-hint').hidden = true; else savingsHint();
  }
  function setRefund(on) { setMode(on ? 'refund' : 'spent'); }
  function addIncome(amt, source, date) {
    api('POST', '/api/income_log', { date: date, amount: Math.abs(amt), source: source }).then(function (r) {
      $('f-store').value = ''; $('f-amount').value = ''; setMode('spent'); setMsg('addMsg', '', false);
      closeAdd();
      return load().then(function () {
        toast('Added ' + money(Math.abs(amt)) + ' income from ' + source + '.', 'Undo', function () {
          api('DELETE', '/api/income_log/' + r.id).then(load).then(function () { toast('Removed that income.'); }).catch(showError);
        });
      });
    }).catch(function (err) { setMsg('addMsg', plain(err), true); });
  }
  function addPurchase(e) {
    e.preventDefault();
    var date = $('f-date').value, store = $('f-store').value.trim();
    var amt = toCents($('f-amount').value.replace(/[$,\s]/g, ''));
    var acct = +$('f-card').value, cat = $('f-cat').value;
    if (!isFinite(amt) || amt === 0) { $('f-amount').focus(); return setMsg('addMsg', 'Type an amount.', true); }
    if (!store) { $('f-store').focus(); return setMsg('addMsg', 'Type a store or note.', true); }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return setMsg('addMsg', 'Pick a date.', true);
    if (ADD_MODE === 'income') return addIncome(amt, store, date);
    if (isRefund()) amt = -Math.abs(amt);
    var bm = $('f-next').checked ? shiftMonth(date.slice(0, 7), 1) : null;
    api('POST', '/api/transactions', { date: date, description: store, amount: amt, account_id: acct, category_id: cat ? +cat : null, budget_month: bm })
      .then(function (r) {
        remember(LAST_CARD, String(acct));
        $('f-store').value = ''; $('f-amount').value = ''; $('f-cat').value = ''; $('f-next').checked = false; setRefund(false); setMsg('addMsg', '', false);
        closeAdd();
        var counts = bm || date.slice(0, 7), other = counts !== month ? ', counted in ' + monthName(counts) : '';
        var said = 'Added ' + store + ', ' + (amt < 0 ? 'refund of ' + money(-amt) : money(amt)) + other + '.';
        return load().then(function () {
          toast(said, 'Undo', function () {
            api('DELETE', '/api/transactions/' + r.id).then(function () { return load(); })
              .then(function () { toast('Removed ' + store + '.'); }).catch(showError);
          });
        });
      })
      .catch(function (err) { setMsg('addMsg', plain(err), true); });
  }
  function csvCell(v) {
    var str = String(v);
    if (/^[=+\-@\t\r]/.test(str)) str = "'" + str;      // block spreadsheet formula injection
    if (/[",\n\r]/.test(str)) str = '"' + str.replace(/"/g, '""') + '"';
    return str;
  }
  function exportCsv() {
    var lines = ['Date,Store or note,Amount,Paid with,Category'];
    sorted(S.transactions, 'date-asc').forEach(function (tx) {
      lines.push([csvCell(tx.date), csvCell(tx.description), (tx.amount / 100).toFixed(2),
        csvCell((S.acctMap[tx.account_id] || {}).name || ''), csvCell(catName(txCat(tx)) || 'Pick a category')].join(','));
    });
    var blob = new Blob([lines.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = 'purchases-' + month + '.csv';
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  /* ---------- editable fields ---------- */
  // Each field saves on change, then the page reloads from the server. Stable ids let
  // render() put focus back where it was.
  function moneyInput(id, cents, onSet, o) {
    o = o || {};
    var input = h('input', { 'class': 'cell' + (o.cls ? ' ' + o.cls : ''), id: id, type: 'text', inputmode: 'decimal', autocomplete: 'off', value: toInput(cents), 'aria-label': o.aria });
    input.addEventListener('change', function () {
      var raw = input.value.trim();
      if (raw === '') { if (o.nullable) onSet(null); else input.value = toInput(cents); return; }
      var n = toCents(raw), lo = o.min === undefined ? 0 : o.min;
      if (!isFinite(n) || n < lo || n > 1e9) { input.value = toInput(cents); return; }
      onSet(n);
    });
    return input;
  }
  function textInput(id, value, onSet, o) {
    o = o || {};
    var input = h('input', { type: 'text', id: id, maxlength: String(o.max || 60), autocomplete: 'off', value: value, 'aria-label': o.aria });
    input.addEventListener('change', function () {
      var v = input.value.trim();
      if (!v) { input.value = value; return; }
      onSet(v);
    });
    return input;
  }
  function dayInput(id, value, onSet, aria) {
    var input = h('input', { type: 'number', id: id, min: '1', max: '31', step: '1', 'class': 'w-day', value: value, 'aria-label': aria });
    input.addEventListener('change', function () {
      var n = parseInt(input.value, 10);
      if (!(n >= 1 && n <= 31)) { input.value = value; return; }
      onSet(n);
    });
    return input;
  }
  function selectInput(id, items, value, onSet, aria) {
    var sel = h('select', { id: id, 'aria-label': aria });
    items.forEach(function (it) { sel.appendChild(opt(it[0], it[1], String(it[0]) === String(value))); });
    sel.addEventListener('change', function () { onSet(sel.value); });
    return sel;
  }
  function checkInput(id, checked, onSet, aria) {
    var c = h('input', { type: 'checkbox', id: id, checked: checked, 'aria-label': aria });
    c.addEventListener('change', function () { onSet(c.checked); });
    return c;
  }
  function labeled(id, label, input, hint) {
    var wrap = h('div', {}, [INFO[label] ? h('div', { 'class': 'label-row' }, [h('label', { 'for': id, text: label }), infoBtn(label)]) : h('label', { 'for': id, text: label }), input]);
    if (hint) wrap.appendChild(h('p', { 'class': 'hint', text: hint }));
    return wrap;
  }
  function rmButton(label, path) {
    return h('button', { 'class': 'rm', type: 'button', text: 'Remove', 'aria-label': 'Remove ' + label, onclick: function () { if (sure(label)) save('DELETE', path); } });
  }
  // Removing can't be undone, so always ask first.
  function sure(what) { return window.confirm('Remove ' + what + '? This can\u2019t be undone.'); }
  function acctItems() { return S.accounts.map(function (a) { return [a.id, a.name]; }); }
  function catItems() { return S.categories.map(function (c) { return [c.id, c.name]; }); }
  /* An editable list for income, goals, debts and assets. cols: [key, label, type, extra]
     with type money, text, day, select (extra = items), date, month or pct (hundredths). */
  function planTable(kind, rows, cols, blank, addLabel) {
    function field(id, col, value, onSet) {
      var t = col[2];
      if (t === 'money') return moneyInput(id, value, onSet, { aria: col[1], cls: 'w-amt' });
      if (t === 'day') return dayInput(id, value || 1, onSet, col[1]);
      if (t === 'select') return selectInput(id, col[3], value, onSet, col[1]);
      if (t === 'date' || t === 'month') {
        var inp = h('input', { type: t, id: id, value: value || '', 'aria-label': col[1], placeholder: t === 'month' ? '2027-06' : '' });
        inp.addEventListener('change', function () { onSet(inp.value || null); });
        return inp;
      }
      if (t === 'check') return checkInput(id, !!value, onSet, col[1]);
      if (t === 'payday') {   // weekday, and which of the next two it falls on (for every other week)
        var dow = value ? new Date(value + 'T12:00:00').getDay() : 5;
        var days = [1, 2, 3, 4, 5, 6, 0].map(function (d) { return [d, DOW[d]]; });
        var wk = selectInput(id + '-week', weekChoices(dow), anchorChoice(value, dow), function (v) { onSet(v); }, 'Next payday');
        var ds = selectInput(id + '-dow', days, dow, function (v) {
          clear(wk); weekChoices(+v).forEach(function (c) { wk.appendChild(opt(c[0], c[1])); });
          onSet(wk.value);
        }, 'Payday');
        return h('div', { 'class': 'payday-pick' }, [ds, wk]);
      }
      if (t === 'pct') {
        var p = h('input', { 'class': 'cell w-day', type: 'text', id: id, inputmode: 'decimal', 'data-plain': true, value: value ? (value / 100).toFixed(2) : '', 'aria-label': col[1] });
        p.addEventListener('change', function () { var n = Math.round(parseFloat(p.value) * 100); onSet(isFinite(n) && n >= 0 ? n : 0); });
        return p;
      }
      return textInput(id, value, onSet, { aria: col[1] });
    }
    var body = h('tbody');
    rows.forEach(function (r) {
      body.appendChild(h('tr', {}, cols.map(function (col) {
        return h('td', { 'data-label': col[1] }, [field(kind + '-' + col[0] + '-' + r.id, col, r[col[0]], function (v) { var c = {}; c[col[0]] = v; put(kind, r, c); })]);
      }).concat([h('td', {}, [rmButton(r.name, '/api/' + kind + '/' + r.id)])])));
    });
    var fresh = {}; Object.keys(blank).forEach(function (k) { fresh[k] = blank[k]; });
    body.appendChild(h('tr', { 'class': 'addrow' }, cols.map(function (col) {
      return h('td', { 'data-label': col[1] }, [field(kind + '-new-' + col[0], col, col[0] === 'name' ? '' : fresh[col[0]], function (v) { fresh[col[0]] = v; })]);
    }).concat([h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', text: addLabel || 'Add', onclick: function () {
      fresh.name = ($(kind + '-new-name').value || '').trim();
      if (!fresh.name) return showError(new Error('Give it a name first.'));
      save('POST', '/api/' + kind, fresh);
    } })])])));
    return h('table', { 'class': 'tbl num' }, [h('thead', {}, [h('tr', {}, cols.map(function (c) { return h('th', { text: c[1] }); })
      .concat([h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])]))]), body]);
  }
  /* Paydays by weekday: "every other Friday" is a weekday plus which of the next two it falls on. */
  var DOW = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  function isoDate(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function nextDow(dow, weeksAhead) {   // the next date on that weekday (today counts), plus whole weeks
    var d = new Date(S.today + 'T12:00:00'), add = (dow - d.getDay() + 7) % 7 + 7 * (weeksAhead || 0);
    d.setDate(d.getDate() + add); return isoDate(d);
  }
  function weekChoices(dow) {
    var a = nextDow(dow, 0), b = nextDow(dow, 1);
    return [[a, (a === S.today ? 'Today' : 'This ' + DOW[dow]) + ' (' + shortDate(a) + ')'], [b, 'The one after (' + shortDate(b) + ')']];
  }
  function anchorChoice(anchor, dow) {   // which of the next two weekday dates an existing payday lines up with
    var a = nextDow(dow, 0);
    if (!anchor) return a;
    var diff = Math.round((new Date(a + 'T12:00:00') - new Date(anchor + 'T12:00:00')) / 864e5);
    return ((diff % 14) + 14) % 14 === 0 ? a : nextDow(dow, 1);
  }
  var SCHEDULES = [['semimonthly', 'Twice a month'], ['biweekly', 'Every other week (bi-weekly)'], ['weekly', 'Every week'], ['monthly', 'Once a month'], ['irregular', 'By the job (irregular)']];
  var PER_MONTH = { monthly: 1, semimonthly: 2, biweekly: 26 / 12, weekly: 52 / 12, irregular: 1 };
  function scheduleText(i) {
    if (i.schedule === 'irregular') return 'by the job, a slow month';
    var day = i.anchor ? DOW[new Date(i.anchor + 'T12:00:00').getDay()] : '';
    if ((i.schedule === 'biweekly' || i.schedule === 'weekly') && day) return (i.schedule === 'biweekly' ? 'every other ' : 'every ') + day + (i.varies ? ', about' : '');
    return i.schedule === 'monthly' ? 'on the ' + ordinal(i.day1) : i.schedule === 'semimonthly' ? 'on the ' + ordinal(i.day1) + ' and ' + ordinal(i.day2 || 15)
      : (i.schedule === 'biweekly' ? 'every other week' : 'every week') + (i.anchor ? ' from ' + shortDate(i.anchor) : '');
  }

  function put(kind, row, changes) {
    var b = {};
    Object.keys(row).forEach(function (k) { if (k !== 'id' && k !== 'position') b[k] = row[k]; });
    Object.keys(changes).forEach(function (k) { b[k] = changes[k]; });
    return save('PUT', '/api/' + kind + '/' + row.id, b);
  }

  /* ---------- bills ---------- */
  function renderBills(t) {
    var editing = !!EDITING.bills, status = byId(t.bills), slot = $('billsEditSlot');
    clear(slot); slot.appendChild(editButton('bills', 'bills'));
    $('billsLede').textContent = editing
      ? 'Drag to reorder. Update an amount when the bill comes in. If a bill payment also shows up in Purchases, give it the Not spending category so it isn’t counted twice.'
      : 'Tap the circle when you pay a bill. If you don’t, it counts as paid once its due date passes, which suits autopay.';
    $('billsView').hidden = editing; $('billsEditBox').hidden = !editing;
    $('billsTotal').textContent = money(t.bills_total);
    $('billsPaid').textContent = money(t.bills_paid) + ' (' + t.bills_paid_count + ' of ' + S.bills.length + ')';

    // simple view
    var list = $('billsView'); clear(list);
    if (!S.bills.length) list.appendChild(h('li', { 'class': 'empty', text: 'No bills yet. Press Edit to add one.' }));
    S.bills.forEach(function (b) {
      var st = status[b.id], when = monthName(month, 'short') + ' ' + st.due, note;
      if (st.paid) note = st.marked ? 'Paid' : 'Paid (due date passed)';
      else if (st.marked) note = 'Not paid yet';
      else if (t.day === 0) note = 'Due ' + when;
      else { var n = st.due - t.day; note = n === 0 ? 'Due today' : 'Due in ' + n + (n === 1 ? ' day' : ' days'); }
      var tick = h('button', { 'class': 'paidbtn' + (st.paid ? ' on' : ''), type: 'button', 'aria-pressed': st.paid ? 'true' : 'false',
        'aria-label': (st.paid ? 'Mark ' + b.name + ' not paid' : 'Mark ' + b.name + ' paid'), id: 'paid-' + b.id });
      tick.appendChild(checkIcon());
      tick.addEventListener('click', function () {
        tick.classList.toggle('on', !st.paid); tick.setAttribute('aria-pressed', st.paid ? 'false' : 'true');   // show it now
        tick.classList.remove('pop'); void tick.offsetWidth; tick.classList.add('pop');
        api('PUT', '/api/bills/' + b.id + '/paid', { month: month, paid: !st.paid }).then(load)
          .then(function () { if ($('paid-' + b.id)) $('paid-' + b.id).focus(); }).catch(showError);
      });
      var auto = st.marked ? h('button', { 'class': 'linkbtn small', type: 'button', text: 'Use due date', onclick: function () {
        api('PUT', '/api/bills/' + b.id + '/paid', { month: month, paid: null }).then(load).catch(showError);
      } }) : null;
      var acct = (S.acctMap[b.account_id] || {}).name || '';
      list.appendChild(h('li', { 'class': 'bill' + (st.paid ? ' is-paid' : '') + (!st.paid && st.marked ? ' is-late' : '') }, [
        tick,
        h('div', { 'class': 'bill-main' }, [h('span', { 'class': 'bill-name', text: b.name }),
          h('span', { 'class': 'bill-sub' }, [when + ' · ' + acct + ' · ' + note, auto ? ' · ' : null, auto])]),
        h('span', { 'class': 'bill-amt', text: money(b.amount) })
      ]));
    });

    // edit mode: the full table, with grips to reorder
    var body = $('billsBody'); clear(body);
    if (!editing) return;
    S.bills.forEach(function (b) {
      body.appendChild(h('tr', { 'data-id': b.id }, [
        grip('bills', b.id, b.name),
        h('td', { 'data-label': 'Bill' }, [textInput('bill-name-' + b.id, b.name, function (v) { put('bills', b, { name: v }); }, { aria: 'Bill name' })]),
        h('td', { 'data-label': 'Amount' }, [moneyInput('bill-amt-' + b.id, b.amount, function (n) { put('bills', b, { amount: n }); }, { aria: b.name + ' amount', cls: 'w-amt' })]),
        h('td', { 'data-label': 'Due day' }, [dayInput('bill-due-' + b.id, b.due_day, function (n) { put('bills', b, { due_day: n }); }, b.name + ' due day')]),
        h('td', { 'data-label': 'Paid with' }, [selectInput('bill-acct-' + b.id, acctItems(), b.account_id, function (v) { put('bills', b, { account_id: +v }); }, b.name + ' paid with')]),
        h('td', {}, [rmButton(b.name, '/api/bills/' + b.id)])
      ]));
    });
    var nm = h('input', { type: 'text', id: 'bill-new-name', maxlength: '60', placeholder: 'New bill', 'aria-label': 'New bill name' });
    var amt = h('input', { 'class': 'cell w-amt', type: 'text', id: 'bill-new-amt', inputmode: 'decimal', 'aria-label': 'New bill amount' });
    var due = h('input', { type: 'number', id: 'bill-new-due', min: '1', max: '31', 'class': 'w-day', 'aria-label': 'New bill due day' });
    var acct = selectInput('bill-new-acct', acctItems(), '', function () {}, 'New bill paid with');
    var add = h('button', { 'class': 'btn ghost', type: 'button', id: 'bill-new-add', text: 'Add bill' });
    add.addEventListener('click', function () {
      var a = toCents(amt.value), d = parseInt(due.value, 10);
      if (!nm.value.trim() || !isFinite(a) || a < 0 || !(d >= 1 && d <= 31)) return showError(new Error('A new bill needs a name, an amount and a due day from 1 to 31.'));
      save('POST', '/api/bills', { name: nm.value.trim(), amount: a, due_day: d, account_id: +acct.value });
    });
    body.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}), h('td', { 'data-label': 'Bill' }, [nm]), h('td', { 'data-label': 'Amount' }, [amt]),
      h('td', { 'data-label': 'Due day' }, [due]), h('td', { 'data-label': 'Paid with' }, [acct]), h('td', {}, [add])]));
  }
  /* ---------- reports ---------- */
  var REPORT = null, REPORT_KEY = '';
  function renderReports() {
    var span = $('repSpan').value, key = month + '|' + span;
    if (REPORT && REPORT_KEY === key) return drawReports(REPORT);
    $('repCap').textContent = 'Loading…';
    api('GET', '/api/reports?month=' + month + '&span=' + span).then(function (r) {
      REPORT = r; REPORT_KEY = key; drawReports(r);
    }).catch(showError);
  }
  function avg(list) { return list.length ? Math.round(list.reduce(function (a, b) { return a + b; }, 0) / list.length) : 0; }
  // Short money for crowded charts: $1.2K instead of $1,205.00
  function shortMoney(cents) {
    var o = { style: 'currency', currency: S.settings.currency || 'USD', maximumFractionDigits: Math.abs(cents) < 100000 ? 0 : 1 };
    if (Math.abs(cents) >= 100000) o.notation = 'compact';   // $1.2K from a thousand up; whole dollars below
    try { return new Intl.NumberFormat(undefined, o).format(cents / 100); }
    catch (e) { return money(cents); }
  }
  function pct(a, b) { return b ? Math.round(a / b * 100) : 0; }
  var REP_SEL = null;   // month picked on the chart

  function drawReports(r) {
    var ms = r.months, cur = ms[ms.length - 1], prev = ms.length > 1 ? ms[ms.length - 2] : null;
    var full = ms.filter(function (m) { return !m.partial && m.purchases > 0; });
    var average = avg((full.length ? full : ms).map(function (m) { return m.spent; }));
    var top = ms.reduce(function (a, m) { return m.spent > a.spent ? m : a; }, ms[0]);
    var total = ms.reduce(function (a, m) { return a + m.spent; }, 0);
    if (!REP_SEL || !ms.some(function (m) { return m.month === REP_SEL; })) REP_SEL = cur.month;

    var stats = $('repStats'); clear(stats);
    [['Average a month', money(average)], [monthName(cur.month) + (cur.partial ? ' so far' : ''), money(cur.spent)],
     ['Highest', monthName(top.month, 'short') + ', ' + money(top.spent)], ['Total, ' + ms.length + ' months', money(total)]].forEach(function (x) {
      stats.appendChild(h('div', { 'class': 'stat' }, [h('span', { 'class': 'stat-label', text: x[0] }), h('span', { 'class': 'stat-value', text: x[1] })]));
    });

    drawChart12(ms);
    drawDetail(ms);
    drawInsights(r, ms, cur, prev, full);
    drawWhere(r.detail, cur);
    drawSuggestions(r, full);
    drawCategoryTrends(r, ms, full);
  }

  var REP_MODE = 'total';   // or 'card': each month's bar split by card
  function repAccounts() {   // accounts that have spending in this range, in Setup order
    var seen = {};
    REPORT.months.forEach(function (m) { Object.keys(m.by_account || {}).forEach(function (k) { if (m.by_account[k]) seen[k] = true; }); });
    return REPORT.accounts.filter(function (a) { return seen[a.id]; });
  }
  function drawChart12(ms) {
    var n = ms.length, compact = n > 6 || window.innerWidth <= 680, byCard = REP_MODE === 'card';
    var accts = byCard ? repAccounts() : [], colors = byCard ? cardColors(REPORT.accounts) : {};
    var W = 640, H = 260, L = 6, R = 74, T = 40, B = 28;   // the right edge holds the budget tag, clear of every bar
    var bud = ms[ms.length - 1].budget;
    var maxV = Math.max.apply(null, ms.map(function (m) { return m.spent; }).concat([bud, 1]));
    var slot = (W - L - R) / n, bw = Math.min(54, slot * 0.64);
    function y(v) { return T + (1 - Math.max(v, 0) / maxV) * (H - T - B); }
    var svg = s('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'group', 'class': 'rep-svg', 'aria-label': 'Spending by month. Use the arrow keys to move between months.' });
    svg.appendChild(s('line', { x1: L, x2: W - R + 8, y1: H - B, y2: H - B, 'class': 'ch-axis' }));
    ms.forEach(function (m, i) {
      var x = L + slot * i + (slot - bw) / 2, cx = x + bw / 2, over = bud > 0 && m.spent > bud, sel = m.month === REP_SEL;
      var g = s('g', { 'class': 'rep-col' + (sel ? ' sel' : ''), tabindex: sel ? '0' : '-1', role: 'button', 'data-month': m.month,
        'aria-pressed': sel ? 'true' : 'false',
        'aria-label': monthName(m.month) + ', ' + money(m.spent) + (over ? ', ' + money(m.spent - bud) + ' over budget' : '') });
      g.appendChild(s('rect', { x: (L + slot * i).toFixed(1), y: 0, width: slot.toFixed(1), height: H, 'class': 'rep-hit' }));   // easy to tap
      var base = Math.min(m.spent, bud || m.spent), yb = y(base), yt = y(m.spent);
      if (byCard) {   // one stacked piece per card, bottom up, in each card's color
        var top = H - B;
        accts.forEach(function (a, k) {
          var v = (m.by_account || {})[a.id] || 0; if (v <= 0) return;
          var hgt = v / maxV * (H - T - B), piece = s('rect', { x: x.toFixed(1), y: (top - hgt).toFixed(1), width: bw.toFixed(1), height: Math.max(1, hgt).toFixed(1),
            'class': 'rep-bar rep-piece' + (m.partial ? ' partial' : '') });
          piece.style.fill = colors[a.id]; piece.style.animationDelay = (i * 25 + k * 40) + 'ms';
          piece.appendChild(s('title', {}, a.name + ': ' + money(v)));
          g.appendChild(piece); top -= hgt;
        });
        over = false;
      } else {
      var bar = s('rect', { x: x.toFixed(1), y: yb.toFixed(1), width: bw.toFixed(1), height: Math.max(0, H - B - yb).toFixed(1), rx: 5,
        'class': 'rep-bar' + (m.partial ? ' partial' : '') });
      bar.style.animationDelay = (i * 25) + 'ms';
      g.appendChild(bar);
      }
      if (over) {   // the part above the budget, in red, stacked on top
        var ob = s('rect', { x: x.toFixed(1), y: yt.toFixed(1), width: bw.toFixed(1), height: Math.max(2, yb - yt).toFixed(1), rx: 5, 'class': 'rep-bar over' + (m.partial ? ' partial' : '') });
        ob.style.animationDelay = (i * 25 + 120) + 'ms';
        g.appendChild(ob);
        g.appendChild(s('text', { x: cx.toFixed(1), y: (yt - 20).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-over money' }, '+' + (compact ? shortMoney(m.spent - bud) : money(m.spent - bud))));
      }
      if (m.spent) g.appendChild(s('text', { x: cx.toFixed(1), y: (yt - 6).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-val money' }, compact ? shortMoney(m.spent) : money(m.spent)));
      g.appendChild(s('text', { x: cx.toFixed(1), y: H - 9, 'text-anchor': 'middle', 'class': 'ch-txt' + (sel ? ' rep-now' : '') }, monthName(m.month, 'short')));
      svg.appendChild(g);
    });
    if (bud) {
      var yl = y(bud);
      svg.appendChild(s('line', { x1: L, x2: W - R + 4, y1: yl.toFixed(1), y2: yl.toFixed(1), 'class': 'rep-budget' }));
      var tag = s('g', { 'class': 'rep-tag' });
      tag.appendChild(s('rect', { x: W - R + 6, y: (yl - 17).toFixed(1), width: R - 6, height: 34, rx: 8 }));
      tag.appendChild(s('text', { x: W - R / 2 + 3, y: (yl - 3).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-tag-l' }, 'Budget'));
      tag.appendChild(s('text', { x: W - R / 2 + 3, y: (yl + 11).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-tag-v money' }, shortMoney(bud)));
      svg.appendChild(tag);
    }
    function pick(mo, focus) { REP_SEL = mo; drawChart12(ms); drawDetail(ms); if (focus) { var el = $('repChart').querySelector('[data-month="' + mo + '"]'); if (el) el.focus(); } }
    svg.addEventListener('click', function (e) { var g = e.target.closest('.rep-col'); if (g) pick(g.getAttribute('data-month'), false); });
    svg.addEventListener('keydown', function (e) {
      var i = ms.map(function (m) { return m.month; }).indexOf(REP_SEL);
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); pick(ms[Math.max(0, Math.min(n - 1, i + (e.key === 'ArrowRight' ? 1 : -1)))].month, true); }
    });
    var box = $('repChart'); clear(box); box.appendChild(svg);
    $('repCap').textContent = byCard
      ? 'Each color is a card or account. Tap a bar to see that month. You can change card colors in Setup.'
      : 'Tap a bar to see that month. Red shows what went over budget' + (ms[ms.length - 1].partial ? ', and the lighter bar is the month so far' : '') + '. The budget line uses your limits today.';
    if (byCard) {   // which color is which card, with each card's total for the range
      var leg = h('ul', { 'class': 'rep-legend num' });
      accts.forEach(function (a) {
        var tot = ms.reduce(function (t, m) { return t + ((m.by_account || {})[a.id] || 0); }, 0), sw = h('span', { 'class': 'sw' }); sw.style.background = colors[a.id];
        leg.appendChild(h('li', {}, [sw, h('span', { text: a.name }), h('span', { 'class': 'hint money', text: money(tot) })]));
      });
      if (!accts.length) leg.appendChild(h('li', { 'class': 'hint', text: 'No spending in these months.' }));
      box.appendChild(leg);
    }
  }

  function drawDetail(ms) {
    var m = ms.filter(function (x) { return x.month === REP_SEL; })[0], box = $('repDetail'); clear(box);
    if (!m) return;
    var bits = [money(m.spent) + ' spent' + (m.partial ? ' so far' : '')];
    if (m.budget) bits.push(m.spent > m.budget ? h('span', { 'class': 'neg', text: money(m.spent - m.budget) + ' over budget' }) : money(m.budget - m.spent) + ' under budget');
    bits.push(m.purchases + (m.purchases === 1 ? ' purchase' : ' purchases'));
    if (REP_MODE === 'card') repAccounts().forEach(function (a) { var v = (m.by_account || {})[a.id]; if (v) bits.push(a.name + ' ' + money(v)); });
    if (m.take_home) bits.push('kept ' + pct(m.take_home - m.spent, m.take_home) + '% of pay after spending');
    var line = h('p', { 'class': 'money' }, [h('strong', { text: monthName(m.month) + ' ' + m.month.slice(0, 4) + ': ' })]);
    bits.forEach(function (b, i) { if (i) line.appendChild(document.createTextNode(' · ')); line.appendChild(typeof b === 'string' ? document.createTextNode(b) : b); });
    box.appendChild(line);
  }

  function drawInsights(r, ms, cur, prev, full) {
    var notes = [], d = r.detail, prevName = prev ? monthName(prev.month) : '';
    function add(kind, text, weight) { notes.push({ k: kind, t: text, w: weight }); }
    // pace: compare with the same day last month, which is fairer while the month is still going
    if (cur.partial && prev && cur.month === S.today.slice(0, 7) && d.day > 2) {
      var diff = d.to_day - d.last_to_day, dim = new Date(+cur.month.slice(0, 4), +cur.month.slice(5, 7), 0).getDate();
      if (d.last_to_day || d.to_day) add(diff > 0 ? 'up' : 'down', 'By the ' + ordinal(d.day) + ' you’ve spent ' + money(d.to_day) + ', ' +
        money(Math.abs(diff)) + (diff > 0 ? ' more' : ' less') + ' than by the same day in ' + prevName + '.', 10);
      var pace = Math.round(d.to_day / d.day * dim);
      if (cur.budget && d.to_day) add(pace > cur.budget ? 'up' : 'down', 'At this pace you’ll spend about ' + money(pace) + ' this month, ' +
        (pace > cur.budget ? money(pace - cur.budget) + ' over' : money(cur.budget - pace) + ' under') + ' your budget.', 9);
    } else if (prev && (prev.purchases || cur.purchases)) {
      var dd = cur.spent - prev.spent;
      if (Math.abs(dd) >= 500) add(dd > 0 ? 'up' : 'down', 'Total spending is ' + (dd > 0 ? 'up ' : 'down ') + money(Math.abs(dd)) + ' from ' + prevName + '.', 8);
      if (cur.budget && cur.spent > cur.budget) add('up', monthName(cur.month) + ' went ' + money(cur.spent - cur.budget) + ' over budget.', 9);
    }
    // categories far from their own average
    var base = full.filter(function (m) { return m.month !== cur.month; });
    if (base.length >= 2) r.categories.forEach(function (c) {
      var a = avg(base.map(function (m) { return m.by_category[c.id] || 0; })), now = cur.by_category[c.id] || 0;
      if (cur.partial || a < 2000) return;
      var p = pct(now - a, a);
      if (Math.abs(p) >= 25 && Math.abs(now - a) >= 2000) add(p > 0 ? 'up' : 'down', c.name + ' is ' + Math.abs(p) + '% ' + (p > 0 ? 'above' : 'below') +
        ' your usual (' + money(now) + ' vs ' + money(a) + ' a month).', 6 + Math.abs(p) / 100);
    });
    // biggest moves from last month
    if (prev && !cur.partial) r.categories.map(function (c) { return { c: c, d: (cur.by_category[c.id] || 0) - (prev.by_category[c.id] || 0) }; })
      .filter(function (x) { return Math.abs(x.d) >= 1000; }).sort(function (a, b) { return Math.abs(b.d) - Math.abs(a.d); }).slice(0, 2)
      .forEach(function (x) { add(x.d > 0 ? 'up' : 'down', x.c.name + ' is ' + (x.d > 0 ? 'up ' : 'down ') + money(Math.abs(x.d)) + ' from ' + prevName + '.', 5); });
    // how much of the pay was kept
    var paid = full.filter(function (m) { return m.take_home; }), lastPaid = paid[paid.length - 1];
    if (lastPaid) {
      var kept = lastPaid.take_home - lastPaid.spent;
      add(kept >= 0 ? 'down' : 'up', 'In ' + monthName(lastPaid.month) + ' you kept ' + pct(kept, lastPaid.take_home) + '% of your take-home pay after spending (' + money(kept) + ').', 4);
    }
    // limits missed again and again
    r.categories.forEach(function (c) {
      if (!c.limit) return;
      var overN = full.filter(function (m) { return (m.by_category[c.id] || 0) > c.limit; }).length;
      if (overN >= 2) add('up', c.name + ' went over its limit in ' + overN + ' of the last ' + full.length + ' full months.', 3);
    });
    notes.sort(function (a, b) { return b.w - a.w; });
    var ins = $('repInsights'); clear(ins);
    if (!notes.length) notes.push({ k: 'flat', t: full.length > 1 ? 'No big changes. Your spending is steady.' : 'Not much history yet. This fills in as the months go by.' });
    notes.slice(0, 6).forEach(function (x) {
      ins.appendChild(h('li', { 'class': 'insight ' + x.k }, [h('span', { 'class': 'ins-mark', 'aria-hidden': 'true', text: x.k === 'up' ? '↑' : x.k === 'down' ? '↓' : '•' }),
        h('span', { 'class': 'money', text: x.t })]));
    });
  }
  function ordinal(n) { var s = ['th', 'st', 'nd', 'rd'], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); }

  function drawWhere(d, cur) {
    var box = $('repWhere'); clear(box);
    function list(title, rows) {
      var ul = h('ul', { 'class': 'where-list num' });
      rows.forEach(function (r) { ul.appendChild(h('li', {}, [h('span', { 'class': 'where-name' }, [r[0], r[1] ? h('span', { 'class': 'hint', text: ' ' + r[1] }) : null]), h('span', { 'class': 'where-amt money', text: r[2] })])); });
      if (!rows.length) ul.appendChild(h('li', { 'class': 'hint', text: 'Nothing yet.' }));
      return h('div', {}, [h('h3', { text: title }), ul]);
    }
    box.appendChild(list('Top stores in ' + monthName(cur.month), d.top_stores.map(function (x) { return [x.name, x.count > 1 ? '×' + x.count : '', money(x.total)]; })));
    box.appendChild(list('Biggest purchases', d.biggest.map(function (x) { return [x.name, shortDate(x.date), money(x.amount)]; })));
  }

  function drawSuggestions(r, full) {
    var ul = $('repSugg'); clear(ul);
    if (full.length < 3) { ul.appendChild(h('li', { 'class': 'hint', text: 'Suggestions show up after 3 full months of purchases.' })); return; }
    var any = false;
    r.categories.forEach(function (c) {
      var a = avg(full.map(function (m) { return m.by_category[c.id] || 0; })), to = null, why;
      if (c.limit && a > c.limit * 1.15 && a - c.limit >= 2000) { to = Math.ceil(a / 1000) * 1000; why = 'You average ' + money(a) + ', but the limit is ' + money(c.limit) + '. A limit you can keep is more useful.'; }
      else if (c.limit && a < c.limit * 0.6 && c.limit - a >= 3000) { to = Math.ceil(a * 1.1 / 1000) * 1000; why = 'You average ' + money(a) + ' against a ' + money(c.limit) + ' limit. Lowering it frees ' + money(c.limit - to) + ' a month for savings.'; }
      else if (!c.limit && a >= 2000) { to = Math.ceil(a / 1000) * 1000; why = 'You average ' + money(a) + ' here with no limit set.'; }
      if (to === null) return;
      any = true;
      var cat = S.categories.filter(function (x) { return x.id === c.id; })[0];
      ul.appendChild(h('li', { 'class': 'suggestion' }, [
        h('div', { 'class': 'sugg-main' }, [h('span', { 'class': 'cat-name', text: c.name + ': ' + money(c.limit) + ' → ' + money(to) }), h('span', { 'class': 'hint money', text: why })]),
        cat ? h('button', { 'class': 'btn ghost small suggest-btn', type: 'button', text: 'Apply', onclick: function () {
          put('categories', cat, { monthly_limit: to }); notice(c.name + ' limit set to ' + money(to) + '.');
        } }) : null
      ]));
    });
    if (!any) ul.appendChild(h('li', { 'class': 'hint', text: 'Your limits match what you actually spend.' }));
  }

  function drawCategoryTrends(r, ms, full) {
    var list = $('repCats'); clear(list);
    r.categories.forEach(function (c) {
      var vals = ms.map(function (m) { return m.by_category[c.id] || 0; }), now = vals[vals.length - 1];
      var a = avg(full.length ? full.map(function (m) { return m.by_category[c.id] || 0; }) : vals);
      var mx = Math.max.apply(null, vals.concat([c.limit || 0, 1])), sw = 120, sh = 34;
      var pts = vals.map(function (v, i) { return (vals.length === 1 ? sw / 2 : i * (sw - 6) / (vals.length - 1) + 3).toFixed(1) + ',' + (sh - 4 - v / mx * (sh - 8)).toFixed(1); });
      var spark = s('svg', { viewBox: '0 0 ' + sw + ' ' + sh, 'class': 'spark', 'aria-hidden': 'true' });
      if (c.limit) spark.appendChild(s('line', { x1: 0, x2: sw, y1: (sh - 4 - c.limit / mx * (sh - 8)).toFixed(1), y2: (sh - 4 - c.limit / mx * (sh - 8)).toFixed(1), 'class': 'spark-limit' }));
      spark.appendChild(s('polyline', { points: pts.join(' '), 'class': 'spark-line' }));
      var last = pts[pts.length - 1].split(',');
      spark.appendChild(s('circle', { cx: last[0], cy: last[1], r: 3, 'class': 'spark-dot' + (c.limit && now > c.limit ? ' over' : '') }));
      list.appendChild(h('li', { 'class': 'repcat' }, [
        h('div', { 'class': 'repcat-name' }, [h('span', { 'class': 'cat-name', text: c.name }),
          h('span', { 'class': 'hint money', text: 'Average ' + money(a) + (c.limit ? ' · limit ' + money(c.limit) : '') })]),
        spark,
        h('span', { 'class': 'repcat-now money' + (c.limit && now > c.limit ? ' neg' : '') }, [money(now)])
      ]));
    });
  }

  /* ---------- Plan hub (phones): one card per planning page, each with its key number ---------- */
  // Extra tools: on if you turned them on, or (until you choose) if they already hold something.
  var TOOL_NAMES = [['goals', 'Goals'], ['debt', 'Debt payoff'], ['net', 'Net worth'], ['retire', 'Retirement']];
  function toolOn(k) {
    var t = SESSION.user.prefs.tools;
    if (t) return t.indexOf(k) > -1;
    return !!{ goals: S.goals.length, debt: S.debts.length, net: S.assets.length, retire: S.retirement.length }[k];
  }
  function applyTools() {
    var lost = false;
    TOOL_NAMES.forEach(function (x) { var tab = $('tab-' + x[0]); tab.hidden = !toolOn(x[0]); if (tab.hidden && tab.getAttribute('aria-selected') === 'true') lost = true; });
    if (lost) selectTab(0, false);
  }
  function drawPlan() {
    var box = $('planHub'); clear(box);
    var o = S.overview, nw = S.networth, R = S.retire;
    var goalNeed = S.goals.reduce(function (a, g) { var n = monthsUntil(g.due), left = Math.max(0, g.target - g.saved); return a + (n && left ? Math.ceil(left / n) : 0); }, 0);
    var debtTotal = S.debts.reduce(function (a, d) { return a + d.balance; }, 0), pay = S.debts.length ? payoff(S.debts, S.settings.debt_extra || 0, 'avalanche') : null;
    var tiles = [
      ['tab-reports', 'Spending', 'reports', money(o.spent) + ' of ' + money(o.budget), 'this month · trends, stores and limit tips'],
      ['tab-goals', 'Goals', 'goals', S.goals.length ? money(goalNeed) + ' a month' : 'Add a goal', S.goals.length ? S.goals.length + (S.goals.length === 1 ? ' goal' : ' goals') + ' you’re saving for' : 'Tires, a trip, Christmas'],
      ['tab-debt', 'Debt', 'debt', S.debts.length ? (pay && pay.months !== null ? 'Debt-free ' + monthsLater(pay.months) : money(debtTotal)) : 'No debts added', S.debts.length ? money(debtTotal) + ' to pay off' : 'Plan the fastest way out'],
      ['tab-net', 'Net worth', 'net', money(nw.assets - nw.debts), 'what you own minus what you owe'],
      ['tab-retire', 'Retirement', 'retire', R.projection ? 'About ' + shortMoney(R.projection.total) + ' at ' + R.projection.at : S.retirement.length ? money(S.retirement.reduce(function (a, r) { return a + r.balance; }, 0)) : 'Add your TSP or 401(k)',
        R.projection ? 'if you keep putting in ' + money(R.monthly_you + R.monthly_employer) + ' a month' : 'Track it and see where it could be']
    ];
    tiles = tiles.filter(function (t) { return !$(t[0]).hidden; });
    tiles.forEach(function (t) {
      var icon = $(t[0]).querySelector('svg').cloneNode(true); icon.setAttribute('class', 'plan-ico');
      box.appendChild(h('button', { 'class': 'plan-tile', type: 'button', onclick: function () { selectTab(tabs.indexOf($(t[0])), false); window.scrollTo(0, 0); } }, [
        h('span', { 'class': 'plan-tile-icon' }, [icon]),
        h('span', { 'class': 'plan-tile-main' }, [h('span', { 'class': 'plan-tile-title', text: t[1] }), h('span', { 'class': 'plan-tile-value money', text: t[3] }), h('span', { 'class': 'plan-tile-sub', text: t[4] })]),
        s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })
      ]));
      box.lastChild.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
    });
    // the extra tools are switched on and off from here, where they show up
    var more = h('button', { 'class': 'plan-tile plan-more', type: 'button', id: 'plan-tools', onclick: function () { $('settingsBtn').click(); openSettingsPart('prefsRoot'); } }, [
      h('span', { 'class': 'plan-tile-icon', 'aria-hidden': 'true', text: '+' }),
      h('span', { 'class': 'plan-tile-main' }, [h('span', { 'class': 'plan-tile-title', text: 'Choose tools' }), h('span', { 'class': 'plan-tile-sub', text: 'Goals, debt payoff, net worth and retirement' })])]);
    box.appendChild(more);
  }

  /* ---------- goals: saving up for something ---------- */
  function monthsUntil(ym) {
    if (!ym) return null;
    var now = S.today.slice(0, 7), n = (+ym.slice(0, 4) - +now.slice(0, 4)) * 12 + (+ym.slice(5, 7) - +now.slice(5, 7));
    return Math.max(1, n);
  }
  var GOAL_ADD = null;
  function card(id, title, extra) { return h('section', { 'class': 'panel', id: id }, [h('div', { 'class': 'card-head' }, [h('h2', { text: title }), extra || null])]); }
  function drawGoals() {
    var box = $('sec-goals'); clear(box);
    var c = card('card-goals', 'Savings goals', editButton('goals', 'goals'));
    var perMonth = 0;
    if (EDITING.goals) {
      c.appendChild(h('p', { 'class': 'lede', text: 'Target is the total cost. Saved is what you have so far. The "By" date is optional.' }));
      c.appendChild(planTable('goals', S.goals, [['name', 'Goal', 'text'], ['target', 'Target', 'money'], ['saved', 'Saved', 'money'], ['due', 'By (month)', 'month']],
        { target: 0, saved: 0, due: null }, 'Add goal'));
    } else {
      var ul = h('ul', { 'class': 'goals num' });
      S.goals.forEach(function (g) {
        var left = Math.max(0, g.target - g.saved), n = monthsUntil(g.due), need = n ? Math.ceil(left / n) : null, done = g.saved >= g.target;
        if (need && !done) perMonth += need;
        var pct = g.target ? Math.min(1, g.saved / g.target) : 0;
        var meter = h('div', { 'class': 'meter' }, [h('span')]); meter.firstChild.style.width = Math.round(pct * 100) + '%';
        var li = h('li', { 'class': 'goal' + (done ? ' done' : '') }, [
          h('div', { 'class': 'cat-head' }, [h('span', { 'class': 'cat-name', text: g.name }), h('span', { 'class': 'cat-amt money', text: money(g.saved) + ' of ' + money(g.target) })]),
          meter,
          h('div', { 'class': 'goal-foot' }, [h('span', { 'class': 'hint money', text: done ? 'Done.' : money(left) + ' to go' + (g.due ? ' by ' + monthName(g.due) + ' ' + g.due.slice(0, 4) + ' · ' + money(need) + ' a month' : '') }),
            done ? null : h('button', { 'class': 'btn ghost small', type: 'button', text: GOAL_ADD === g.id ? 'Cancel' : 'Add money', onclick: function () { GOAL_ADD = GOAL_ADD === g.id ? null : g.id; drawGoals(); var f = $('goal-add-' + g.id); if (f) f.focus(); } })])
        ]);
        if (GOAL_ADD === g.id) {
          var amt = h('input', { 'class': 'cell', type: 'text', id: 'goal-add-' + g.id, inputmode: 'decimal', value: need ? toInput(need) : '', 'aria-label': 'Amount to add to ' + g.name });
          li.appendChild(h('div', { 'class': 'pay-form' }, [labeled('goal-add-' + g.id, 'Amount', amt), h('button', { 'class': 'btn', type: 'button', text: 'Add', onclick: function () {
            var n = toCents(amt.value.replace(/[$,]/g, ''));
            if (!isFinite(n) || !n) return showError(new Error('Type an amount.'));
            GOAL_ADD = null; put('goals', g, { saved: g.saved + n }); toast('Added ' + money(n) + ' to ' + g.name + '.');
          } })]));
        }
        ul.appendChild(li);
      });
      if (!S.goals.length) ul.appendChild(h('li', { 'class': 'hint', text: 'No goals yet. Press Edit to add one, like tires, Christmas or a trip.' }));
      c.appendChild(ul);
      if (perMonth) c.appendChild(h('p', { 'class': 'goal-total money' }, ['Your goals need about ' + money(perMonth) + ' a month. Your savings plan is ' + money(S.settings.plan) + ' a month' +
        (perMonth > S.settings.plan ? ', so you’re ' + money(perMonth - S.settings.plan) + ' short.' : '.')]));
    }
    box.appendChild(c);
  }

  /* ---------- debt payoff: smallest balance first vs highest interest first ---------- */
  function payoff(debts, extra, order) {
    var list = debts.filter(function (d) { return d.balance > 0; }).map(function (d) { return { name: d.name, bal: d.balance, apr: d.apr, min: d.minimum, done: null }; });
    if (!list.length) return null;
    list.sort(order === 'snowball' ? function (a, b) { return a.bal - b.bal; } : function (a, b) { return b.apr - a.apr || a.bal - b.bal; });
    var budget = list.reduce(function (a, d) { return a + d.min; }, 0) + extra, interest = 0, m = 0;
    while (list.some(function (d) { return d.bal > 0; }) && m < 600) {
      m++;
      var pool = budget;
      list.forEach(function (d) { if (d.bal > 0) { var i = Math.round(d.bal * d.apr / 10000 / 12); d.bal += i; interest += i; } });
      list.forEach(function (d) { if (d.bal > 0) { var p = Math.min(d.min, d.bal, pool); d.bal -= p; pool -= p; } });
      list.forEach(function (d) { if (d.bal > 0 && pool > 0) { var p = Math.min(d.bal, pool); d.bal -= p; pool -= p; } });   // the rest goes to the target in order
      list.forEach(function (d) { if (d.bal <= 0 && d.done === null) d.done = m; });
    }
    return { months: m >= 600 ? null : m, interest: interest, order: list };
  }
  function monthsLater(n) { return monthName(shiftMonth(S.today.slice(0, 7), n), 'short') + ' ' + shiftMonth(S.today.slice(0, 7), n).slice(0, 4); }
  function drawDebt() {
    var box = $('sec-debt'); clear(box);
    var c = card('card-debts', 'Debts', editButton('debts', 'debts'));
    if (EDITING.debts) {
      c.appendChild(h('p', { 'class': 'lede', text: 'Loans and card balances you’re paying down. Interest is the yearly rate, like 24.99.' }));
      c.appendChild(planTable('debts', S.debts, [['name', 'Debt', 'text'], ['balance', 'Balance', 'money'], ['apr', 'Interest %', 'pct'], ['minimum', 'Minimum a month', 'money']],
        { balance: 0, apr: 0, minimum: 0 }, 'Add debt'));
    } else if (!S.debts.length) {
      c.appendChild(h('p', { 'class': 'hint', text: 'No debts added. Press Edit to add a loan or a card balance you’re paying down.' }));
    } else {
      c.appendChild(viewList(S.debts.map(function (d) {
        var sub = [d.apr ? (d.apr / 100).toFixed(2) + '% interest' : '', d.minimum ? money(d.minimum) + ' a month minimum' : ''].filter(Boolean).join(' · ');
        return [h('span', { 'class': 'debt-name' }, [d.name, sub ? h('span', { 'class': 'hint', text: sub }) : null]), money(d.balance)];
      }),
        ['Total', money(S.debts.reduce(function (a, d) { return a + d.balance; }, 0))]));
    }
    box.appendChild(c);
    if (!S.debts.length || EDITING.debts) return;
    var plan = card('card-payoff', 'Payoff plan');
    var extra = h('input', { 'class': 'cell', type: 'text', id: 'debt-extra', inputmode: 'decimal', value: toInput(S.settings.debt_extra || 0) });
    extra.addEventListener('change', function () {
      var n = toCents(extra.value.replace(/[$,]/g, '')); if (!isFinite(n) || n < 0) n = 0;
      api('PUT', '/api/plan-prefs', { checking_now: S.settings.checking_now, debt_extra: n }).then(load).catch(showError);
    });
    plan.appendChild(h('div', { 'class': 'inline-form' }, [labeled('debt-extra', 'Extra toward debt each month, on top of the minimums', extra)]));
    var x = S.settings.debt_extra || 0, sb = payoff(S.debts, x, 'snowball'), av = payoff(S.debts, x, 'avalanche');
    var grid = h('div', { 'class': 'payoff-grid' });
    [['Smallest balance first', 'Quick wins keep you going.', sb], ['Highest interest first', 'Costs the least in interest.', av]].forEach(function (p) {
      var r = p[2], body = h('div', { 'class': 'payoff' }, [h('h3', { text: p[0] }), h('p', { 'class': 'hint', text: p[1] })]);
      if (!r || r.months === null) body.appendChild(h('p', { 'class': 'warn-line', text: 'At these payments the interest grows as fast as you pay. Pay more each month to get ahead of it.' }));
      else {
        body.appendChild(viewList([['Debt-free', monthsLater(r.months)], ['Months', String(r.months)], ['Interest paid', money(r.interest)]]));
        body.appendChild(h('ol', { 'class': 'payoff-order' }, r.order.map(function (d) { return h('li', { text: d.name + ', paid off ' + monthsLater(d.done) }); })));
      }
      grid.appendChild(body);
    });
    plan.appendChild(grid);
    if (sb && av && sb.months !== null && av.months !== null && sb.interest !== av.interest)
      plan.appendChild(h('p', { 'class': 'goal-total money', text: 'Highest interest first saves ' + money(Math.abs(sb.interest - av.interest)) + ' in interest.' }));
    box.appendChild(plan);
  }

  /* ---------- net worth ---------- */
  function drawNet() {
    var box = $('sec-net'); clear(box);
    var nw = S.networth, net = nw.assets - nw.debts, st = S.settings;
    var top = card('card-net', 'Net worth');
    top.appendChild(h('p', { 'class': 'net-big money' + (net < 0 ? ' neg' : ''), text: money(net) }));
    top.appendChild(h('p', { 'class': 'hint', text: 'What you own minus what you owe. It’s saved once a month so you can watch it change.' }));
    var cardsOwed = (S.overview.cards || []).reduce(function (a, c) { return a + Math.max(0, c.owed); }, 0);
    var own = savingsAccounts().map(function (a) { return [a.name, money(a.balance)]; });
    if (st.checking_now !== null && st.checking_now !== undefined) own.push(['Checking', money(st.checking_now)]);
    S.retirement.forEach(function (a) { own.push([a.name, money(a.balance)]); });
    S.assets.forEach(function (a) { own.push([a.name, money(a.value)]); });
    var owe = S.debts.map(function (d) { return [d.name, money(d.balance)]; });
    if (cardsOwed) owe.push(['Credit cards', money(cardsOwed)]);
    var cols = h('div', { 'class': 'where' }, [h('div', {}, [h('h3', { text: 'You own' }), viewList(own, ['Total', money(nw.assets)])]),
      h('div', {}, [h('h3', { text: 'You owe' }), owe.length ? viewList(owe, ['Total', money(nw.debts)]) : h('p', { 'class': 'hint', text: 'Nothing. Nice.' })])]);
    top.appendChild(cols);
    box.appendChild(top);
    // history
    var hist = nw.history;
    if (hist.length > 1) {
      var hc = card('card-nethist', 'Over time'), W = 640, H = 200, L = 6, R = 6, T = 24, B = 26;
      var vals = hist.map(function (x) { return x.assets - x.debts; }), mx = Math.max.apply(null, vals.map(Math.abs).concat([1]));
      var slot = (W - L - R) / hist.length, bw = Math.min(46, slot * 0.6), zero = vals.some(function (v) { return v < 0; }) ? T + (H - T - B) / 2 : H - B;
      var svg = s('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'rep-svg', role: 'img', 'aria-label': 'Net worth by month' });
      svg.appendChild(s('line', { x1: L, x2: W - R, y1: zero, y2: zero, 'class': 'ch-axis' }));
      hist.forEach(function (x, i) {
        var v = vals[i], hgt = Math.abs(v) / mx * (zero - T), cx = L + slot * i + slot / 2;
        svg.appendChild(s('rect', { x: (cx - bw / 2).toFixed(1), y: (v >= 0 ? zero - hgt : zero).toFixed(1), width: bw.toFixed(1), height: Math.max(1, hgt).toFixed(1), rx: 4, 'class': 'rep-bar' + (v < 0 ? ' over' : '') }));
        svg.appendChild(s('text', { x: cx.toFixed(1), y: H - 8, 'text-anchor': 'middle', 'class': 'ch-txt' }, monthName(x.month, 'short')));
        svg.appendChild(s('text', { x: cx.toFixed(1), y: (v >= 0 ? zero - hgt - 6 : zero + hgt + 14).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-val money' }, shortMoney(v)));
      });
      hc.appendChild(svg);
      box.appendChild(hc);
    }
    // things you own
    var ac = card('card-assets', 'Other things you own', editButton('assets', 'things you own'));
    if (EDITING.assets) ac.appendChild(planTable('assets', S.assets, [['name', 'What', 'text'], ['value', 'Worth about', 'money']], { value: 0 }, 'Add'));
    else ac.appendChild(S.assets.length ? viewList(S.assets.map(function (a) { return [a.name, money(a.value)]; }))
      : h('p', { 'class': 'hint', text: 'Things like a car or a house. Press Edit to add them. Your savings and checking are already counted.' }));
    box.appendChild(ac);
  }

  /* ---------- retirement: typed-in balances and a projection from your own assumptions ---------- */
  var MATCHES = [['none', 'No match'], ['brs', 'TSP (BRS): 1% plus match up to 4%'], ['custom', 'Employer matches up to a percent']];
  function pctText(bp) { return (bp / 100).toFixed(bp % 100 ? 1 : 0) + '%'; }
  function drawRetire() {
    var box = $('sec-retire'); clear(box);
    var R = S.retire, st = S.settings, byId = {};
    R.accounts.forEach(function (a) { byId[a.id] = a; });
    var c = card('card-retire', 'Retirement accounts', editButton('retire', 'retirement accounts'));
    if (EDITING.retire) {
      c.appendChild(h('p', { 'class': 'lede', text: 'Balances from your statements. For what you put in, use a percent of base pay or a set amount a month.' }));
      c.appendChild(planTable('retirement', S.retirement, [['name', 'Account', 'text'], ['balance', 'Balance', 'money'], ['base_pay', 'Monthly base pay', 'money'],
        ['pct', 'You put in %', 'pct'], ['monthly', 'Or a set amount a month', 'money'], ['match', 'Employer', 'select', MATCHES], ['match_pct', 'Match up to %', 'pct']],
        { balance: 0, base_pay: 0, pct: 0, monthly: 0, match: 'none', match_pct: 0 }, 'Add account'));
    } else if (!S.retirement.length) {
      c.appendChild(h('p', { 'class': 'hint', text: 'No retirement accounts yet. Press Edit to add a TSP, 401(k) or IRA. Balances are typed in and never fetched from anywhere.' }));
    } else {
      var ul = h('ul', { 'class': 'goals num' });
      S.retirement.forEach(function (a) {
        var x = byId[a.id] || {}, note = null;
        if (x.full_match_at !== null && x.full_match_at !== undefined) {
          note = x.missed > 0
            ? h('p', { 'class': 'warn-line money', text: 'Put in ' + pctText(x.full_match_at) + ' to get the full match. You’re leaving ' + money(x.missed) + ' a month on the table.' })
            : h('p', { 'class': 'ok-line', text: 'Getting the full match.' });
        }
        ul.appendChild(h('li', { 'class': 'goal' }, [
          h('div', { 'class': 'cat-head' }, [h('span', { 'class': 'cat-name', text: a.name }), h('span', { 'class': 'cat-amt money', text: money(a.balance) })]),
          h('p', { 'class': 'hint money', text: 'You ' + money(x.yours) + (a.base_pay ? ' (' + pctText(a.pct) + ')' : '') + ' + employer ' + money(x.employer) + ' a month' }),
          note
        ]));
      });
      c.appendChild(ul);
      c.appendChild(h('p', { 'class': 'goal-total money', text: 'Going in each month: ' + money(R.monthly_you + R.monthly_employer) + ' (you ' + money(R.monthly_you) + ', employer ' + money(R.monthly_employer) + ').' }));
    }
    box.appendChild(c);
    if (!S.retirement.length || EDITING.retire) return;

    // projection
    var p = card('card-project', 'Where it could be');
    function num(id, label, value, hint) {
      var i = h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', 'data-plain': true, value: value === null || value === undefined ? '' : String(value) });
      i.addEventListener('change', saveRet);
      return h('div', {}, [h('label', { 'for': id, text: label }), i, hint ? h('p', { 'class': 'hint', text: hint }) : null]);
    }
    function saveRet() {
      var age = parseInt($('ret-age').value, 10), at = parseInt($('ret-at').value, 10), rate = Math.round(parseFloat($('ret-rate').value) * 100);
      api('PUT', '/api/retire-prefs', { ret_age: isFinite(age) ? age : null, ret_at: isFinite(at) ? at : 60, ret_return: isFinite(rate) ? rate : 600 }).then(load).catch(showError);
    }
    p.appendChild(h('div', { 'class': 'fields' }, [num('ret-age', 'Your age now', st.ret_age), num('ret-at', 'Project to age', st.ret_at),
      num('ret-rate', 'Yearly return %', (st.ret_return / 100).toFixed(1), 'Just an estimate.')]));
    var pr = R.projection;
    if (!pr) { p.appendChild(h('p', { 'class': 'hint', text: 'Type your age to see a projection.' })); box.appendChild(p); return; }
    p.appendChild(h('p', { 'class': 'net-big money', text: money(pr.total) }));
    p.appendChild(h('p', { 'class': 'hint', text: 'About what you’d have at ' + pr.at + ', in ' + pr.years + ' years, if every year returned ' + pctText(st.ret_return) + ' and you kept putting in the same amounts.' }));
    if (pr.plus_one) p.appendChild(h('p', { 'class': 'goal-total money', text: 'Putting in 1% more would add about ' + money(pr.plus_one - pr.total) + ' by ' + pr.at + '.' }));
    // growth by year
    var ys = pr.by_year, W = 640, H = 200, L = 6, R2 = 6, T = 16, B = 24, mx = Math.max.apply(null, ys.map(function (y) { return y.balance; }).concat([1]));
    var svg = s('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'rep-svg', role: 'img', 'aria-label': 'Projected balance by age' });
    var pts = ys.map(function (y, i) { return (L + i * (W - L - R2) / Math.max(1, ys.length - 1)).toFixed(1) + ',' + (T + (1 - y.balance / mx) * (H - T - B)).toFixed(1); });
    svg.appendChild(s('polygon', { points: L + ',' + (H - B) + ' ' + pts.join(' ') + ' ' + (W - R2) + ',' + (H - B), 'class': 'ch-area' }));
    svg.appendChild(s('polyline', { points: pts.join(' '), 'class': 'ch-line' }));
    svg.appendChild(s('line', { x1: L, x2: W - R2, y1: H - B, y2: H - B, 'class': 'ch-axis' }));
    ys.forEach(function (y, i) { if (i % Math.max(1, Math.round(ys.length / 6)) === 0 || i === ys.length - 1)
      svg.appendChild(s('text', { x: (L + i * (W - L - R2) / Math.max(1, ys.length - 1)).toFixed(1), y: H - 6, 'text-anchor': i === 0 ? 'start' : i === ys.length - 1 ? 'end' : 'middle', 'class': 'ch-txt' }, String(y.age))); });
    p.appendChild(svg);
    p.appendChild(h('p', { 'class': 'hint', text: 'Real markets go up and down, so treat this as a rough guide. It doesn’t count inflation or taxes.' }));
    box.appendChild(p);
  }

  /* ---------- subscriptions ---------- */
  var EVERY_NAMES = [['month', 'Monthly'], ['quarter', 'Every 3 months'], ['year', 'Yearly'], ['week', 'Weekly']];
  var EVERY_SHORT = { month: '/mo', quarter: '/3 mo', year: '/yr', week: '/wk' };
  function shortDate(iso) { var d = new Date(iso + 'T12:00:00'); return d.toLocaleString(undefined, { month: 'short', day: 'numeric' }); }
  function daysUntil(iso) { return Math.round((new Date(iso + 'T12:00:00') - new Date(S.today + 'T12:00:00')) / 864e5); }
  function renderSubs() {
    var list = S.subscriptions, editing = !!EDITING.subs, slot = $('subsEditSlot');
    clear(slot); slot.appendChild(editButton('subs', 'subscriptions'));
    var active = list.filter(function (x) { return x.active; });
    var perMonth = active.reduce(function (a, x) { return a + x.per_month; }, 0);
    var next = active.filter(function (x) { return x.next_date; }).sort(function (a, b) { return a.next_date < b.next_date ? -1 : 1; })[0];
    var stats = $('subsStats'); clear(stats);
    [['Per month', money(perMonth)], ['Per year', money(perMonth * 12)], ['Active', String(active.length)],
     ['Next charge', next ? next.name + ', ' + shortDate(next.next_date) : '—']].forEach(function (x) {
      stats.appendChild(h('div', { 'class': 'stat' }, [h('span', { 'class': 'stat-label', text: x[0] }), h('span', { 'class': 'stat-value', text: x[1] })]));
    });
    $('subsLede').textContent = editing
      ? 'Each subscription charges again on the same day as its first charge. Untick Active to pause one.'
      : 'Each charge shows up in Purchases on its day. Delete it there if it didn’t happen.';
    $('subsView').hidden = editing; $('subsEditBox').hidden = !editing;

    var view = $('subsView'); clear(view);
    if (!list.length) view.appendChild(h('li', { 'class': 'empty', text: 'No subscriptions yet. Press Edit to add one.' }));
    list.slice().sort(function (a, b) { return (a.active ? 0 : 1) - (b.active ? 0 : 1) || ((a.next_date || '9') < (b.next_date || '9') ? -1 : 1); }).forEach(function (x) {
      var acct = (S.acctMap[x.account_id] || {}).name || '', cat = catName(x.category_id) || 'No category', note;
      if (!x.active) note = 'Paused';
      else { var n = daysUntil(x.next_date); note = n === 0 ? 'Charges today' : n === 1 ? 'Charges tomorrow' : 'Next ' + shortDate(x.next_date) + (n <= 7 ? ' (in ' + n + ' days)' : ''); }
      var soon = x.active && daysUntil(x.next_date) <= 7;
      view.appendChild(h('li', { 'class': 'bill' + (x.active ? '' : ' is-paid') + (soon ? ' is-soon' : '') }, [
        h('span', { 'class': 'sub-dot' + (x.active ? '' : ' off'), 'aria-hidden': 'true' }),
        h('div', { 'class': 'bill-main' }, [h('span', { 'class': 'bill-name', text: x.name }),
          h('span', { 'class': 'bill-sub', text: note + ' · ' + acct + ' · ' + cat })]),
        h('span', { 'class': 'bill-amt' }, [money(x.amount), h('span', { 'class': 'per', text: EVERY_SHORT[x.every] })])
      ]));
    });

    var body = $('subsBody'); clear(body);
    if (!editing) return;
    var cats = [['', 'No category']].concat(catItems());
    function putSub(x, changes) {
      var b = {}; ['name', 'amount', 'every', 'start_date', 'account_id', 'category_id', 'active'].forEach(function (k) { b[k] = x[k]; });
      b.active = !!b.active;
      Object.keys(changes).forEach(function (k) { b[k] = changes[k]; });
      save('PUT', '/api/subscriptions/' + x.id, b);
    }
    list.forEach(function (x) {
      var start = h('input', { type: 'date', id: 'sub-start-' + x.id, value: x.start_date, 'aria-label': x.name + ' first charge' });
      start.addEventListener('change', function () { if (start.value) putSub(x, { start_date: start.value }); });
      var amt = moneyInput('sub-amt-' + x.id, x.amount, function (n) { putSub(x, { amount: n }); }, { aria: x.name + ' amount', cls: 'w-amt', min: -1e9 });
      body.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Name' }, [textInput('sub-name-' + x.id, x.name, function (v) { putSub(x, { name: v }); }, { aria: 'Subscription name' })]),
        h('td', { 'data-label': 'Amount' }, [amt]),
        h('td', { 'data-label': 'How often' }, [selectInput('sub-every-' + x.id, EVERY_NAMES, x.every, function (v) { putSub(x, { every: v }); }, x.name + ' how often')]),
        h('td', { 'data-label': 'First charge' }, [start]),
        h('td', { 'data-label': 'Paid with' }, [selectInput('sub-acct-' + x.id, acctItems(), x.account_id, function (v) { putSub(x, { account_id: +v }); }, x.name + ' paid with')]),
        h('td', { 'data-label': 'Category' }, [selectInput('sub-cat-' + x.id, cats, x.category_id === null ? '' : x.category_id, function (v) { putSub(x, { category_id: v ? +v : null }); }, x.name + ' category')]),
        h('td', { 'data-label': 'Active' }, [checkInput('sub-on-' + x.id, !!x.active, function (v) { putSub(x, { active: v }); }, x.name + ' active')]),
        h('td', {}, [rmButton(x.name, '/api/subscriptions/' + x.id)])
      ]));
    });
    var nm = h('input', { type: 'text', id: 'sub-new-name', maxlength: '60', placeholder: 'New subscription', 'aria-label': 'New subscription name' });
    var na = h('input', { 'class': 'cell w-amt', type: 'text', id: 'sub-new-amt', inputmode: 'decimal', 'aria-label': 'New subscription amount' });
    var ne = selectInput('sub-new-every', EVERY_NAMES, 'month', function () {}, 'New subscription how often');
    var nd = h('input', { type: 'date', id: 'sub-new-start', value: S.today, 'aria-label': 'New subscription first charge' });
    var nacc = selectInput('sub-new-acct', acctItems(), '', function () {}, 'New subscription paid with');
    var ncat = selectInput('sub-new-cat', cats, '', function () {}, 'New subscription category');
    var add = h('button', { 'class': 'btn ghost', type: 'button', id: 'sub-new-add', text: 'Add', onclick: function () {
      var a = toCents(na.value);
      if (!nm.value.trim() || !isFinite(a) || !nd.value) return showError(new Error('A new subscription needs a name, an amount and its first charge date.'));
      save('POST', '/api/subscriptions', { name: nm.value.trim(), amount: a, every: ne.value, start_date: nd.value, account_id: +nacc.value, category_id: ncat.value ? +ncat.value : null, active: true });
    } });
    body.appendChild(h('tr', { 'class': 'addrow' }, [h('td', { 'data-label': 'Name' }, [nm]), h('td', { 'data-label': 'Amount' }, [na]),
      h('td', { 'data-label': 'How often' }, [ne]), h('td', { 'data-label': 'First charge' }, [nd]), h('td', { 'data-label': 'Paid with' }, [nacc]),
      h('td', { 'data-label': 'Category' }, [ncat]), h('td', {}), h('td', {}, [add])]));
  }

  function checkIcon() {
    var svg = s('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '3', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
    svg.appendChild(s('path', { d: 'm5 12 5 5L20 7' }));
    return svg;
  }


  /* ---------- drag to reorder (accounts, categories) ---------- */
  // A grip on each row. Drag it with a mouse or finger and the rows snap into place as you go,
  // or focus it and use the arrow keys. The new order is saved when you let go.
  function gripIcon() {
    var svg = s('svg', { viewBox: '0 0 12 18', 'aria-hidden': 'true' });
    [[3, 3], [9, 3], [3, 9], [9, 9], [3, 15], [9, 15]].forEach(function (p) { svg.appendChild(s('circle', { cx: p[0], cy: p[1], r: 1.6 })); });
    return svg;
  }
  function grip(kind, id, name) {
    return h('td', { 'class': 'grip-cell' }, [h('button', { 'class': 'grip', type: 'button', id: 'grip-' + kind + '-' + id,
      'data-id': id, 'aria-label': 'Move ' + name + '. Drag, or use the up and down arrow keys.' }, [gripIcon()])]);
  }
  function sortable(body, kind) {
    function rows() { return [].slice.call(body.children).filter(function (r) { return r.hasAttribute('data-id'); }); }
    function rowOf(el) { while (el && el.parentNode !== body) el = el.parentNode; return el; }
    function order() { return rows().map(function (r) { return +r.getAttribute('data-id'); }); }
    function commit(before, focusId) {
      var after = order();
      if (after.join() === before.join()) return;
      api('PUT', '/api/order/' + kind, { ids: after }).then(load).then(function () {
        if (focusId && $(focusId)) $(focusId).focus();
      }).catch(function (e) { showError(e); load(); });
    }
    body.addEventListener('keydown', function (e) {
      var g = e.target.closest && e.target.closest('.grip');
      if (!g || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
      e.preventDefault();
      var row = rowOf(g), before = order();
      if (e.key === 'ArrowUp' && row.previousElementSibling && row.previousElementSibling.hasAttribute('data-id')) body.insertBefore(row, row.previousElementSibling);
      else if (e.key === 'ArrowDown' && row.nextElementSibling && row.nextElementSibling.hasAttribute('data-id')) body.insertBefore(row.nextElementSibling, row);
      g.focus();
      commit(before, g.id);
    });
    body.addEventListener('pointerdown', function (e) {
      var g = e.target.closest && e.target.closest('.grip');
      if (!g || e.button > 0) return;
      e.preventDefault();
      var row = rowOf(g), before = order();
      g.setPointerCapture(e.pointerId);
      row.classList.add('dragging');
      function move(ev) {
        var list = rows(), y = ev.clientY;
        for (var i = 0; i < list.length; i++) {
          var r = list[i]; if (r === row) continue;
          var box = r.getBoundingClientRect(), mid = box.top + box.height / 2;
          if (y < mid && r.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING) { body.insertBefore(row, r); return; }
          if (y > mid && r.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_PRECEDING) { body.insertBefore(row, r.nextSibling); return; }
        }
      }
      function end() {
        g.removeEventListener('pointermove', move); g.removeEventListener('pointerup', end); g.removeEventListener('pointercancel', end);
        row.classList.remove('dragging');
        commit(before, null);
      }
      g.addEventListener('pointermove', move); g.addEventListener('pointerup', end); g.addEventListener('pointercancel', end);
    });
    return body;
  }

  /* ---------- setup ---------- */
  /* A card shows a plain read-only view. The pencil opens the editors; Done goes back. Which
     cards are open is kept across re-renders, so saving a field doesn't close the editor. */
  var EDITING = {};
  function editButton(key, label) {
    var on = !!EDITING[key];
    var b = h('button', { 'class': 'btn ghost small editbtn', type: 'button', id: 'edit-' + key, 'aria-pressed': on ? 'true' : 'false',
      'aria-label': (on ? 'Done editing ' : 'Edit ') + label }, on ? ['Done'] : [pencilIcon(), 'Edit']);
    b.addEventListener('click', function () { EDITING[key] = !on; POP = 'card-' + key; render(); if ($('edit-' + key)) $('edit-' + key).focus(); });
    return b;
  }
  function pencilIcon() {
    var svg = s('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
    svg.appendChild(s('path', { d: 'M12 20h9' })); svg.appendChild(s('path', { d: 'M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z' }));
    return svg;
  }
  function viewList(rows, total) {
    var dl = h('dl', { 'class': 'ledger num' });
    rows.forEach(function (r) { dl.appendChild(h('div', { 'class': r[2] || '' }, [h('dt', {}, [r[0]]), h('dd', { text: r[1] })])); });
    if (total) dl.appendChild(h('div', { 'class': 'strong' }, [h('dt', { text: total[0] }), h('dd', { text: total[1] })]));
    return dl;
  }
  /* Pay this month: one line per payday from the pay schedule, each with a Got paid button that
     logs the real amount. By-the-job pay gets a Log a payment button. Pay typed into the old
     two paycheck boxes still counts and shows as entered by hand. */
  /* Income: one line per pay source, and a short form that only asks what fits the pay type. */
  var INCOME_FORM = null;   // null, 'new', or the id being edited
  function incomeCard() {
    var box = h('div', { 'class': 'incomes' });
    if (S.incomes.length) {
      var ul = h('ul', { 'class': 'paydays num' });
      S.incomes.forEach(function (i) {
        if (INCOME_FORM === i.id) { ul.appendChild(h('li', { 'class': 'payday form-row' }, [payForm(i)])); return; }
        ul.appendChild(h('li', { 'class': 'payday' }, [
          h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: i.name }), h('span', { 'class': 'hint', text: scheduleText(i) })]),
          h('span', { 'class': 'pd-log' }, [h('span', { 'class': 'money', text: money(i.amount) }),
            h('button', { 'class': 'btn ghost small', type: 'button', text: 'Edit', onclick: function () { INCOME_FORM = i.id; renderView('view-setup'); } }),
            rmButton(i.name, '/api/incomes/' + i.id)])
        ]));
      });
      box.appendChild(ul);
      box.appendChild(h('p', { 'class': 'hint money', text: 'About ' + money(S.incomes.reduce(function (a, i) { return a + Math.round(i.amount * PER_MONTH[i.schedule]); }, 0)) + ' a month.' }));
    }
    if (INCOME_FORM === 'new') box.appendChild(payForm(null));
    else box.appendChild(h('button', { 'class': S.incomes.length ? 'btn ghost' : 'btn', type: 'button', id: 'addPayBtn', text: S.incomes.length ? '+ Add another' : '+ Add pay',
      onclick: function () { INCOME_FORM = 'new'; renderView('view-setup'); var f = $('pf-name'); if (f) f.focus(); } }));
    return box;
  }
  function payForm(inc) {
    var v = inc ? { name: inc.name, amount: inc.amount, schedule: inc.schedule, day1: inc.day1, day2: inc.day2 || 15, anchor: inc.anchor, varies: !!inc.varies,
        hourly: !!inc.hourly_rate, rate: inc.hourly_rate, shift: inc.shift_hours, keep: inc.keep_pct }
      : { name: 'Pay', amount: 0, schedule: 'semimonthly', day1: 1, day2: 15, anchor: null, varies: false, hourly: false, rate: 0, shift: 0, keep: 0 };
    var hourlyBox = h('div', { 'class': 'hourly' });
    // Paid by the hour: rate, usual shift, and what share is left after taxes
    function drawHourly() {
      clear(hourlyBox);
      if (v.schedule === 'irregular') return;
      hourlyBox.appendChild(h('label', { 'class': 'check' }, [checkInput('pf-hourly', v.hourly, function (x) { v.hourly = x; if (x) v.varies = true; drawHourly(); drawExtra(); }, 'Paid by the hour'), ' Paid by the hour']));
      if (!v.hourly) return;
      var rate = h('input', { 'class': 'cell', type: 'text', id: 'pf-rate', inputmode: 'decimal', value: v.rate ? toInput(v.rate) : '', placeholder: '0.00' });
      rate.addEventListener('input', function () { v.rate = toCents(rate.value.replace(/[$,]/g, '')); });
      var shift = h('input', { 'class': 'cell', type: 'text', id: 'pf-shift', inputmode: 'decimal', 'data-plain': true, value: v.shift ? String(v.shift / 100) : '', placeholder: '6' });
      shift.addEventListener('input', function () { v.shift = Math.round(parseFloat(shift.value) * 100); });
      var gross = h('input', { 'class': 'cell', type: 'text', id: 'pf-gross', inputmode: 'decimal', placeholder: 'Gross pay' , 'aria-label': 'Gross pay on a paystub' });
      var net = h('input', { 'class': 'cell', type: 'text', id: 'pf-net', inputmode: 'decimal', placeholder: 'Take-home', 'aria-label': 'Take-home pay on a paystub' });
      var keepNote = h('p', { 'class': 'hint' });
      function showKeep() {
        var g = toCents(gross.value.replace(/[$,]/g, '')), n2 = toCents(net.value.replace(/[$,]/g, ''));
        if (g > 0 && n2 > 0 && n2 <= g) v.keep = Math.round(n2 * 10000 / g);
        keepNote.textContent = v.keep ? 'You keep about ' + Math.round(v.keep / 100) + '% of your pay after taxes.'
          : 'Until you add a paystub, the app guesses you keep about 92%. That\u2019s what\u2019s left after Social Security and Medicare.';
      }
      gross.addEventListener('input', showKeep); net.addEventListener('input', showKeep); showKeep();
      hourlyBox.appendChild(h('div', { 'class': 'fields' }, [labeled('pf-rate', 'Pay an hour, before taxes', rate), labeled('pf-shift', 'Usual hours a shift', shift)]));
      hourlyBox.appendChild(h('div', { 'class': 'paystub' }, [h('p', { 'class': 'paystub-head', text: 'From one real paystub (optional)' }),
        h('div', { 'class': 'fields' }, [labeled('pf-gross', 'Gross pay', gross), labeled('pf-net', 'Take-home pay', net)]), keepNote,
        h('p', { 'class': 'hint', text: 'Each paycheck you log after typing its hours makes this more accurate.' })]));
    }
    var form = h('div', { 'class': 'payform' }), extra = h('div', { 'class': 'fields' });
    var name = h('input', { type: 'text', id: 'pf-name', maxlength: '60', value: v.name });
    var freq = selectInput('pf-freq', SCHEDULES, v.schedule, function (x) { v.schedule = x; drawExtra(); drawHourly(); }, 'How often');
    var amt = h('input', { 'class': 'cell', type: 'text', id: 'pf-amt', inputmode: 'decimal', value: v.amount ? toInput(v.amount) : '' });
    var amtLabel = h('label', { 'for': 'pf-amt' });
    function drawExtra() {
      clear(extra);
      amtLabel.textContent = v.schedule === 'irregular' ? 'A slow month, after taxes' : v.hourly ? 'A typical paycheck, after taxes' : v.schedule === 'monthly' ? 'The paycheck, after taxes' : 'Each paycheck, after taxes';
      if (v.schedule === 'semimonthly') { extra.appendChild(labeled('pf-d1', 'First payday', dayInput('pf-d1', v.day1, function (n) { v.day1 = n; }, 'First payday')));
        extra.appendChild(labeled('pf-d2', 'Second payday', dayInput('pf-d2', v.day2, function (n) { v.day2 = n; }, 'Second payday'))); }
      if (v.schedule === 'monthly') extra.appendChild(labeled('pf-d1', 'Payday', dayInput('pf-d1', v.day1, function (n) { v.day1 = n; }, 'Payday')));
      if (v.schedule === 'weekly' || v.schedule === 'biweekly') {
        var dow = v.anchor ? new Date(v.anchor + 'T12:00:00').getDay() : 5;
        if (!v.anchor) v.anchor = nextDow(dow, 0);
        var wk = selectInput('pf-week', weekChoices(dow), anchorChoice(v.anchor, dow), function (x) { v.anchor = x; }, 'Next payday');
        extra.appendChild(h('div', {}, [h('label', { 'for': 'pf-dow', text: 'Payday' }), selectInput('pf-dow', [1, 2, 3, 4, 5, 6, 0].map(function (d) { return [d, DOW[d]]; }), dow, function (x) {
          clear(wk); weekChoices(+x).forEach(function (c) { wk.appendChild(opt(c[0], c[1])); }); v.anchor = wk.value; }, 'Payday')]));
        if (v.schedule === 'biweekly') extra.appendChild(h('div', {}, [h('label', { 'for': 'pf-week', text: 'Next payday' }), wk]));
      }
      if (v.schedule !== 'irregular' && !v.hourly) extra.appendChild(h('div', { 'class': 'q-next' }, [h('label', { 'class': 'check' }, [checkInput('pf-varies', v.varies, function (x) { v.varies = x; }, 'Amount changes'), ' The amount changes from check to check'])]));
      else if (v.schedule === 'irregular') extra.appendChild(h('p', { 'class': 'hint', text: 'When you get paid, add it with + and pick Income.' }));
    }
    drawExtra(); drawHourly();
    form.appendChild(h('div', { 'class': 'fields' }, [labeled('pf-name', 'Name', name), h('div', {}, [h('label', { 'for': 'pf-freq', text: 'How often' }), freq]), h('div', {}, [amtLabel, amt])]));
    form.appendChild(extra);
    form.appendChild(hourlyBox);
    form.appendChild(h('div', { 'class': 'form-actions' }, [
      h('button', { 'class': 'btn', type: 'button', text: inc ? 'Save' : 'Add pay', onclick: function () {
        var n = toCents(amt.value.replace(/[$,]/g, ''));
        if (!name.value.trim() || !isFinite(n) || n < 0) return showError(new Error('Give it a name and an amount.'));
        var hourly = v.hourly && v.schedule !== 'irregular';
        if (hourly && !(v.rate > 0)) return showError(new Error('Type your pay an hour.'));
        if (hourly && !(v.shift > 0 && v.shift <= 2400)) return showError(new Error('Type your usual hours a shift, like 6 or 7.5.'));
        var body = { name: name.value.trim(), amount: n, schedule: v.schedule, day1: v.day1 || 1, day2: v.schedule === 'semimonthly' ? v.day2 : null,
          anchor: (v.schedule === 'weekly' || v.schedule === 'biweekly') ? v.anchor : null, varies: v.schedule !== 'irregular' && (!!v.varies || hourly),
          hourly_rate: hourly ? v.rate : 0, shift_hours: hourly ? v.shift : 0, keep_pct: v.keep || 0 };
        INCOME_FORM = null;
        save(inc ? 'PUT' : 'POST', '/api/incomes' + (inc ? '/' + inc.id : ''), body);
      } }),
      h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { INCOME_FORM = null; renderView('view-setup'); } })
    ]));
    return form;
  }

  /* Work out an hourly paycheck: days worked x hours a day, give or take, less taxes. */
  var WORK_OPEN = null;
  function hoursText(hundredths) { var x = hundredths / 100; return (Math.round(x * 100) / 100) + (x === 1 ? ' hour' : ' hours'); }
  function workItOut(inc, p) {
    // one box per day worked, each starting at the usual shift, so only odd days need typing
    var start = p.estimate ? p.estimate.shifts : [inc.shift_hours];
    var list = h('div', { 'class': 'wk-days' }), out = h('div', { 'class': 'wk-out', 'aria-live': 'polite' }), n = 0;
    function boxes() { return [].slice.call(list.querySelectorAll('input')); }
    function read() { return boxes().map(function (b) { return Math.max(0, Math.min(2400, Math.round((parseFloat(b.value) || 0) * 100))); }).filter(function (x) { return x > 0; }); }
    function show() {   // same math as the server: hours past 40 a week are time and a half
      var sh = read(), weeks = { weekly: 1, biweekly: 2, semimonthly: 52 / 24, monthly: 52 / 12 }[inc.schedule] || 1;
      var hrs = sh.reduce(function (a, x) { return a + x; }, 0), over = Math.max(0, hrs - Math.round(4000 * weeks));
      var gross = Math.round(inc.hourly_rate * (hrs + over / 2) / 100), net = Math.round(gross * inc.keep / 10000);
      clear(out);
      out.appendChild(h('p', { 'class': 'wk-net money' }, ['About ', h('strong', { text: money(net) }), ' take-home']));
      out.appendChild(h('p', { 'class': 'hint money', text: sh.length + (sh.length === 1 ? ' day, ' : ' days, ') + hoursText(hrs) + ' \u00d7 ' + money(inc.hourly_rate) +
        (over ? ' (' + hoursText(over) + ' at time and a half)' : '') + ' = ' + money(gross) + ' before taxes. You keep about ' + Math.round(inc.keep / 100) + '%.' }));
    }
    function addDay(hundredths, focus) {
      var k = ++n, id = 'wk-day-' + k;
      var inp = h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', 'data-plain': true, value: hundredths ? String(hundredths / 100) : '', 'aria-label': 'Hours on day ' + (boxes().length + 1) });
      inp.addEventListener('input', show);
      var row = h('div', { 'class': 'wk-day' }, [inp, h('span', { 'class': 'wk-unit', text: 'hrs' }),
        h('button', { 'class': 'split-x', type: 'button', 'aria-label': 'Remove this day', text: '\u00d7', onclick: function () { row.remove(); show(); } })]);
      list.appendChild(row);
      if (focus) { inp.focus(); inp.select(); }
      show();
    }
    start.forEach(function (x) { addDay(x); });
    return h('div', { 'class': 'pd-calc' }, [
      h('p', { 'class': 'wk-head', text: 'Hours each day you worked' }),
      list,
      h('button', { 'class': 'linkbtn small', type: 'button', id: 'wk-add', text: '+ Add a day', onclick: function () { addDay(inc.shift_hours, true); } }),
      out,
      h('div', { 'class': 'form-actions' }, [
        h('button', { 'class': 'btn', type: 'button', text: 'Save', onclick: function () {
          var sh = read();
          if (!sh.length) return showError(new Error('Add the hours for each day you worked.'));
          WORK_OPEN = null; delete PAY.mode[payKey(p)];
          api('PUT', '/api/paychecks', { income_id: inc.id, payday: p.date, shifts: sh }).then(function (r) {
            return load().then(function () { toast('About ' + money(r.net) + ' take-home on ' + shortDate(p.date) + '.'); });
          }).catch(showError);
        } }),
        p.estimate ? h('button', { 'class': 'btn ghost', type: 'button', text: 'Clear hours', onclick: function () {
          WORK_OPEN = null; save('DELETE', '/api/paychecks/' + inc.id + '/' + p.date); } }) : null
      ])
    ]);
  }

  function payCard(mv, putMonth, mField) {
    var box = h('div', { 'class': 'paycard' }), got = S.overview.received || [], used = {};
    function logged(name, date) {
      var r = got.filter(function (x) { return !used[x.id] && x.date === date && x.source === name; })[0];
      if (r) used[r.id] = true;
      return r;
    }
    if (!S.incomes.length) {
      box.appendChild(h('div', { 'class': 'inline-form' }, [h('button', { 'class': 'btn', type: 'button', text: 'Set up how I get paid', onclick: function () {
        INCOME_FORM = 'new'; renderView('view-setup'); var c = $('card-income'); if (c) c.scrollIntoView({ block: 'start' }); var f = $('pf-name'); if (f) f.focus(); } })]));
      box.appendChild(h('p', { 'class': 'hint', text: 'Set your pay schedule and your paydays show up on their own. Or skip it and type this month’s total below.' }));
      box.appendChild(h('div', { 'class': 'fields' }, [mField('m-p1', 'Pay this month', mv.paycheck1 !== null || mv.paycheck2 !== null ? (mv.paycheck1 || 0) + (mv.paycheck2 || 0) : null, function (n) {
        api('PUT', '/api/months/' + month, { paycheck1: n, paycheck2: null, checking_start: mv.checking_start }).then(load).catch(showError); }, { nullable: true })]));
    } else {
      var ul = h('ul', { 'class': 'paydays num' }), expected = 0;
      S.paydays.forEach(function (p) {
        var inc = S.incomes.filter(function (i) { return i.name === p.name; })[0] || {}, r = logged(p.name, p.date), id = 'pd-' + p.date + '-' + p.name.replace(/\W/g, '');
        expected += p.amount;
        var right;
        if (r) right = h('span', { 'class': 'pd-got money' }, ['Got ' + money(r.amount) + ' ', h('button', { 'class': 'linkbtn small', type: 'button', text: 'Undo', onclick: function () {
          api('DELETE', '/api/income_log/' + r.id).then(load).catch(showError); } })]);
        else {
          // the same check-in as on payday, so logging pay works one way everywhere
          right = h('span', { 'class': 'pd-log money' }, [h('span', { 'class': 'pd-exp', text: money(p.amount) }),
            h('button', { 'class': 'btn small', type: 'button', id: id, text: 'Got paid', onclick: function () { openPaySheet([p]); } })]);
        }
        var future = p.date > S.today && !r, key = p.income_id + '|' + p.date, hourly = inc.hourly_rate > 0 && !r;
        var note = p.name + (hourly ? (p.estimate ? ', ' + p.estimate.shifts.length + (p.estimate.shifts.length === 1 ? ' day, ' : ' days, ') + hoursText(p.estimate.hours) + ', about ' + money(p.amount) : ', hours not added yet')
          : inc.varies && !r ? ', about ' + money(p.amount) : '') + (future ? ' · coming up' : '');
        var li = h('li', { 'class': 'payday' + (r ? ' got' : '') + (future ? ' future' : '') }, [
          h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: dayLabel(p.date) }), h('span', { 'class': 'hint', text: note }),
            hourly ? h('button', { 'class': 'linkbtn small', type: 'button', id: 'work-' + p.date, 'aria-expanded': WORK_OPEN === key ? 'true' : 'false',
              text: WORK_OPEN === key ? 'Close' : p.estimate ? 'Change hours' : 'Work it out', onclick: function () { WORK_OPEN = WORK_OPEN === key ? null : key; renderView('view-setup'); var f = $('pd-calc-first') || document.querySelector('.wk-day input'); if (f) f.focus(); } }) : null]),
          right
        ]);
        if (hourly && WORK_OPEN === key) li.appendChild(workItOut(inc, p));
        ul.appendChild(li);
      });
      S.incomes.filter(function (i) { return i.schedule === 'irregular'; }).forEach(function (i) {
        ul.appendChild(h('li', { 'class': 'payday' }, [h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: i.name }), h('span', { 'class': 'hint', text: 'Paid by the job' })]),
          h('button', { 'class': 'btn small', type: 'button', text: 'Log a payment', onclick: function () { openAdd(); setMode('income'); } })]));
      });
      if (!S.paydays.length && !S.incomes.some(function (i) { return i.schedule === 'irregular'; })) ul.appendChild(h('li', { 'class': 'hint', text: 'No paydays this month from your schedule.' }));
      box.appendChild(ul);
      // logged income that isn't one of the paydays: a bonus, a job, side money
      var extra = got.filter(function (x) { return !used[x.id]; });
      if (extra.length) box.appendChild(h('p', { 'class': 'hint money', text: 'Other income logged: ' + extra.map(function (x) { return (x.source || 'Income') + ' ' + money(x.amount); }).join(', ') + '.' }));
      var hand = (mv.paycheck1 || 0) + (mv.paycheck2 || 0);
      if (hand) box.appendChild(h('p', { 'class': 'hint money' }, ['Also entered by hand for ' + monthName(month) + ': ' + money(hand) + '. ', h('button', { 'class': 'linkbtn small', type: 'button', text: 'Clear it',
        onclick: function () { if (window.confirm('Clear the ' + money(hand) + ' typed in by hand for ' + monthName(month) + '?')) api('PUT', '/api/months/' + month, { paycheck1: null, paycheck2: null, checking_start: mv.checking_start }).then(load).catch(showError); } })]));
      box.appendChild(viewList([['Expected from your schedule', money(expected)]], ['Take-home so far', money(S.overview.take_home)]));
    }
    box.appendChild(h('div', { 'class': 'fields mt' }, [mField('m-chk', 'Checking on the 1st', mv.checking_start, function (n) { putMonth('checking_start', n); }, { nullable: true, min: -1e9, hint: 'After you pay off your cards.' })]));
    return box;
  }

  /* Setup is a short list. Tap a row to open just that part, ready to change. */
  var SETUP_OPEN = null, SETUP_FROM = 0;
  var SETUP_PARTS = [
    ['pay', 'Pay', ['paycard', 'income']], ['categories', 'Categories and limits', ['categories']],
    ['accounts', 'Cards and accounts', ['accounts']], ['savings', 'Savings', ['savings']], ['rules', 'Auto-categorize', ['rules']]];
  function setupSummary(part) {
    var n = function (k, one, many) { return k + ' ' + (k === 1 ? one : many); };
    if (part === 'pay') {
      var inc = S.incomes[0];
      if (!inc) return 'Not set up yet';
      var how = (SCHEDULES.filter(function (x) { return x[0] === inc.schedule; })[0] || [0, ''])[1].replace(' (bi-weekly)', '').replace(' (irregular)', '');
      return how + (inc.schedule === 'irregular' ? '' : ', ' + (inc.varies ? 'about ' : '') + money(inc.amount)) + (S.incomes.length > 1 ? ' + ' + (S.incomes.length - 1) + ' more' : '');
    }
    if (part === 'categories') {
      var cs = S.categories.filter(function (c) { return c.counts; });
      return n(cs.length, 'category', 'categories') + ', ' + money(cs.reduce(function (a, c) { return a + c.monthly_limit; }, 0)) + ' a month';
    }
    if (part === 'accounts') {
      var cards = S.accounts.filter(function (a) { return a.kind === 'credit'; }).length, other = S.accounts.filter(function (a) { return a.kind === 'checking' || a.kind === 'cash'; }).length;
      return n(cards, 'card', 'cards') + ', ' + n(other, 'other account', 'other accounts');
    }
    if (part === 'savings') {
      var pots = savingsAccounts();
      return pots.length ? n(pots.length, 'account', 'accounts') + ', ' + money(pots.reduce(function (a, p) { return a + p.balance; }, 0)) : 'None yet';
    }
    return S.rules.length ? n(S.rules.length, 'rule', 'rules') + ' that sort purchases for you' : 'No rules yet';
  }
  function openSetupPart(key) { SETUP_OPEN = key; renderView('view-setup'); window.scrollTo(0, 0); var b = $('setupBack'); if (b) b.focus(); }
  function renderSetup(t) {
    var root = $('setupRoot'); clear(root);
    $('h-setup').textContent = SETUP_OPEN ? SETUP_PARTS.filter(function (p) { return p[0] === SETUP_OPEN; })[0][1] : 'Setup';
    if (!SETUP_OPEN) {
      var list = h('ul', { 'class': 'setup-list' });
      SETUP_PARTS.forEach(function (p) {
        var b = h('button', { type: 'button', 'class': 'setup-row', id: 'setup-' + p[0], onclick: function () { openSetupPart(p[0]); } }, [
          h('span', { 'class': 'setup-main' }, [h('span', { 'class': 'setup-title', text: p[1] }), h('span', { 'class': 'setup-sum money', text: setupSummary(p[0]) })]),
          s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })]);
        b.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
        list.appendChild(h('li', {}, [b]));
      });
      root.appendChild(h('section', { 'class': 'panel setup-panel', 'aria-label': 'Setup' }, [list]));
      root.appendChild(h('section', { 'class': 'panel' }, [h('div', { 'class': 'setup-guide' }, [
        h('span', {}, [h('strong', { text: 'Update balances' }), h('span', { 'class': 'hint', text: 'Checking, savings and cards in one go. Handy on the 1st or after a statement.' })]),
        h('button', { 'class': 'btn ghost', type: 'button', id: 'checkin-open', text: 'Update', onclick: openCheckin })])]));
      root.appendChild(h('section', { 'class': 'panel' }, [h('div', { 'class': 'setup-guide' }, [
        h('span', {}, [h('strong', { text: 'Setup guide' }), h('span', { 'class': 'hint', text: 'Rebuild your limits from your pay and a starting style. Nothing changes until you press Finish.' })]),
        h('button', { 'class': 'btn ghost', type: 'button', id: 'guideAgain', text: 'Run it', onclick: showGuide })])]));
      return;
    }
    root.appendChild(h('button', { 'class': 'plan-back', type: 'button', id: 'setupBack', text: '\u2039 Setup', onclick: function () { var k = SETUP_OPEN; SETUP_OPEN = null; renderView('view-setup'); var r = $('setup-' + k); if (r) r.focus(); } }));
    var want = SETUP_PARTS.filter(function (p) { return p[0] === SETUP_OPEN; })[0][2];
    function section(title, lede, content, view, key) {
      if (want.indexOf(key) < 0) return;
      view = null;   // an open part is always ready to change
      var editing = !view || EDITING[key];
      var head = want.length > 1 ? h('div', { 'class': 'card-head' }, [h('h2', { text: title })]) : null;   // one card: the page title says it
      var sec = h('section', { 'class': 'panel', id: key ? 'card-' + key : null, 'aria-label': title }, [head]);
      if (editing && lede) sec.appendChild(h('p', { 'class': 'lede', text: lede }));
      sec.appendChild(editing ? content : view);
      root.appendChild(sec);
    }
    function orNot(c) { return c === null || c === undefined ? 'Not set' : money(c); }
    var mv = S.month_values, st = S.settings, name = monthName(month);
    function putMonth(k, v) { var b = { paycheck1: mv.paycheck1, paycheck2: mv.paycheck2, checking_start: mv.checking_start }; b[k] = v; save('PUT', '/api/months/' + month, b); }
    function putSettings(k, v) { var b = {}; Object.keys(st).forEach(function (x) { b[x] = st[x]; }); b[k] = v; save('PUT', '/api/settings', b); }
    function mField(id, label, cents, onSet, o) { o = o || {}; return labeled(id, label, moneyInput(id, cents, onSet, o), o.hint); }

    section('Pay in ' + name, S.incomes.length ? 'Your paydays this month, from your pay schedule below. Tap Got paid when a check lands, and fix the amount if it was different.'
      : 'Tell the app how you get paid and your paydays show up here.', payCard(mv, putMonth, mField), null, 'paycard');
    // One row per account: what's in it now, then the goal. Planned savings sits on its own row.
    section('Income', null, incomeCard(), null, 'income');
    var pots = savingsAccounts(), potKinds = [['hysa', 'Savings account'], ['emergency', 'Emergency fund']];
    var potBody = h('tbody');
    pots.forEach(function (a) {
      potBody.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Name' }, [textInput('pot-name-' + a.id, a.name, function (v) { put('accounts', a, { name: v }); }, { aria: 'Savings name' })]),
        h('td', { 'data-label': 'Type' }, [selectInput('pot-kind-' + a.id, potKinds, a.kind, function (v) { put('accounts', a, { kind: v }); }, a.name + ' type')]),
        h('td', { 'data-label': 'In it now' }, [moneyInput('pot-bal-' + a.id, a.balance, function (n) { put('accounts', a, { balance: n }); }, { aria: a.name + ' balance', cls: 'w-amt' })]),
        h('td', { 'data-label': 'Goal' }, [moneyInput('pot-goal-' + a.id, a.goal, function (n) { put('accounts', a, { goal: n }); }, { aria: a.name + ' goal', cls: 'w-amt' })]),
        h('td', {}, [rmButton(a.name, '/api/accounts/' + a.id)])
      ]));
    });
    var pn = h('input', { type: 'text', id: 'pot-new-name', maxlength: '60', placeholder: 'e.g. High-yield savings', 'aria-label': 'New savings name' });
    var pk = selectInput('pot-new-kind', potKinds, 'hysa', function () {}, 'New savings type');
    var pb = h('input', { 'class': 'cell w-amt', type: 'text', id: 'pot-new-bal', inputmode: 'decimal', 'aria-label': 'In it now' });
    var pg = h('input', { 'class': 'cell w-amt', type: 'text', id: 'pot-new-goal', inputmode: 'decimal', 'aria-label': 'Goal' });
    potBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}, [pn]), h('td', {}, [pk]), h('td', {}, [pb]), h('td', {}, [pg]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', text: 'Add', onclick: function () {
        var b = pb.value.trim() ? toCents(pb.value.replace(/[$,]/g, '')) : 0, gl = pg.value.trim() ? toCents(pg.value.replace(/[$,]/g, '')) : 0;
        if (!pn.value.trim() || !isFinite(b) || !isFinite(gl)) return showError(new Error('A savings account needs a name. Balance and goal are optional.'));
        save('POST', '/api/accounts', { name: pn.value.trim(), kind: pk.value, csv_negative_is_spend: true, balance: b, goal: gl });
      } })])]));
    section('Savings', 'What\u2019s in each savings account, with an optional goal. If you buy something with savings, it comes out of that account and doesn\u2019t count against your monthly budget.',
      h('div', {}, [h('table', { 'class': 'tbl num' }, [h('thead', {}, [h('tr', {}, [h('th', { text: 'Name' }), h('th', { text: 'Type' }), h('th', { text: 'In it now' }), h('th', { text: 'Goal' }),
        h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), potBody]),
        h('div', { 'class': 'fields mt' }, [mField('s-plan', 'Planned savings each month', st.plan, function (n) { putSettings('plan', n); })])]),
      h('div', {}, [pots.length ? viewList(pots.map(function (a) { return [a.name, money(a.balance) + (a.goal ? ' of ' + money(a.goal) : '')]; })) : h('p', { 'class': 'hint', text: 'No savings accounts yet. Press Edit to add one, like a high-yield account or an emergency fund.' }),
        viewList([['Planned savings each month', money(st.plan)]])]), 'savings');

    // categories: one card each. Name, the limit with - and + buttons, and two switches.
    var catBody = h('div', { 'class': 'cat-cards' }), STEP = 1000;   // the buttons move the limit $10 at a time
    S.categories.forEach(function (c) {
      var dot = h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' }); if (c.counts) dot.style.background = 'var(' + catVar(c.id) + ')';
      var lim = moneyInput('cat-lim-' + c.id, c.monthly_limit, function (n) { put('categories', c, { monthly_limit: n }); }, { aria: c.name + ' monthly limit', cls: 'cat-lim' });
      function nudge(d) { return function () { var n = Math.max(0, (toCents(lim.value) || 0) + d); put('categories', c, { monthly_limit: n }); }; }
      function pill(id, on, label, info, change) {
        return h('span', { 'class': 'cat-pill-wrap' }, [h('button', { 'class': 'cat-pill', type: 'button', id: id, 'aria-pressed': on ? 'true' : 'false',
          onclick: function () { change(!on); } }, [on ? '✓ ' : '', label]), info ? infoBtn(info) : null]);
      }
      catBody.appendChild(h('div', { 'class': 'cat-card', 'data-id': c.id }, [
        h('div', { 'class': 'cat-top' }, [dot,
          textInput('cat-name-' + c.id, c.name, function (v) { put('categories', c, { name: v }); }, { aria: 'Category name' }),
          rmButton(c.name, '/api/categories/' + c.id),
          h('button', { 'class': 'grip', type: 'button', id: 'grip-categories-' + c.id, 'data-id': c.id, 'aria-label': 'Move ' + c.name + '. Drag, or use the up and down arrow keys.' }, [gripIcon()])]),
        !c.counts ? null : h('div', { 'class': 'cat-limit' }, [h('label', { 'for': 'cat-lim-' + c.id, text: 'Monthly limit' }),
          h('div', { 'class': 'stepper' }, [
            h('button', { 'class': 'step-btn', type: 'button', text: '−', 'aria-label': 'Lower the ' + c.name + ' limit by ' + money(STEP), onclick: nudge(-STEP) }), lim,
            h('button', { 'class': 'step-btn', type: 'button', text: '+', 'aria-label': 'Raise the ' + c.name + ' limit by ' + money(STEP), onclick: nudge(STEP) })])]),
        h('div', { 'class': 'cat-pills' }, [
          pill('cat-cnt-' + c.id, !!c.counts, 'Counts as spending', null, function (v) { put('categories', c, { counts: v }); }),
          c.counts ? pill('cat-roll-' + c.id, !!c.rollover, 'Rolls over', 'Rolls over', function (v) { put('categories', c, { rollover: v }); }) : null])
      ]));
    });
    var cn = h('input', { type: 'text', id: 'cat-new-name', maxlength: '60', placeholder: 'Category name', 'aria-label': 'New category name' });
    var cl = h('input', { 'class': 'cell cat-lim', type: 'text', id: 'cat-new-lim', inputmode: 'decimal', placeholder: '0.00', 'aria-label': 'New category limit' });
    var addCard = h('div', { 'class': 'cat-card cat-new' }, [
      h('div', { 'class': 'cat-top' }, [h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' }), cn]),
      h('div', { 'class': 'cat-limit' }, [h('label', { 'for': 'cat-new-lim', text: 'Monthly limit' }), cl]),
      h('div', { 'class': 'cat-pills' }, [h('button', { 'class': 'btn', type: 'button', id: 'cat-new-add', text: 'Add', onclick: function () {
        var lim = cl.value.trim() ? toCents(cl.value) : 0;
        if (!cn.value.trim() || !isFinite(lim) || lim < 0) return showError(new Error('A new category needs a name and a limit of zero or more.'));
        save('POST', '/api/categories', { name: cn.value.trim(), monthly_limit: lim, counts: true });
      } })])]);
    var more = h('button', { 'class': 'cat-more', type: 'button', text: '+ Add another', onclick: function () { addCard.hidden = false; more.hidden = true; cn.focus(); } });
    addCard.hidden = S.categories.length > 0; more.hidden = !addCard.hidden;
    section('Categories and monthly limits', 'Drag to reorder.',
      h('div', {}, [sortable(catBody, 'categories'), addCard, more]),
      viewList(S.categories.map(function (c) {
        return c.counts ? [c.rollover ? h('span', {}, [c.name, ' ', h('span', { 'class': 'badge', text: 'Rolls over' })]) : c.name, money(c.monthly_limit)]
          : [h('span', {}, [c.name, ' ', h('span', { 'class': 'badge', text: 'Not counted' })]), '—', 'muted'];
      }), ['Total each month', money(t.budget)]), 'categories');

    // rules
    var ruleBody = h('tbody');
    S.rules.forEach(function (r) {
      ruleBody.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Store name contains' }, [textInput('rule-pat-' + r.id, r.pattern, function (v) { put('rules', r, { pattern: v }); }, { aria: 'Rule text' })]),
        h('td', { 'data-label': 'Category' }, [selectInput('rule-cat-' + r.id, catItems(), r.category_id, function (v) { put('rules', r, { category_id: +v }); }, 'Category for ' + r.pattern)]),
        h('td', {}, [rmButton('rule ' + r.pattern, '/api/rules/' + r.id)])
      ]));
    });
    var rp = h('input', { type: 'text', id: 'rule-new-pat', maxlength: '60', placeholder: 'e.g. costco gas', 'aria-label': 'New rule text' });
    var rc = selectInput('rule-new-cat', catItems(), '', function () {}, 'New rule category');
    ruleBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}, [rp]), h('td', {}, [rc]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'rule-new-add', text: 'Add', onclick: function () {
        if (!rp.value.trim()) return showError(new Error('Type the text a store name should contain.'));
        save('POST', '/api/rules', { pattern: rp.value.trim(), category_id: +rc.value });
      } })])]));
    var ruleView = h('div', {}, [h('p', { 'class': 'lede', text: 'When a store name has one of these words, the purchase gets that category. One you pick yourself always wins.' })]);
    S.categories.forEach(function (c) {
      var pats = S.rules.filter(function (r) { return r.category_id === c.id; }).map(function (r) { return r.pattern; });
      if (pats.length) ruleView.appendChild(h('p', { 'class': 'rulegroup' }, [h('strong', { text: c.name }), h('span', { text: pats.join(', ') })]));
    });
    if (!S.rules.length) ruleView.appendChild(h('p', { 'class': 'hint', text: 'No rules yet.' }));
    section('Category rules', 'When a store name contains this text, the purchase gets that category on its own. If two rules match, the lower one wins. A category you pick yourself always wins.',
      h('table', { 'class': 'tbl' }, [h('thead', {}, [h('tr', {}, [h('th', { text: 'Store name contains' }), h('th', { text: 'Category' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), ruleBody]),
      ruleView, 'rules');

    // accounts
    var acBody = h('tbody');
    var kinds = [['credit', 'Credit card'], ['checking', 'Checking'], ['cash', 'Cash']];
    S.accounts.filter(function (a) { return a.kind !== 'emergency' && a.kind !== 'hysa'; }).forEach(function (a) {
      acBody.appendChild(h('tr', { 'data-id': a.id }, [
        grip('accounts', a.id, a.name),
        h('td', { 'data-label': 'Account' }, [textInput('acct-name-' + a.id, a.name, function (v) { put('accounts', a, { name: v }); }, { aria: 'Account name' })]),
        h('td', { 'data-label': 'Type' }, [selectInput('acct-kind-' + a.id, kinds, a.kind, function (v) { put('accounts', a, { kind: v }); }, a.name + ' type')]),
        h('td', { 'data-label': 'Color' }, [colorSelect('acct-color-' + a.id, a.color, function (v) { put('accounts', a, { color: v || null }); }, a.name + ' color')]),
        h('td', { 'data-label': 'Credit limit' }, [a.kind === 'credit'
          ? moneyInput('acct-limit-' + a.id, a.credit_limit, function (n) { put('accounts', a, { credit_limit: n > 0 ? n : 0 }); }, { aria: a.name + ' credit limit', cls: 'w-amt' })
          : h('span', { 'class': 'muted', text: '\u2014' })]),
        h('td', {}, [rmButton(a.name, '/api/accounts/' + a.id)])
      ]));
    });
    var an = h('input', { type: 'text', id: 'acct-new-name', maxlength: '60', placeholder: 'New account', 'aria-label': 'New account name' });
    var ak = selectInput('acct-new-kind', kinds, 'credit', function () {}, 'New account type');
    var al = h('input', { 'class': 'cell w-amt', type: 'text', id: 'acct-new-limit', inputmode: 'decimal', placeholder: 'Limit', 'aria-label': 'New card credit limit (optional)' });
    acBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}), h('td', {}, [an]), h('td', {}, [ak]), h('td', {}), h('td', {}, [al]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'acct-new-add', text: 'Add', onclick: function () {
        if (!an.value.trim()) return showError(new Error('A new account needs a name.'));
        var lim = al.value.trim() ? toCents(al.value.replace(/[$,]/g, '')) : 0;
        if (!isFinite(lim) || lim < 0) return showError(new Error('The credit limit needs to be a number.'));
        save('POST', '/api/accounts', { name: an.value.trim(), kind: ak.value, csv_negative_is_spend: true, credit_limit: ak.value === 'credit' ? lim : 0 });
      } })])]));
    var kindName = { credit: 'Credit card', checking: 'Checking', cash: 'Cash', emergency: 'Emergency fund', hysa: 'Savings account' };
    section('Cards and accounts', 'Drag to reorder. This is the order they show in "Paid with".',
      h('table', { 'class': 'tbl' }, [h('thead', {}, [h('tr', {}, [h('th', {}, [h('span', { 'class': 'sr-only', text: 'Order' })]), h('th', { text: 'Account' }), h('th', { text: 'Type' }), h('th', { text: 'Color' }), h('th', { text: 'Credit limit' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), sortable(acBody, 'accounts')]),
      viewList((function () { var cc = cardColors(S.accounts); return S.accounts.filter(function (a) { return a.kind !== 'emergency' && a.kind !== 'hysa'; }).map(function (a) {
        var dot = h('span', { 'class': 'sw-dot', 'aria-hidden': 'true' }); dot.style.background = cc[a.id];
        return [h('span', { 'class': 'acct-name' }, [dot, a.name]), kindName[a.kind] + (a.kind === 'credit' && a.credit_limit ? ', ' + money(a.credit_limit) + ' limit' : '')]; }); })()), 'accounts');
  }

  /* ---------- settings page: appearance (static markup), your account, people ---------- */
  function renderSettings() {
    ['prefsRoot', 'budgetRoot', 'accountRoot', 'peopleRoot', 'dataRoot'].forEach(function (id) { clear($(id)); });
    renderPrefs($('prefsRoot')); renderBudgetPrefs($('budgetRoot'));
    renderAccount($('accountRoot')); renderPeople($('peopleRoot')); renderData($('dataRoot'));
    addReveal($('view-settings'));
    layoutSettings();
  }
  /* Settings is a short list, like Setup. Tap a row to open just that part. */
  var SETTINGS_OPEN = null;
  var SETTINGS_PARTS = [['lookRoot', 'App appearance', 'Theme, colors and text size'], ['prefsRoot', 'Preferences', 'Start tab, card and extra tools'],
    ['budgetRoot', 'Budget', 'Currency and limit warnings'], ['accountRoot', 'Account', 'Name, password and two-step sign-in'],
    ['peopleRoot', 'People and sharing', 'Invite someone and manage who can use the budget'], ['dataRoot', 'Your data', 'Download a copy and backups']];
  function layoutSettings() {
    var parts = SETTINGS_PARTS.filter(function (p) { return p[0] !== 'peopleRoot' || $('peopleRoot').firstChild; });
    if (SETTINGS_OPEN && !parts.some(function (p) { return p[0] === SETTINGS_OPEN; })) SETTINGS_OPEN = null;
    var list = $('settingsList'); clear(list);
    var ul = h('ul', { 'class': 'setup-list' });
    parts.forEach(function (p) {
      var b = h('button', { type: 'button', 'class': 'setup-row', id: 'settings-' + p[0], onclick: function () { openSettingsPart(p[0]); } }, [
        h('span', { 'class': 'setup-main' }, [h('span', { 'class': 'setup-title', text: p[1] }), h('span', { 'class': 'setup-sum', text: p[2] })]),
        s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })]);
      b.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
      ul.appendChild(h('li', {}, [b]));
    });
    list.appendChild(ul);
    list.hidden = !!SETTINGS_OPEN;
    $('settingsBack').hidden = !SETTINGS_OPEN;
    SETTINGS_PARTS.forEach(function (p) { $(p[0]).hidden = SETTINGS_OPEN !== p[0]; $(p[0]).classList.add('solo'); });
    $('h-settings').textContent = SETTINGS_OPEN ? parts.filter(function (p) { return p[0] === SETTINGS_OPEN; })[0][1] : 'Settings';
  }
  function openSettingsPart(id) {
    SETTINGS_OPEN = id; layoutSettings(); window.scrollTo(0, 0); $('settingsBack').focus();
  }
  function prefSelect(id, label, items, value, onSet, hint) {
    return h('div', {}, [h('label', { 'for': id, text: label }), selectInput(id, items, value, onSet, label),
      hint ? h('p', { 'class': 'hint', text: hint }) : null]);
  }
  function renderPrefs(root) {
    var p = SESSION.user.prefs, msg = h('p', { 'class': 'status', id: 'prefsMsg', role: 'status', 'aria-live': 'polite' });
    function set(k, v) { var c = {}; c[k] = v; savePrefs(c, null).then(function () { render(); setMsg('prefsMsg', 'Saved.', false); }).catch(showError); }
    root.appendChild(cardHead('h-prefs', 'Preferences'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Just for you. Other people in your household keep their own.' }));
    root.appendChild(h('div', { 'class': 'fields' }, [
      prefSelect('pref-start', 'Open on', [['overview', 'Overview'], ['purchases', 'Purchases'], ['bills', 'Bills and subscriptions'], ['reports', 'Reports']], p.start === 'subscriptions' ? 'bills' : p.start,
        function (v) { set('start', v); }, 'The tab you see when the app opens.'),
      prefSelect('pref-card', 'Default \u201cPaid with\u201d', [['0', 'The last one I used']].concat(acctItems()), String(p.card || 0),
        function (v) { set('card', +v); }, 'Picked for you in Add a purchase.'),
      prefSelect('pref-cents', 'Amounts', [['1', 'Show cents'], ['0', 'Round to whole dollars']], p.cents === false ? '0' : '1',
        function (v) { set('cents', v === '1'); }),
      prefSelect('pref-privacy', 'Hide amounts', [['0', 'Off'], ['1', 'Blur until tapped']], p.privacy ? '1' : '0',
        function (v) { set('privacy', v === '1'); }, 'For checking your budget around other people.')
    ]));
    root.appendChild(h('fieldset', { 'class': 'tools-pick' }, [h('legend', { text: 'Extra tools' }),
      h('p', { 'class': 'hint', text: 'Turn on the ones you use.' })].concat(TOOL_NAMES.map(function (x) {
        var cb = h('input', { type: 'checkbox', id: 'tool-' + x[0] });
        cb.checked = toolOn(x[0]);
        cb.addEventListener('change', function () {
          set('tools', TOOL_NAMES.filter(function (y) { return y[0] === x[0] ? cb.checked : toolOn(y[0]); }).map(function (y) { return y[0]; }));
        });
        return h('label', { 'class': 'check' }, [cb, document.createTextNode(x[1])]);
      }))));
    root.appendChild(msg);
  }
  var CURRENCY_NAMES = [['USD', 'US dollar ($)'], ['CAD', 'Canadian dollar'], ['EUR', 'Euro (\u20ac)'], ['GBP', 'British pound (\u00a3)'],
    ['AUD', 'Australian dollar'], ['NZD', 'New Zealand dollar'], ['MXN', 'Mexican peso'], ['JPY', 'Japanese yen (\u00a5)'],
    ['CHF', 'Swiss franc'], ['SEK', 'Swedish krona']];
  function renderBudgetPrefs(root) {
    var st = S.settings, viewer = SESSION.user.role === 'viewer';
    function save(c) {
      var b = { currency: st.currency || 'USD', warn_at: st.warn_at || 85 };
      Object.keys(c).forEach(function (k) { b[k] = c[k]; });
      api('PUT', '/api/budget-prefs', b).then(load).then(function () { setMsg('budgetMsg', 'Saved.', false); }).catch(showError);
    }
    root.appendChild(cardHead('h-budgetprefs', 'Budget'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Shared by everyone in ' + SESSION.user.household + '.' }));
    var cur = prefSelect('bp-currency', 'Currency', CURRENCY_NAMES, st.currency || 'USD', function (v) { save({ currency: v }); },
      'Changes how amounts are shown. It doesn\u2019t convert anything.');
    var warn = prefSelect('bp-warn', 'Warn me at', [75, 80, 85, 90, 95, 100].map(function (n) { return [String(n), n + '% of a limit']; }),
      String(st.warn_at || 85), function (v) { save({ warn_at: +v }); }, 'A category bar turns amber at this point.');
    if (viewer) [cur, warn].forEach(function (d) { d.querySelector('select').disabled = true; });
    root.appendChild(h('div', { 'class': 'fields' }, [cur, warn]));
    root.appendChild(h('p', { 'class': 'status', id: 'budgetMsg', role: 'status', 'aria-live': 'polite' }));
  }
  function renderData(root) {
    root.appendChild(cardHead('h-data', 'Your data'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Everything stays on your own server. Download a full copy any time, to keep or to move somewhere else.' }));
    root.appendChild(h('a', { 'class': 'btn ghost', href: '/api/export', download: '', text: 'Download a copy (JSON)' }));
    root.appendChild(deleteBox());
    if (!S.admin) return;
    var line = h('p', { 'class': 'hint mt-s', text: 'Checking backups\u2026' });
    root.appendChild(line);
    var enc = h('p', { 'class': 'enc-line' });
    root.appendChild(enc);
    api('GET', '/api/admin/backups').then(function (b) {
      line.textContent = !b.enabled ? 'Automatic backups are turned off (BACKUP_DIR is empty).'
        : b.latest ? 'Automatic backups: the last one ran ' + b.latest + '. ' + b.count + ' kept.' : 'Automatic backups are on. The first one runs within the hour.';
      clear(enc);
      if (b.encrypted) {
        enc.appendChild(h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }));
        enc.appendChild(document.createTextNode('Encrypted on disk. The database and its backups can\u2019t be read without the key file, so keep a copy of that file somewhere safe.' +
          (b.plain_copies ? ' ' + b.plain_copies + (b.plain_copies === 1 ? ' older unencrypted copy is' : ' older unencrypted copies are') + ' still in the backups folder; delete ' + (b.plain_copies === 1 ? 'it' : 'them') + ' once everything looks right.' : '')));
      } else enc.appendChild(document.createTextNode('Not encrypted on disk. Set BUDGET_KEY_FILE on the server to turn it on.'));
      enc.className = 'enc-line ' + (b.encrypted ? 'on' : 'off');
    }).catch(function () { line.textContent = ''; });
  }

  /* Deleting data. One choice open at a time; the big ones ask for the household name, and
     anything that signs you out asks for your password too. */
  var DEL_OPEN = null;
  function deleteBox() {
    var box = h('div', { 'class': 'del-box', id: 'delBox' }), viewer = SESSION.user.role === 'viewer', house = SESSION.user.household;
    function redraw() { var old = $('delBox'); if (old) old.replaceWith(deleteBox()); }
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var choices = [];
    if (!viewer) {
      choices.push(['month', 'Remove a month', 'That month\u2019s purchases, logged pay, hours and card payments.']);
      choices.push(['history', 'Start over', 'Clears every purchase and all history. Your pay, cards, categories and bills stay.']);
    }
    if (SESSION.user.is_admin) choices.push(['house', 'Delete this household', 'Everything in ' + house + ', and everyone\u2019s login in it.']);
    choices.push(['me', 'Delete my login', 'Just your account. The budget stays for the others in ' + house + '.']);
    box.appendChild(h('h3', { 'class': 'del-h', text: 'Delete data' }));
    choices.forEach(function (c) {
      var open = DEL_OPEN === c[0];
      var row = h('div', { 'class': 'del-row' + (open ? ' open' : '') }, [
        h('div', { 'class': 'del-top' }, [h('span', { 'class': 'del-txt' }, [h('strong', { text: c[1] }), h('span', { 'class': 'hint', text: c[2] })]),
          h('button', { 'class': 'btn ghost small', type: 'button', 'aria-expanded': open ? 'true' : 'false', text: open ? 'Cancel' : c[0] === 'month' ? 'Remove' : 'Delete',
            onclick: function () { DEL_OPEN = open ? null : c[0]; redraw(); var f = $('del-first'); if (f) f.focus(); } })])]);
      if (open) row.appendChild(deleteForm(c[0], house, msg, redraw));
      box.appendChild(row);
    });
    box.appendChild(msg);
    return box;
  }
  function deleteForm(kind, house, msg, redraw) {
    var form = h('div', { 'class': 'del-form' }), parts = [];
    var typed = h('input', { type: 'text', id: kind === 'month' ? 'del-x' : 'del-first', autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' });
    var pass = h('input', { type: 'password', id: kind === 'me' ? 'del-first' : 'del-pass', autocomplete: 'current-password' });
    var pick = h('input', { type: 'month', id: 'del-first', value: month, max: S.today.slice(0, 7) });
    function fail(e) { setMsgEl(msg, plain(e), true); }
    function gone(text) { DEL_OPEN = null; notice(text); start(); }   // signed out: back to the sign-in page
    if (kind === 'month') parts.push(labeled('del-first', 'Which month', pick));
    if (kind === 'history' || kind === 'house') parts.push(labeled('del-first', 'Type ' + house + ' to confirm', typed));
    if (kind === 'house' || kind === 'me') parts.push(labeled(kind === 'me' ? 'del-first' : 'del-pass', 'Your password', pass));
    parts.push(h('p', { 'class': 'hint', text: 'This can\u2019t be undone. The daily backups keep a copy for up to 14 days, then it\u2019s gone for good.' }));
    var label = { month: 'Remove this month', history: 'Start over', house: 'Delete household', me: 'Delete my login' }[kind];
    parts.push(h('div', { 'class': 'del-actions' }, [
      h('a', { 'class': 'btn ghost small', href: '/api/export', download: '', text: 'Download a copy first' }),
      h('button', { 'class': 'btn danger', type: 'button', text: label, onclick: function () {
        if (kind === 'month') {
          if (!/^\d{4}-\d{2}$/.test(pick.value)) return setMsgEl(msg, 'Pick a month.', true);
          var name = monthName(pick.value);
          if (!window.confirm('Remove everything logged in ' + name + '? This can\u2019t be undone.')) return;
          return api('POST', '/api/data/remove-month', { month: pick.value }).then(function (r) {
            DEL_OPEN = null; return load().then(function () { notice('Removed ' + name + (r.purchases ? ', including ' + r.purchases + (r.purchases === 1 ? ' purchase.' : ' purchases.') : '.')); });
          }).catch(fail);
        }
        if (kind === 'history') return api('POST', '/api/data/start-over', { confirm: typed.value }).then(function () {
          DEL_OPEN = null; return load().then(function () { notice('All purchases and history are cleared. Your setup is still here.'); });
        }).catch(fail);
        if (kind === 'house') return api('POST', '/api/admin/delete-household', { confirm: typed.value, password: pass.value }).then(function () { gone(house + ' is deleted.'); }).catch(fail);
        return api('POST', '/api/me/delete', { password: pass.value }).then(function () { gone('Your login is deleted.'); }).catch(fail);
      } })]));
    parts.forEach(function (p) { form.appendChild(p); });
    addReveal(form);
    return form;
  }

  /* ---------- your account and people (admin) ---------- */
  function pwInput(id, label, auto) {
    return labeled(id, label, h('input', { type: 'password', id: id, autocomplete: auto || 'new-password', maxlength: '256' }));
  }
  var ROLE_NAMES = [['admin', 'Admin'], ['editor', 'Can edit'], ['viewer', 'View only']];
  var ROLE_HINT = { admin: 'Can change everything, including people.', editor: 'Can add purchases and change the budget.', viewer: 'Can look, but not change anything.' };
  function cardHead(id, title, extra) { return h('div', { 'class': 'card-head' }, [h('h2', { id: id, text: title }), extra || null]); }

  function renderAccount(root) {
    var u = SESSION.user, pw = SESSION.mode === 'password';
    root.appendChild(cardHead('h-account', 'Account info'));
    root.appendChild(h('div', { 'class': 'me' }, [avatar(u, 'big'), h('div', {}, [
      h('div', { 'class': 'me-name', text: displayName(u) }),
      h('div', { 'class': 'hint', text: 'Signed in as ' + u.username + ' · ' + u.household + ' · ' + (ROLE_NAMES.filter(function (r) { return r[0] === u.role; })[0] || ['', ''])[1] })])]));

    // name
    var nameMsg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var nameIn = h('input', { type: 'text', id: 'me-name', maxlength: '40', value: u.prefs.name || '', placeholder: u.username, autocomplete: 'name' });
    var nameBtn = h('button', { 'class': 'btn ghost', type: 'button', text: 'Save name', onclick: function () {
      savePrefs({ name: nameIn.value }, null).then(function () { render(); setMsgEl($('me-name-msg'), 'Saved.', false); }).catch(function (e) { setMsgEl(nameMsg, plain(e), true); });
    } });
    nameMsg.id = 'me-name-msg';
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Display name' }),
      h('div', { 'class': 'inline-form' }, [labeled('me-name', 'Name shown in the app', nameIn), h('div', {}, [nameBtn])]),
      h('p', { 'class': 'hint', text: 'Leave blank to use your username.' }), nameMsg]));

    // icon
    var icons = h('div', { 'class': 'icon-choices', role: 'radiogroup', 'aria-label': 'Profile icon color' });
    Object.keys(ICON_COLORS).forEach(function (k) {
      var on = (u.prefs.icon || 'accent') === k;
      icons.appendChild(h('button', { type: 'button', role: 'radio', 'aria-checked': on ? 'true' : 'false', 'class': 'icon-choice', title: ICON_COLORS[k],
        'aria-label': ICON_COLORS[k], onclick: function () { savePrefs({ icon: k }, null).then(render).catch(showError); } },
        [h('span', { 'class': 'avatar', 'data-icon': k, 'aria-hidden': 'true', text: displayName(u).charAt(0).toUpperCase() })]));
    });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Profile icon' }), icons]));

    // password
    if (!pw) return;
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var btn = h('button', { 'class': 'btn ghost', type: 'button', text: 'Change password' });
    btn.addEventListener('click', function () {
      var cur = $('me-cur').value, nw = $('me-new').value;
      if (nw.length < 10) return setMsgEl(msg, 'The new password needs at least 10 characters.', true);
      if (nw !== $('me-new2').value) return setMsgEl(msg, 'The new passwords don’t match.', true);
      api('POST', '/api/password', { current: cur, new: nw }).then(function () {
        $('me-cur').value = $('me-new').value = $('me-new2').value = '';
        setMsgEl(msg, 'Password changed. Your other devices are signed out.', false);
      }).catch(function (e) { setMsgEl(msg, plain(e), true); });
    });
    var outMsg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var out = h('button', { 'class': 'btn ghost', type: 'button', text: 'Sign out other devices', onclick: function () {
      api('POST', '/api/me/sign-out-others', {}).then(function () { setMsgEl(outMsg, 'Done. Only this device is still signed in.', false); })
        .catch(function (e) { setMsgEl(outMsg, plain(e), true); });
    } });
    // your email: reset links and security alerts
    var em = h('input', { type: 'email', id: 'me-email', autocomplete: 'email', value: u.email || '', placeholder: 'you@example.com', maxlength: '254' });
    var emMsg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Email' }),
      h('p', { 'class': 'hint', text: u.email_on ? 'For password reset links and alerts, like a locked account or a changed password.'
        : 'For password reset links and security alerts. This server doesn\u2019t send email yet; an admin can turn it on.' }),
      h('div', { 'class': 'inline-form' }, [labeled('me-email', 'Email address', em), h('button', { 'class': 'btn ghost', type: 'button', text: 'Save', onclick: function () {
        api('PUT', '/api/me/email', { email: em.value.trim() }).then(function (r) { SESSION.user.email = r.email; setMsgEl(emMsg, r.email ? 'Saved.' : 'Removed.', false); })
          .catch(function (e) { setMsgEl(emMsg, plain(e), true); });
      } })]), emMsg]));
    if (pw) root.appendChild(twoStepBox());
    // recent sign-in tries, so you'd notice someone guessing
    var recent = h('ul', { 'class': 'signins' }, [h('li', { 'class': 'hint', text: 'Loading\u2026' })]);
    api('GET', '/api/me/signins').then(function (r) {
      clear(recent);
      r.signins.forEach(function (x) {
        var when = new Date(x.at * 1000), dev = deviceName(x.agent);
        recent.appendChild(h('li', { 'class': 'signin' + (x.result === 0 ? ' bad' : '') }, [
          h('span', { 'class': 'signin-what', text: x.result === 0 ? 'Wrong password or code' : x.result === 2 ? 'Unlocked by an admin' : 'Signed in' }),
          h('span', { 'class': 'hint', text: when.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + (dev ? ' \u00b7 ' + dev : '') + (x.ip ? ' \u00b7 ' + x.ip : '') })]));
      });
      if (!r.signins.length) recent.appendChild(h('li', { 'class': 'hint', text: 'No sign-ins yet.' }));
    }).catch(function () { clear(recent); });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Recent sign-ins' }),
      h('p', { 'class': 'hint', text: 'Your last 10 tries. Anything you don\u2019t recognize? Change your password.' }), recent]));
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Devices' }),
      h('p', { 'class': 'hint', text: 'Lost a phone or used a shared computer? This signs you out everywhere except here.' }),
      h('div', { 'class': 'mt-s' }, [out]), outMsg]));
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Password' }),
      h('div', { 'class': 'fields' }, [pwInput('me-cur', 'Current password', 'current-password'), pwInput('me-new', 'New password'), pwInput('me-new2', 'New password again')]),
      h('div', { 'class': 'mt' }, [btn]), msg]));
  }
  /* Two-step sign-in in Account info: off, setting up (QR code), backup codes, on. */
  var TWO = { stage: null, data: null };
  function qrSvg(rows) {   // drawn from the server's QR matrix, no HTML from the server
    var n = rows.length, q = 4, svgEl = s('svg', { viewBox: (-q) + ' ' + (-q) + ' ' + (n + 2 * q) + ' ' + (n + 2 * q), 'class': 'qr', role: 'img', 'aria-label': 'QR code for your authenticator app' });
    svgEl.appendChild(s('rect', { x: -q, y: -q, width: n + 2 * q, height: n + 2 * q, fill: '#fff' }));
    var d = '';
    rows.forEach(function (row, y) { for (var x = 0; x < row.length; x++) if (row[x] === '1') d += 'M' + x + ' ' + y + 'h1v1h-1z'; });
    svgEl.appendChild(s('path', { d: d, fill: '#000' }));
    return svgEl;
  }
  function twoStepBox() {
    var u = SESSION.user, box = h('div', { 'class': 'sub two-step', id: 'twoStep' }), msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    function redraw() { var old = $('twoStep'); if (old) old.replaceWith(twoStepBox()); }
    function withPassword(label, go) {   // a small inline password check before a sensitive change
      var pin = h('input', { type: 'password', id: 'ts-pass', autocomplete: 'current-password', 'aria-label': 'Your password' });
      var row = h('div', { 'class': 'inline-form' }, [labeled('ts-pass', 'Your password', pin), h('button', { 'class': 'btn', type: 'button', text: label, onclick: function () { go(pin.value); } })]);
      box.appendChild(row); pin.focus();
    }
    box.appendChild(h('h3', { text: 'Two-step sign-in' }));
    if (TWO.stage === 'codes') {
      box.appendChild(h('p', { 'class': 'hint', text: 'Save these backup codes somewhere safe, like your password manager. Each one works once if you can\u2019t use your phone. They won\u2019t be shown again.' }));
      box.appendChild(h('ul', { 'class': 'backup-codes num' }, TWO.data.map(function (c) { return h('li', { text: c }); })));
      box.appendChild(h('div', { 'class': 'inline-form' }, [
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Copy codes', onclick: function () {
          try { navigator.clipboard.writeText(TWO.data.join('\n')).then(function () { setMsgEl(msg, 'Copied.', false); }); } catch (e) { setMsgEl(msg, 'Select the codes and copy them.', true); } } }),
        h('button', { 'class': 'btn', type: 'button', text: 'I saved them', onclick: function () { TWO = { stage: null, data: null }; redraw(); } })]));
    } else if (TWO.stage === 'setup') {
      var d = TWO.data, code = h('input', { 'class': 'code-input', type: 'text', id: 'ts-code', inputmode: 'numeric', autocomplete: 'one-time-code', maxlength: '6' });
      box.appendChild(h('ol', { 'class': 'ts-steps' }, [
        h('li', { text: 'Open an authenticator app (Google Authenticator, 1Password, Apple Passwords or similar) and scan this code.' }),
        h('li', {}, ['On this phone? ', h('a', { href: d.uri, text: 'Add it to your authenticator app' }), '. Or type this key: ', h('code', { 'class': 'ts-key', text: d.secret.replace(/(.{4})/g, '$1 ').trim() })]),
        h('li', { text: 'Type the 6-digit code the app shows.' })]));
      box.appendChild(qrSvg(d.qr));
      box.appendChild(h('div', { 'class': 'inline-form' }, [labeled('ts-code', 'Code', code),
        h('button', { 'class': 'btn', type: 'button', text: 'Turn on', onclick: function () {
          api('POST', '/api/me/two-step/confirm', { code: code.value.trim() }).then(function (r) {
            SESSION.user.two_step = true; TWO = { stage: 'codes', data: r.backup_codes }; redraw(); toast('Two-step sign-in is on.');
          }).catch(function (e) { setMsgEl(msg, plain(e), true); });
        } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { TWO = { stage: null, data: null }; redraw(); } })]));
    } else if (u.two_step) {
      box.appendChild(h('p', { 'class': 'ts-on' }, [h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }), 'On. Signing in asks for a code from your authenticator app.']));
      box.appendChild(h('div', { 'class': 'inline-form' }, [
        h('button', { 'class': 'btn ghost', type: 'button', text: 'New backup codes', onclick: function () {
          withPassword('Make new codes', function (p) {
            api('POST', '/api/me/two-step/codes', { password: p }).then(function (r) { TWO = { stage: 'codes', data: r.backup_codes }; redraw(); })
              .catch(function (e) { setMsgEl(msg, plain(e), true); });
          }); } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Turn off', onclick: function () {
          withPassword('Turn off two-step', function (p) {
            api('POST', '/api/me/two-step/off', { password: p }).then(function () { SESSION.user.two_step = false; redraw(); toast('Two-step sign-in is off.'); })
              .catch(function (e) { setMsgEl(msg, plain(e), true); });
          }); } })]));
    } else {
      box.appendChild(h('p', { 'class': 'hint', text: 'Asks for a 6-digit code from an app on your phone when you sign in, so a stolen password isn\u2019t enough. Strongly worth it if this app can be reached from the internet.' }));
      box.appendChild(h('div', { 'class': 'mt-s' }, [h('button', { 'class': 'btn', type: 'button', text: 'Turn on two-step sign-in', onclick: function () {
        api('POST', '/api/me/two-step/start', {}).then(function (r) { TWO = { stage: 'setup', data: r }; redraw(); var c = $('ts-code'); if (c) c.focus(); })
          .catch(function (e) { setMsgEl(msg, plain(e), true); });
      } })]));
    }
    box.appendChild(msg);
    return box;
  }
  function deviceName(agent) {   // a short, friendly name for a browser's user agent
    agent = agent || '';
    var os = /iPhone/.test(agent) ? 'iPhone' : /iPad/.test(agent) ? 'iPad' : /Android/.test(agent) ? 'Android' : /Mac OS X/.test(agent) ? 'Mac' : /Windows/.test(agent) ? 'Windows' : /Linux/.test(agent) ? 'Linux' : '';
    var br = /Edg\//.test(agent) ? 'Edge' : /Firefox\//.test(agent) ? 'Firefox' : /Chrome\//.test(agent) ? 'Chrome' : /Safari\//.test(agent) ? 'Safari' : '';
    return [br, os].filter(Boolean).join(' on ') || (agent && agent.length < 40 ? agent : '');
  }
  /* Invite someone: a one-time link to share your budget or start their own. */
  var INV = { open: false, where: 'mine', role: 'editor', days: 7, link: null, addr: null };
  function inviteBox() {
    var box = h('div', { 'class': 'invite', id: 'inviteBox' });
    function redraw() { var old = $('inviteBox'); if (old) old.replaceWith(inviteBox()); }
    if (INV.link) {
      box.appendChild(h('p', { 'class': 'ts-on' }, [h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }),
        'Invite link ready. It works once, for ' + (INV.days === 1 ? '1 day.' : INV.days + ' days.')]));
      var linkIn = h('input', { type: 'text', id: 'inv-link', readonly: '', value: INV.link, 'aria-label': 'Invite link' });
      linkIn.addEventListener('focus', function () { linkIn.select(); });
      var copy = h('button', { 'class': 'btn', type: 'button', text: 'Copy link', onclick: function () {
        try { navigator.clipboard.writeText(INV.link).then(function () { copy.textContent = 'Copied'; }); } catch (e) { linkIn.select(); } } });
      var row = [copy];
      if (navigator.share) row.push(h('button', { 'class': 'btn ghost', type: 'button', text: 'Share\u2026', onclick: function () {
        navigator.share({ title: 'Budget invite', text: 'Here\u2019s your link to the budget app:', url: INV.link }).catch(function () {}); } }));
      row.push(h('button', { 'class': 'btn ghost', type: 'button', text: 'Done', onclick: function () { INV = { open: false, where: 'mine', role: 'editor', days: 7, link: null, addr: INV.addr }; redraw(); load(); } }));
      box.appendChild(linkIn); box.appendChild(h('div', { 'class': 'inline-form mt-s' }, row));
      box.appendChild(h('p', { 'class': 'hint', text: 'Send it however you like: a text, an email or a chat. They pick their own username and password.' }));
      return box;
    }
    if (!INV.open) {
      box.appendChild(h('button', { 'class': 'btn', type: 'button', id: 'inv-open', text: 'Invite someone', onclick: function () { INV.open = true; redraw(); } }));
    } else {
      box.appendChild(h('h3', { text: 'Invite someone' }));
      var pick = h('div', { 'class': 'styles inv-pick' });
      [['mine', 'Share my budget', 'They see and add to the same budget as you, like a partner.'],
       ['new', 'Their own budget', 'A separate budget only they see. You won\u2019t see their numbers.']].forEach(function (o) {
        var rb = h('input', { type: 'radio', name: 'inv-where', value: o[0] }); rb.checked = INV.where === o[0];
        rb.addEventListener('change', function () { INV.where = o[0]; redraw(); });
        pick.appendChild(h('label', { 'class': 'style' }, [rb, h('span', {}, [h('strong', { text: o[1] }), o[2]])]));
      });
      box.appendChild(pick);
      var opts = [];
      if (INV.where === 'mine') opts.push(h('div', {}, [h('label', { 'for': 'inv-role', text: 'What they can do' }),
        selectInput('inv-role', ROLE_NAMES, INV.role, function (v) { INV.role = v; }, 'What they can do')]));
      opts.push(h('div', {}, [h('label', { 'for': 'inv-days', text: 'Link works for' }),
        selectInput('inv-days', [[1, '1 day'], [3, '3 days'], [7, '7 days'], [30, '30 days']], INV.days, function (v) { INV.days = +v; }, 'Link works for')]));
      box.appendChild(h('div', { 'class': 'fields' }, opts));
      // where the link opens: your domain for people outside your home, or this server on your network
      var addr = h('input', { type: 'url', id: 'inv-addr', value: INV.addr || location.origin, autocapitalize: 'none', spellcheck: 'false' });
      addr.addEventListener('input', function () { INV.addrTyped = true; });
      box.appendChild(h('div', { 'class': 'fields' }, [labeled('inv-addr', 'Link address', addr,
        'Your domain (like https://budget.example.com) if they\u2019re outside your home, or this server\u2019s address on your home network. It\u2019s remembered for next time and for reset emails.')]));
      if (INV.addr === null) api('GET', '/api/admin/app-url').then(function (r) { INV.addr = r.url || location.origin; if (!INV.addrTyped) addr.value = INV.addr; }).catch(function () {});
      var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
      box.appendChild(h('div', { 'class': 'inline-form mt-s' }, [
        h('button', { 'class': 'btn', type: 'button', text: 'Make the link', onclick: function () {
          var base = addr.value.trim().replace(/\/+$/, '');
          if (!/^https?:\/\/[A-Za-z0-9.:\[\]-]+(\/[A-Za-z0-9._~\/-]*)?$/.test(base)) return setMsgEl(msg, 'Type the address like https://budget.example.com or http://192.168.1.20:8000.', true);
          var remember = base !== INV.addr ? api('PUT', '/api/admin/app-url', { url: base }) : Promise.resolve();
          remember.then(function () { return api('POST', '/api/admin/invites', { where: INV.where, role: INV.role, days: INV.days }); }).then(function (r) {
            INV.addr = base; INV.link = base + '/?invite=' + r.token; redraw();
          }).catch(function (e) { setMsgEl(msg, plain(e), true); });
        } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { INV.open = false; redraw(); } })]));
      box.appendChild(msg);
    }
    // links that haven't been used yet
    var pending = h('ul', { 'class': 'signins' });
    box.appendChild(pending);
    api('GET', '/api/admin/invites').then(function (r) {
      r.invites.forEach(function (x) {
        var days = Math.max(1, Math.round((x.expires_at * 1000 - Date.now()) / 864e5));
        pending.appendChild(h('li', { 'class': 'signin inv-row' }, [
          h('span', { 'class': 'signin-what', text: x.household ? 'Invite to share ' + x.household + ' (' + (ROLE_NAMES.filter(function (q) { return q[0] === x.role; })[0] || ['', x.role])[1].toLowerCase() + ')' : 'Invite to start their own budget' }),
          h('span', { 'class': 'hint', text: 'Not used yet \u00b7 works ' + days + ' more day' + (days === 1 ? '' : 's') + ' \u00b7 ' }, [
            h('button', { 'class': 'linkbtn small', type: 'button', text: 'Cancel invite', onclick: function () {
              api('DELETE', '/api/admin/invites/' + x.id).then(redraw).catch(showError); } })])]));
      });
    }).catch(function () {});
    return box;
  }

  /* Email setup (admins): pick the mail service you already use, add an app password, test. */
  var MAIL_EDIT = false, MAIL_PROVIDER = 'gmail';
  var MAIL_HELP = {
    gmail: ['Your Google account needs 2-Step Verification on.', 'Open myaccount.google.com/apppasswords, make an app password named Budget, and copy the 16 letters.', 'Paste it below with your Gmail address.'],
    icloud: ['Sign in at account.apple.com.', 'Under Sign-In and Security, choose App-Specific Passwords and make one named Budget.', 'Paste it below with your @icloud.com address.'],
    yahoo: ['In Yahoo, open Account Security and choose Generate app password.', 'Name it Budget and copy the password.', 'Paste it below with your Yahoo address.'],
    other: ['Use the SMTP settings from your mail provider\u2019s help pages.', 'Most use port 587 with STARTTLS, or 465 with SSL.', 'Use an app password if your provider offers one.']
  };
  function drawMailBox() {
    var box = $('mailBox'); if (!box) return;
    clear(box); box.appendChild(h('h3', { text: 'Email' })); box.appendChild(h('p', { 'class': 'hint', text: 'Checking\u2026' }));
    api('GET', '/api/admin/email').then(function (r) {
      clear(box); box.appendChild(h('h3', { text: 'Email' }));
      var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
      var testBtn = h('button', { 'class': 'btn ghost', type: 'button', text: 'Send me a test email', onclick: function () {
        setMsgEl(msg, 'Sending\u2026', false);
        api('POST', '/api/admin/email/test', {}).then(function () { setMsgEl(msg, 'Sent. Check your inbox.', false); }).catch(function (e) { setMsgEl(msg, plain(e), true); });
      } });
      var names = { gmail: 'Gmail', icloud: 'iCloud Mail', yahoo: 'Yahoo Mail', other: r.host };
      if (r.source === 'env') {
        box.appendChild(h('p', { 'class': 'hint', text: 'Email is set in the server\u2019s .env file and sends from ' + r.address + '. Change it there.' }));
        box.appendChild(h('div', { 'class': 'mt-s' }, [testBtn])); box.appendChild(msg); return;
      }
      if (r.enabled && !MAIL_EDIT) {
        box.appendChild(h('p', { 'class': 'ts-on' }, [h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }), 'On. Sending from ' + r.address + ' through ' + names[r.provider] + '.']));
        box.appendChild(h('p', { 'class': 'hint', text: r.reset_ready ? 'People can reset their own password, and get alerts about their account.' : 'Add the app address so reset links know where to point.' }));
        box.appendChild(h('div', { 'class': 'inline-form' }, [testBtn,
          h('button', { 'class': 'btn ghost', type: 'button', text: 'Change', onclick: function () { MAIL_EDIT = true; MAIL_PROVIDER = r.provider || 'gmail'; drawMailBox(); } }),
          h('button', { 'class': 'btn ghost', type: 'button', text: 'Turn off', onclick: function () {
            if (!window.confirm('Turn off email? Password resets will go through an admin again.')) return;
            api('DELETE', '/api/admin/email').then(function () { drawMailBox(); toast('Email is off.'); }).catch(function (e) { setMsgEl(msg, plain(e), true); });
          } })]));
        box.appendChild(msg); return;
      }
      // the setup form
      box.appendChild(h('p', { 'class': 'hint', text: 'Lets people reset their own password and get alerts about their account. It sends from an email account you already have, so there\u2019s nothing to pay for.' }));
      var seg = h('div', { 'class': 'chips mail-pick', role: 'group', 'aria-label': 'Mail service' });
      [['gmail', 'Gmail'], ['icloud', 'iCloud'], ['yahoo', 'Yahoo'], ['other', 'Other']].forEach(function (p) {
        seg.appendChild(h('button', { 'class': 'chip', type: 'button', 'aria-pressed': MAIL_PROVIDER === p[0] ? 'true' : 'false', text: p[1],
          onclick: function () { MAIL_PROVIDER = p[0]; drawMailBox(); } }));
      });
      box.appendChild(seg);
      box.appendChild(h('ol', { 'class': 'ts-steps' }, MAIL_HELP[MAIL_PROVIDER].map(function (t) { return h('li', { text: t }); })));
      var addr = h('input', { type: 'email', id: 'mail-addr', autocomplete: 'off', value: r.address || '', placeholder: MAIL_PROVIDER === 'icloud' ? 'you@icloud.com' : MAIL_PROVIDER === 'yahoo' ? 'you@yahoo.com' : 'you@gmail.com' });
      var pass = h('input', { type: 'password', id: 'mail-pass', autocomplete: 'new-password', placeholder: r.enabled ? 'Saved (leave blank to keep it)' : '' });
      var fields = [labeled('mail-addr', 'Email address', addr), labeled('mail-pass', 'App password', pass)];
      var host, port, sec;
      if (MAIL_PROVIDER === 'other') {
        host = h('input', { type: 'text', id: 'mail-host', value: r.provider === 'other' ? r.host : '', placeholder: 'smtp.example.com', autocapitalize: 'none', spellcheck: 'false' });
        port = h('input', { type: 'text', id: 'mail-port', inputmode: 'numeric', value: String(r.provider === 'other' ? r.port : 587) });
        sec = selectInput('mail-sec', [['starttls', 'STARTTLS (usually port 587)'], ['ssl', 'SSL (usually port 465)'], ['none', 'None (not recommended)']], r.provider === 'other' ? r.security : 'starttls', function () {}, 'Security');
        fields.push(labeled('mail-host', 'Mail server', host), labeled('mail-port', 'Port', port), h('div', {}, [h('label', { 'for': 'mail-sec', text: 'Security' }), sec]));
      }
      var url = h('input', { type: 'url', id: 'mail-url', value: r.app_url || location.origin, autocapitalize: 'none', spellcheck: 'false' });
      fields.push(labeled('mail-url', 'App address', url, 'Where people open this app. Reset links point here.'));
      box.appendChild(h('div', { 'class': 'fields' }, fields));
      if (!r.encrypted) box.appendChild(h('p', { 'class': 'hint warn-text', text: 'This server\u2019s database isn\u2019t encrypted yet, so the app password would be stored without encryption.' }));
      var go = h('button', { 'class': 'btn', type: 'button', text: 'Save and send a test', onclick: function () {
        setMsgEl(msg, 'Sending a test email\u2026', false); go.disabled = true;
        api('PUT', '/api/admin/email', { provider: MAIL_PROVIDER, address: addr.value.trim(), password: pass.value.replace(/\s+/g, MAIL_PROVIDER === 'gmail' ? '' : ' ').trim(),
          host: host ? host.value.trim() : '', port: port ? +port.value || 587 : 587, security: sec ? sec.value : 'starttls', app_url: url.value.trim() })
          .then(function (res) { MAIL_EDIT = false; drawMailBox(); toast('Email is on. A test went to ' + res.sent_to + '.'); })
          .catch(function (e) { go.disabled = false; setMsgEl(msg, plain(e), true); });
      } });
      box.appendChild(h('div', { 'class': 'inline-form mt-s' }, [go, MAIL_EDIT ? h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { MAIL_EDIT = false; drawMailBox(); } }) : null]));
      box.appendChild(msg);
    }).catch(function () { clear(box); });
  }
  function setMsgEl(m, text, isErr) { m.textContent = text; m.className = 'status' + (isErr ? ' err' : ''); }

  function renderPeople(root) {
    if (!S.admin) return;
    var pw = SESSION.mode === 'password';
    root.appendChild(cardHead('h-people', 'Manage users'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Everyone in the same household shares one budget. Pick New household to give someone their own.' + (pw ? '' : ' Usernames are email addresses, and Cloudflare Access must let them in too.') }));
    if (pw) root.appendChild(inviteBox());
    var list = h('ul', { 'class': 'userlist' });
    S.admin.users.forEach(function (u) {
      var me = u.username === SESSION.user.username;
      var role = selectInput('user-role-' + u.id, ROLE_NAMES, u.role, function (v) {
        api('PUT', '/api/admin/users/' + u.id + '/role', { role: v }).then(load)
          .then(function () { notice((u.name || u.username) + ' is now ' + ROLE_NAMES.filter(function (r) { return r[0] === v; })[0][1].toLowerCase() + '.'); })
          .catch(function (e) { showError(e); load(); });
      }, 'Access for ' + u.username);
      if (me) { role.disabled = true; role.title = 'Another admin can change your access.'; }
      var actions = h('div', { 'class': 'user-actions' });
      if (u.locked_for) actions.appendChild(h('button', { 'class': 'btn small', type: 'button', text: 'Unlock', onclick: function () {
        api('POST', '/api/admin/users/' + u.id + '/unlock', {}).then(load).then(function () { notice(u.username + ' can sign in again.'); }).catch(showError); } }));
      if (!me && pw) {
        var inp = h('input', { type: 'password', id: 'user-pw-' + u.id, autocomplete: 'new-password', placeholder: 'New password', 'aria-label': 'New password for ' + u.username });
        actions.appendChild(h('details', { 'class': 'reset' }, [h('summary', { text: 'Reset password' }), h('div', { 'class': 'inline-form' }, [inp,
          h('button', { 'class': 'btn ghost small', type: 'button', text: 'Set', onclick: function () {
            if (inp.value.length < 10) return showError(new Error('Passwords need at least 10 characters.'));
            api('PUT', '/api/admin/users/' + u.id + '/password', { password: inp.value })
              .then(function () { inp.value = ''; notice('Password set for ' + u.username + '. They’ve been signed out.'); }).catch(showError);
          } })])]));
      }
      if (!me && u.two_step) actions.appendChild(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Turn off two-step', onclick: function () {
        if (!window.confirm('Turn off two-step sign-in for ' + u.username + '? Only do this if they lost their phone and their backup codes.')) return;
        api('POST', '/api/admin/users/' + u.id + '/two-step-off', {}).then(load).then(function () { notice('Two-step sign-in is off for ' + u.username + '.'); }).catch(showError); } }));
      if (!me) actions.appendChild(rmButton(u.username, '/api/admin/users/' + u.id));
      list.appendChild(h('li', { 'class': 'user' }, [
        avatar({ name: u.name || u.username, icon: u.icon }),
        h('div', { 'class': 'user-main' }, [h('span', { 'class': 'user-name', text: (u.name || u.username) + (me ? ' (you)' : '') }),
          h('span', { 'class': 'hint', text: u.username + ' · ' + u.household }),
          u.locked_for ? h('span', { 'class': 'user-locked', text: 'Locked for ' + u.locked_for + ' after too many wrong tries' }) : null,
          u.two_step ? h('span', { 'class': 'hint', text: 'Two-step sign-in on' }) : null]),
        h('div', { 'class': 'user-role' }, [role]),
        actions
      ]));
    });
    root.appendChild(list);
    // email for the whole server, with the admin's own mail account
    if (pw) { var mailBox = h('div', { 'class': 'sub', id: 'mailBox' }); root.appendChild(mailBox); drawMailBox(); }

    // add someone
    var nu = h('input', { type: 'text', id: 'nu-name', autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' });
    var np = h('input', { type: 'password', id: 'nu-pass', autocomplete: 'new-password' });
    var houses = S.admin.households.map(function (n) { return [n, n]; }).concat([['__new', 'New household\u2026']]);
    var nh = selectInput('nu-house', houses, SESSION.user.household, function (v) {
      $('nu-house-new-box').hidden = v !== '__new';
      if (v === '__new') $('nu-house-new').focus();
    }, 'Household');
    var nhNew = h('input', { type: 'text', id: 'nu-house-new', maxlength: '60', placeholder: 'Name of the new household', 'aria-label': 'New household name' });
    var nr = selectInput('nu-role', ROLE_NAMES, 'editor', function (v) { $('nu-role-hint').textContent = ROLE_HINT[v]; }, 'Access');
    var add = h('button', { 'class': 'btn', type: 'button', text: 'Add user', onclick: function () {
      api('POST', '/api/admin/users', { username: nu.value.trim(), password: pw ? np.value : null, household: nh.value === '__new' ? nhNew.value.trim() : nh.value, role: nr.value })
        .then(load).then(function () { notice('Added ' + nu.value.trim() + '.'); }).catch(showError);
    } });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Add a user' }),
      h('div', { 'class': 'fields' }, [
        labeled('nu-name', pw ? 'Username' : 'Email', nu),
        pw ? labeled('nu-pass', 'Password', np, 'At least 10 characters.') : null,
        h('div', {}, [h('label', { 'for': 'nu-house', text: 'Household' }), nh,
          h('div', { id: 'nu-house-new-box', 'class': 'mt-s', hidden: true }, [nhNew]),
          h('p', { 'class': 'hint', text: 'People in the same household share one budget.' })]),
        h('div', {}, [h('label', { 'for': 'nu-role', text: 'Access' }), nr, h('p', { 'class': 'hint', id: 'nu-role-hint', text: ROLE_HINT.editor })])
      ]), h('div', { 'class': 'mt' }, [add])]));
  }

  /* ---------- selects that depend on accounts and categories ---------- */
  function fillSelect(sel, items, keep) {
    var cur = sel.value; clear(sel);
    items.forEach(function (it) { sel.appendChild(opt(it[0], it[1])); });
    if (keep && cur) sel.value = cur;
    if (sel.selectedIndex < 0) sel.selectedIndex = 0;
  }
  function renderForms() {
    fillSelect($('f-card'), acctItems(), true);
    fillSelect($('f-cat'), [['', 'Automatic']].concat(catItems()), true);
    fillSelect($('cardFilter'), [['all', 'All cards']].concat(acctItems()), true);
    var fc = $('f-card'), fixed = SESSION.user.prefs.card, pick = fixed && S.acctMap[fixed] ? fixed : recall(LAST_CARD);
    if (!fc.dataset.init && pick && S.acctMap[pick]) { fc.value = pick; fc.dataset.init = '1'; }
    var dl = $('storeList'); clear(dl);
    S.stores.forEach(function (n) { dl.appendChild(h('option', { value: n })); });
    autoLabel();
    var d = $('f-date');
    if (!d.value || d.value.slice(0, 7) !== month) d.value = S.today.slice(0, 7) === month ? S.today : month + '-01';
  }

  /* ---------- tabs ---------- */
  var tabs = [].slice.call(document.querySelectorAll('.tabs [role=tab]'));   // the main sections only, not the Overview pills
  var VIEWS = { 'view-overview': function () { renderOverview(S.overview); }, 'view-purchases': function () { renderPurchases(); },
    'view-bills': function () { renderComingUp(); renderBills(S.overview); renderSubs(); },
    'view-reports': function () { renderLedger(S.overview); renderReports(); var t = S.overview; drawChart(t); drawFlowChart(t); drawCatChart(t); showSlide(SLIDE.i, false); },
    'view-goals': function () { drawGoals(); }, 'view-debt': function () { drawDebt(); },
    'view-net': function () { drawNet(); }, 'view-retire': function () { drawRetire(); },
    'view-plan': function () { drawPlan(); },
    'view-setup': function () { renderSetup(S.overview); }, 'view-settings': function () { renderSettings(); } };
  var DIRTY = {};
  function renderView(id) { if (!S) return; DIRTY[id] = false; VIEWS[id](); tidyTables($(id)); addReveal($(id)); }
  /* Edit tables: the add row gets the column names as labels (phones show them), and once a
     list has something in it the empty add row waits behind "+ Add another". */
  /* A small (i) next to anything that needs explaining. Tap it for a sentence or two. */
  var INFO = {
    'Counts as spending': 'Turn this off for money that moves but isn\u2019t spending, like a card payment or a transfer to savings. It won\u2019t count against your budget.',
    'Rolls over': 'What you don\u2019t spend this month is added to next month\u2019s limit. If you go over, next month\u2019s limit goes down by that much. Off means every month starts fresh.',
    'Planned savings each month': 'What you mean to save each month. It\u2019s kept out of what\u2019s left over after bills and limits, so you don\u2019t spend it by accident.',
    'Credit limit': 'Optional. With it, the app shows how much of the card you\u2019re using. Staying under about 30% is good for your credit score. Leave it blank for a card with no preset limit, like Amex Gold. It\u2019s left out of the math, the same way credit scores mostly leave it out.',
    'Goal': 'Optional. A target for this account, so you can see how close you are.',
    'Store name contains': 'When a purchase\u2019s store name has this text in it, the purchase gets this category on its own. For example, aldi catches ALDI #1234.'
  };
  INFO['Counts'] = INFO['Counts as spending'];
  function infoBtn(label) {
    var b = h('button', { 'class': 'info-i', type: 'button', 'aria-label': 'What does ' + label + ' mean?', 'aria-expanded': 'false', text: 'i' });
    b.addEventListener('click', function (e) { e.stopPropagation(); showInfo(b, INFO[label]); });
    return b;
  }
  function showInfo(btn, text) {
    var old = $('infoBubble'), same = old && old._for === btn;
    hideInfo();
    if (same) return;
    var bub = h('div', { 'class': 'info-bubble', id: 'infoBubble', role: 'note', text: text });
    bub._for = btn; btn.setAttribute('aria-expanded', 'true'); btn.setAttribute('aria-describedby', 'infoBubble');
    document.body.appendChild(bub);
    var r = btn.getBoundingClientRect(), w = Math.min(300, window.innerWidth - 32);
    bub.style.width = w + 'px';
    bub.style.left = Math.max(16, Math.min(window.innerWidth - w - 16, r.left + r.width / 2 - w / 2)) + 'px';
    bub.style.top = (r.bottom + window.scrollY + 8) + 'px';
  }
  function hideInfo() {
    var b = $('infoBubble'); if (!b) return;
    b._for.setAttribute('aria-expanded', 'false'); b._for.removeAttribute('aria-describedby'); b.remove();
  }
  document.addEventListener('click', function (e) { if (!e.target.closest || !e.target.closest('#infoBubble')) hideInfo(); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hideInfo(); });
  window.addEventListener('resize', hideInfo);
  function tidyTables(root) {
    [].forEach.call(root.querySelectorAll('table.tbl'), function (t) {
      [].forEach.call(t.querySelectorAll('thead th'), function (th) { if (INFO[th.textContent] && !th.querySelector('.info-i')) th.appendChild(infoBtn(th.textContent)); });
      [].forEach.call(t.querySelectorAll('tbody td[data-label]'), function (td) {
        var k = td.getAttribute('data-label');
        if (!INFO[k] || td.querySelector('.td-label')) return;
        td.classList.add('has-info');   // phones: a real label with the (i), in place of the plain one
        td.insertBefore(h('span', { 'class': 'td-label' }, [k, infoBtn(k)]), td.firstChild);
      });
      var heads = [].map.call(t.querySelectorAll('thead th'), function (th) { return th.querySelector('.sr-only') ? '' : th.firstChild && th.firstChild.nodeType === 3 ? th.firstChild.nodeValue : th.textContent; });
      [].forEach.call(t.querySelectorAll('tr.addrow'), function (tr) {
        [].forEach.call(tr.children, function (td, i) { if (!td.hasAttribute('data-label') && heads[i] && td.querySelector('input,select,.dd')) td.setAttribute('data-label', heads[i]); });
        var others = [].some.call(tr.parentNode.children, function (r) { return r !== tr && !r.classList.contains('addrow'); });
        if (!others || tr.hasAttribute('data-open')) return;
        tr.hidden = true;
        var more = h('button', { 'class': 'linkbtn small add-another', type: 'button', text: '+ Add another', onclick: function () {
          tr.hidden = false; tr.setAttribute('data-open', ''); more.remove(); var f = tr.querySelector('input,select,button'); if (f) f.focus(); } });
        t.parentNode.insertBefore(more, t.nextSibling);
      });
    });
  }
  function showView(id) { $(id).hidden = false; if (DIRTY[id] !== false) renderView(id); }
  function selectTab(i, focus) {
    tabs.forEach(function (tab, j) {
      var on = i === j;
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      if (on) showView(tab.getAttribute('aria-controls')); else $(tab.getAttribute('aria-controls')).hidden = true;
    });
    $('view-setup').hidden = true; $('view-settings').hidden = true;
    $('appView').classList.remove('on-page');
    var t = tabs[i];
    document.querySelector('.tabbar').classList.toggle('in-plan', !!t && (t.classList.contains('plan-tab') || t.id === 'tab-plan'));
    $('appView').classList.toggle('plan-view', !!t && (t.classList.contains('plan-tab') || t.id === 'tab-plan'));
    $('appView').classList.toggle('list-view', !!t && (t.id === 'tab-purchases' || t.id === 'tab-bills'));   // phones skip the hero here
    if (focus) tabs[i].focus();
  }
  // Setup and Settings live in the profile menu, not the tabs. Opening one hides the tab views.
  function showPage(id, headingId) {
    tabs.forEach(function (tab, j) {
      tab.setAttribute('aria-selected', 'false'); tab.tabIndex = j === 0 ? 0 : -1;
      $(tab.getAttribute('aria-controls')).hidden = true;
    });
    $(id === 'view-setup' ? 'view-settings' : 'view-setup').hidden = true;
    showView(id);
    $('appView').classList.add('on-page');   // hides the summary, Add a purchase and the tabs
    window.scrollTo(0, 0);
    $(headingId).setAttribute('tabindex', '-1'); $(headingId).focus();
  }
  function showSetup(fromPlan) {
    SETUP_OPEN = null; SETUP_FROM = fromPlan === true ? tabs.indexOf($('tab-plan')) : 0;
    DIRTY['view-setup'] = true;   // always open on the list, not the part you left
    showPage('view-setup', 'h-setup');
    document.querySelector('.tabbar').classList.toggle('in-plan', fromPlan === true);
  }

  /* ---------- profile menu: Setup, Settings, Log out ---------- */
  function menuItems() { return [].slice.call($('profileMenu').querySelectorAll('[role=menuitem]')).filter(function (b) { return !b.hidden && getComputedStyle(b).display !== 'none'; }); }
  function openMenu(open, focusFirst) {
    $('profileMenu').hidden = !open;
    $('profile').classList.toggle('open', open);
    document.body.classList.toggle('menu-open', open);   // lifts the header above the bottom bar on phones
    $('profileBtn').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open && focusFirst) menuItems()[0].focus();
  }
  function initMenu() {
    $('profileBtn').addEventListener('click', function () { openMenu($('profileMenu').hidden, false); });
    $('profileBtn').addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openMenu(true, true); }
    });
    $('profileMenu').addEventListener('keydown', function (e) {
      var items = menuItems(), i = items.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); openMenu(false); $('profileBtn').focus(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); items[(i + items.length - 1) % items.length].focus(); }
      else if (e.key === 'Tab') openMenu(false);
    });
    $('profileMenu').addEventListener('click', function (e) { if (e.target.closest('[role=menuitem]')) openMenu(false); });
    document.addEventListener('click', function (e) { if (!e.target.closest('.profile') || e.target === $('profile')) openMenu(false); });
    $('setupBtn').addEventListener('click', function () { showSetup(false); });
    $('homeBtn').addEventListener('click', function () { selectTab(0, true); window.scrollTo(0, 0); });
    $('setupDone').addEventListener('click', function () { selectTab(SETUP_FROM, true); });
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener('click', function () { selectTab(i, false); });
    tab.addEventListener('keydown', function (e) {
      var next = null;
      var shown = tabs.filter(function (t) { return t.offsetParent !== null; }), k = shown.indexOf(tab);
      if (e.key === 'ArrowRight') next = tabs.indexOf(shown[(k + 1) % shown.length]);
      else if (e.key === 'ArrowLeft') next = tabs.indexOf(shown[(k + shown.length - 1) % shown.length]);
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = tabs.length - 1;
      if (next !== null) { e.preventDefault(); selectTab(next, true); }
    });
  });

  /* ---------- wiring ---------- */
  function render() {
    var focusId = document.activeElement && document.activeElement.id;
    setMoneyFormat(S.settings.currency || 'USD', SESSION.user.prefs.cents !== false);
    document.body.classList.toggle('privacy', !!SESSION.user.prefs.privacy);
    S.catMap = byId(S.categories);
    S.acctMap = byId(S.accounts);
    var t = S.overview;
    $('monthLabel').textContent = monthName(month) + ' ' + month.slice(0, 4);
    renderHero(t); renderNewMonth(); renderForms(); applyTools();
    // Only the view on screen is drawn now. The others are drawn when they're opened.
    Object.keys(VIEWS).forEach(function (id) { if (!$(id).hidden) renderView(id); else DIRTY[id] = true; });
    if (focusId && $(focusId) && document.activeElement !== $(focusId)) $(focusId).focus();
    addReveal($('appView'));
    popAfterRender();
    if ($('paySheet').open) renderPaySheet(); else setTimeout(maybeAskPayday, 600);
  }
  // The month you're viewing survives a reload of this tab, but every fresh start opens the
  // current month. (It used to live in the address, so a home screen icon got stuck on one month.)
  var MONTH_KEY = 'budget.month';
  function setMonth(m) {
    month = m;
    try { sessionStorage.setItem(MONTH_KEY, m); } catch (e) { /* storage blocked */ }
    return load();
  }
  /* ---------- look: theme, accent, text size ---------- */
  // Fixed choices only. The server rejects anything else, and anything unexpected here falls
  // back to the default, so a bad value can never leave the page unreadable.
  var LOOK_KEY = 'budget.look.v2';   // v2: ignores looks saved before green became the default
  var LOOK_DEFAULT = { theme: 'system', accent: 'green', surface: 'graphite', text: 'normal', density: 'comfortable', motion: 'system' };
  var LOOK_CHOICES = { theme: ['system', 'light', 'dark'], accent: ['green', 'blue', 'teal', 'purple', 'orange', 'pink'],
    surface: ['graphite', 'stone', 'slate', 'sandstone', 'granite', 'marble', 'basalt'], text: ['normal', 'large'], density: ['comfortable', 'compact'], motion: ['system', 'reduce'] };
  // [name, light background, dark background], for the two-shade dots
  var SURFACE_NAMES = { graphite: ['Graphite', '#d9d6d1', '#212124'], stone: ['Stone', '#dcd9d7', '#1c1917'], slate: ['Slate', '#d5dbe3', '#0f172a'],
    sandstone: ['Sandstone', '#e2d9ca', '#221d17'], granite: ['Granite', '#d4d4d8', '#18181b'], marble: ['Marble', '#e6e5e1', '#1f2023'], basalt: ['Basalt', '#d6d9dd', '#0e1013'] };
  var STYLES = [['classic', 'Classic', 'graphite', 'green'], ['riverstone', 'Riverstone', 'slate', 'teal'], ['desert', 'Desert', 'sandstone', 'orange'],
    ['granite', 'Granite', 'granite', 'blue'], ['amethyst', 'Amethyst', 'stone', 'purple'], ['rosequartz', 'Rose Quartz', 'marble', 'pink'], ['basalt', 'Night Basalt', 'basalt', 'blue']];
  function styleOf(p) { var m = STYLES.filter(function (x) { return x[2] === p.surface && x[3] === p.accent; })[0]; return m ? m[0] : 'custom'; }
  // [name, light-mode shade, dark-mode shade]. Each accent has two shades so it stays readable on both backgrounds.
  var ACCENT_NAMES = { blue: ['Blue', '#1f55c4', '#66a5f6'], green: ['Green', '#17693f', '#4bbf8a'], teal: ['Teal', '#09625b', '#2fc4b2'],
    purple: ['Purple', '#5d3fb5', '#a48ce0'], orange: ['Orange', '#8f4505', '#f0a04b'], pink: ['Pink', '#a3174d', '#f07ab0'] };
  function cleanLook(p) {
    var out = {};
    Object.keys(LOOK_DEFAULT).forEach(function (k) {
      out[k] = p && LOOK_CHOICES[k].indexOf(p[k]) > -1 ? p[k] : LOOK_DEFAULT[k];
    });
    return out;
  }
  function applyLook(p) {
    p = cleanLook(p);
    var r = document.documentElement;
    if (p.theme === 'system') r.removeAttribute('data-theme'); else r.setAttribute('data-theme', p.theme);
    r.setAttribute('data-accent', p.accent);
    r.setAttribute('data-text', p.text);
    r.setAttribute('data-density', p.density);
    if (p.surface === 'graphite') r.removeAttribute('data-surface'); else r.setAttribute('data-surface', p.surface);
    setTimeout(function () {   // the phone's status bar takes the background color
      var bg = getComputedStyle(r).getPropertyValue('--bg').trim();
      [].forEach.call(document.querySelectorAll('meta[name=theme-color]'), function (m) { if (bg) m.setAttribute('content', bg); });
    }, 0);
    r.setAttribute('data-motion', p.motion);
    remember(LOOK_KEY, JSON.stringify(p));   // so the next visit starts in the right look before login
    showThemeBtn();
    return p;
  }
  /* sun and moon button: flips between light and dark, and saves it like the Settings choice */
  var darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function isDark() {
    var t = document.documentElement.getAttribute('data-theme');
    return t ? t === 'dark' : !!(darkQuery && darkQuery.matches);
  }
  function showThemeBtn() {
    var dark = isDark(), b = $('themeBtn');
    b.classList.toggle('is-dark', dark);
    b.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
    b.title = b.getAttribute('aria-label');
  }
  function toggleTheme() {
    var p = cleanLook(SESSION && SESSION.user ? SESSION.user.prefs : JSON.parse(recall(LOOK_KEY) || 'null'));
    p.theme = isDark() ? 'light' : 'dark';
    if (SESSION && SESSION.user) saveLook(p); else applyLook(p);
  }
  function currentLook() {
    var f = $('lookForm'), p = {};
    Object.keys(LOOK_DEFAULT).forEach(function (k) { p[k] = f.elements[k].value; });
    return cleanLook(p);
  }
  function showLook(p) {
    var f = $('lookForm');
    Object.keys(LOOK_DEFAULT).forEach(function (k) { f.elements[k].value = p[k]; });
    $('look-style').value = styleOf(p);
  }
  // Prefs hold the look plus your display name and icon. Every save sends all of them, so
  // changing one never resets the others.
  function savePrefs(changes, msgId) {
    var p = {};
    Object.keys(SESSION.user.prefs || {}).forEach(function (k) { p[k] = SESSION.user.prefs[k]; });
    Object.keys(changes).forEach(function (k) { p[k] = changes[k]; });
    if (msgId) setMsg(msgId, 'Saving\u2026', false);
    return api('PUT', '/api/me/prefs', p).then(function (saved) {
      SESSION.user.prefs = saved; showWho();
      if (msgId) setMsg(msgId, 'Saved.', false);
      return saved;
    }).catch(function (e) { if (msgId) setMsg(msgId, plain(e), true); throw e; });
  }
  function saveLook(p) {
    p = applyLook(p);
    if (!(SESSION && SESSION.user)) return;
    if (S) { DIRTY = {}; Object.keys(VIEWS).forEach(function (id) { if (!$(id).hidden) renderView(id); else DIRTY[id] = true; }); }   // Auto card colors follow the new accent
    showLook(p);
    savePrefs(p, 'lookMsg').catch(function () {});
  }
  /* your name and icon, in the header and on the Settings page */
  var ICON_COLORS = { accent: 'Accent', green: 'Green', blue: 'Blue', teal: 'Teal', purple: 'Purple', orange: 'Orange', pink: 'Pink', gray: 'Gray' };
  function displayName(u) { return (u.prefs && u.prefs.name) || u.username; }
  function avatar(u, cls) {
    var name = u.name || displayName(u), icon = (u.prefs && u.prefs.icon) || u.icon || 'accent';
    return h('span', { 'class': 'avatar' + (cls ? ' ' + cls : ''), 'data-icon': icon, 'aria-hidden': 'true', text: name.charAt(0).toUpperCase() });
  }
  function showWho() {
    if (!(SESSION && SESSION.user)) return;
    $('who').textContent = displayName(SESSION.user);
    var a = $('avatar'); a.textContent = displayName(SESSION.user).charAt(0).toUpperCase();
    a.setAttribute('data-icon', SESSION.user.prefs.icon || 'accent');
  }
  function initLook() {
    var ss = $('look-surface');
    LOOK_CHOICES.surface.forEach(function (k) {
      var o = opt(k, SURFACE_NAMES[k][0]); o.setAttribute('data-light', SURFACE_NAMES[k][1]); o.setAttribute('data-dark', SURFACE_NAMES[k][2]); ss.appendChild(o);
    });
    var sty = $('look-style');
    STYLES.forEach(function (x) {
      var o = opt(x[0], x[1] + ' (' + SURFACE_NAMES[x[2]][0] + ' + ' + ACCENT_NAMES[x[3]][0].toLowerCase() + ')');
      o.setAttribute('data-light', ACCENT_NAMES[x[3]][1]); o.setAttribute('data-dark', SURFACE_NAMES[x[2]][2]); sty.appendChild(o);
    });
    sty.appendChild(opt('custom', 'Custom'));
    sty.addEventListener('change', function (e) {
      e.stopPropagation();
      var x = STYLES.filter(function (s2) { return s2[0] === sty.value; })[0];
      if (!x) return;   // Custom: leave the background and accent as they are
      $('look-surface').value = x[2]; $('look-accent').value = x[3];
      saveLook(currentLook());
    });
    var sel = $('look-accent');
    LOOK_CHOICES.accent.forEach(function (a) {
      var o = opt(a, ACCENT_NAMES[a][0]); o.setAttribute('data-light', ACCENT_NAMES[a][1]); o.setAttribute('data-dark', ACCENT_NAMES[a][2]);
      sel.appendChild(o);
    });
    var saved = null;
    try { saved = JSON.parse(recall(LOOK_KEY) || 'null'); } catch (e) { saved = null; }
    applyLook(saved);
    $('lookForm').addEventListener('change', function () { saveLook(currentLook()); });
    $('lookForm').addEventListener('submit', function (e) { e.preventDefault(); });
    $('settingsDone').addEventListener('click', function () { selectTab(0, true); });
    sortable($('billsBody'), 'bills');
    $('lookReset').addEventListener('click', function () { showLook(LOOK_DEFAULT); saveLook(LOOK_DEFAULT); });
    function openSettings(part) {
      showLook(cleanLook(SESSION && SESSION.user ? SESSION.user.prefs : null));
      setMsg('lookMsg', '', false);
      SETTINGS_OPEN = part || null;
      showPage('view-settings', 'h-settings');
      layoutSettings();
      if (part) $('settingsBack').focus();
    }
    $('settingsBtn').addEventListener('click', function () { openSettings(null); });
    $('cardsFix').addEventListener('click', openCheckin);
    initPanes();
    // Admins share their budget with an invite. Everyone else can pass on the app itself, to run their own copy.
    $('shareBtn').addEventListener('click', function () {
      if (SESSION.mode === 'password' && SESSION.user.is_admin) return openSettings('peopleRoot');
      var copied = function () { notice('Link copied. It shows how to set up your own copy of Budget.'); };
      if (navigator.share) return navigator.share({ title: 'Budget', text: 'A free budget app you run on your own server:', url: APP_HOME }).catch(function () {});
      try { navigator.clipboard.writeText(APP_HOME).then(copied, function () { notice('Your own copy of Budget: ' + APP_HOME); }); }
      catch (e) { notice('Your own copy of Budget: ' + APP_HOME); }
    });
    $('settingsBack').addEventListener('click', function () { var k = SETTINGS_OPEN; SETTINGS_OPEN = null; layoutSettings(); var r = $('settings-' + k); if (r) r.focus(); });
  }

  /* ---------- new month: starting numbers carried over from last month ---------- */
  function renderNewMonth() {
    // On a new month, or any time from Setup: every balance as the bank shows it, in one go.
    var box = $('newMonth'), c = S.carry, manual = CHECKIN === month;
    clear(box); box.hidden = !c && !manual;
    if (box.hidden) return;
    var name = monthName(month), mv = S.month_values, st = S.settings;
    var chk = c ? c.checking_start : (st.checking_now !== null && st.checking_now !== undefined ? st.checking_now : mv.checking_start);
    function field(id, label, cents, hint) {
      return h('div', {}, [h('label', { 'for': id, text: label }),
        h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', autocomplete: 'off', value: cents === null || cents === undefined ? '' : toInput(cents) }),
        hint ? h('p', { 'class': 'hint', text: hint }) : null]);
    }
    function read(id, min) {
      var raw = $(id).value.trim().replace(/[$,]/g, '');
      if (raw === '') return null;
      var n = toCents(raw);
      return isFinite(n) && n >= min && n <= 1e9 ? n : undefined;
    }
    function group(title, kids) { return kids.length ? h('div', { 'class': 'nm-group' }, [h('h3', { text: title }), h('div', { 'class': 'fields' }, kids)]) : null; }
    var pots = savingsAccounts(), cards = S.overview.cards || [];
    var sched = S.incomes.length > 0;   // with a pay schedule, paychecks are logged on their paydays instead
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    box.appendChild(h('h2', { id: 'h-newmonth', text: manual ? 'Update balances' : 'New month: ' + name }));
    box.appendChild(h('p', { 'class': 'lede', text: 'Match these to your bank. Include pending charges, since the app already counts what you\u2019ve added.' }));
    box.appendChild(group('Checking', [field('nm-chk', 'Checking balance', chk, chk === null || chk === undefined ? 'What your bank shows.' : null)]
      .concat(c && !sched ? [field('nm-p1', '1st paycheck', c.paycheck1, null), field('nm-p2', '2nd paycheck', c.paycheck2, null)] : [])));
    box.appendChild(group('Savings', pots.map(function (a) { return field('nm-sv-' + a.id, a.name + ' balance', a.balance, null); })));
    box.appendChild(group('Credit cards', cards.map(function (o) { return field('nm-cd-' + o.account_id, o.name + ' balance', o.owed, null); })));
    box.appendChild(msg);
    box.appendChild(h('div', { 'class': 'actions' }, [
      h('button', { 'class': 'btn', type: 'button', text: 'Save', onclick: function () {
        var b = { new_month: !!c && !manual, checking: read('nm-chk', -1e9), paycheck1: c && !sched && !manual ? read('nm-p1', 0) : null,
          paycheck2: c && !sched && !manual ? read('nm-p2', 0) : null, savings: [], cards: [] }, bad = b.checking === undefined || b.paycheck1 === undefined || b.paycheck2 === undefined;
        if (!b.new_month) { b.paycheck1 = mv.paycheck1; b.paycheck2 = mv.paycheck2; }
        pots.forEach(function (a) { var n = read('nm-sv-' + a.id, 0); if (n === undefined) bad = true; else if (n !== null) b.savings.push({ id: a.id, amount: n }); });
        cards.forEach(function (o) { var n = read('nm-cd-' + o.account_id, -1e9); if (n === undefined) bad = true; else if (n !== null) b.cards.push({ id: o.account_id, amount: n }); });
        if (bad) return setMsgEl(msg, 'Each amount needs to be a number, or left blank. Savings can’t be below zero.', true);
        api('POST', '/api/checkin/' + month, b).then(function () { CHECKIN = null; return load(); })
          .then(function () { notice('Balances updated.'); }).catch(showError);
      } }),
      h('button', { 'class': 'btn ghost', type: 'button', text: manual ? 'Cancel' : 'Dismiss', onclick: function () {
        if (manual) { CHECKIN = null; renderNewMonth(); return; }
        api('PUT', '/api/months/' + month, { checking_start: null, paycheck1: null, paycheck2: null }).then(function () { return load(); })
          .then(function () { notice('Dismissed. You can update balances from Setup any time.'); }).catch(showError);
      } })
    ]));
  }

  /* ---------- first-run guide: one question per screen ----------
     Each step saves when you press Next (your pay, cards, savings, categories, bills and
     subscriptions), and the guide remembers the step, so closing the app picks up there. Lists
     start with one example you can change or remove; an example you never touch isn't saved. */
  var G = { step: 'pay', steps: [], pay: 0, cats: [] };
  var GUIDE_ALL = ['pay', 'accounts', 'savings', 'spending', 'bills', 'subs', 'tools', 'style', 'limits', 'done'];
  var GUIDE_EL = { pay: 'g1', accounts: 'gAcc', savings: 'gSave', spending: 'gSpend', bills: 'gBills', subs: 'g4', tools: 'gTools', style: 'g2', limits: 'g3', done: 'gDone' };
  var PICK_CATS = ['Groceries & Food', 'Shopping & Household', 'Fuel', 'Dining Out', 'Pets', 'Health', 'Kids',
    'Entertainment', 'Personal care', 'Car', 'Gifts', 'Other'];
  var PICK_ON = { 'Groceries & Food': 1, 'Shopping & Household': 1, 'Fuel': 1, 'Dining Out': 1, 'Other': 1 };
  function guideMoney(id) { var el = $(id); var raw = el ? el.value.trim() : ''; return raw === '' ? 0 : toCents(raw.replace(/[$,]/g, '')); }

  // A list that starts with one example row, plus "+ Add another". Touching a row makes it yours.
  var gRowN = 0;
  function exampleRows(box, build, example) {
    clear(box);
    addRow(box, build, example, true);
  }
  function addRow(box, build, values, isExample) {
    var k = ++gRowN, row = h('div', { 'class': 'g-row' + (isExample ? ' is-example' : ''), 'data-k': k });
    if (isExample) row.setAttribute('data-example', '1');
    var tag = isExample ? h('span', { 'class': 'g-example', text: 'Example' }) : null;
    row.appendChild(h('div', { 'class': 'g-row-head' }, [tag, h('button', { 'class': 'split-x', type: 'button', 'aria-label': 'Remove', text: '×',
      onclick: function () { row.remove(); box.dispatchEvent(new Event('rows')); } })]));
    row.appendChild(h('div', { 'class': 'fields g-row-fields' }, build(k, values || {})));
    function mine() { if (row.hasAttribute('data-example')) { row.removeAttribute('data-example'); row.classList.remove('is-example'); if (tag) tag.remove(); } }
    row.addEventListener('input', mine); row.addEventListener('change', mine);
    box.appendChild(row);
    box.dispatchEvent(new Event('rows'));
    return row;
  }
  function realRows(box) { return [].slice.call(box.querySelectorAll('.g-row')).filter(function (r) { return !r.hasAttribute('data-example'); }); }
  function val(k, f) { var el = $('gr-' + f + '-' + k); return el ? el.value.trim() : ''; }
  function cents(k, f) { var v = val(k, f); return v === '' ? 0 : toCents(v.replace(/[$,]/g, '')); }

  function cardRow(k, v) {
    return [labeled('gr-name-' + k, 'Card name', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      labeled('gr-owed-' + k, 'Owed now', h('input', { 'class': 'cell', type: 'text', id: 'gr-owed-' + k, inputmode: 'decimal', value: v.owed ? toInput(v.owed) : '', placeholder: '0.00' })),
      labeled('gr-lim-' + k, 'Credit limit (optional)', h('input', { 'class': 'cell', type: 'text', id: 'gr-lim-' + k, inputmode: 'decimal', value: v.limit ? toInput(v.limit) : '', placeholder: '0.00' }))];
  }
  function saveRow(k, v) {
    return [labeled('gr-name-' + k, 'Name', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      h('div', {}, [h('label', { 'for': 'gr-kind-' + k, text: 'Type' }), selectInput('gr-kind-' + k, [['hysa', 'Savings account'], ['emergency', 'Emergency fund']], v.kind || 'hysa', function () {}, 'Type')]),
      labeled('gr-bal-' + k, 'In it now', h('input', { 'class': 'cell', type: 'text', id: 'gr-bal-' + k, inputmode: 'decimal', value: v.balance ? toInput(v.balance) : '', placeholder: '0.00' })),
      labeled('gr-goal-' + k, 'Goal (optional)', h('input', { 'class': 'cell', type: 'text', id: 'gr-goal-' + k, inputmode: 'decimal', value: v.goal ? toInput(v.goal) : '', placeholder: '0.00' }))];
  }
  function billRow(k, v) {
    var checking = (S.accounts.filter(function (a) { return a.kind === 'checking'; })[0] || S.accounts[0] || {}).id;
    return [labeled('gr-name-' + k, 'Bill', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      labeled('gr-amt-' + k, 'Amount', h('input', { 'class': 'cell', type: 'text', id: 'gr-amt-' + k, inputmode: 'decimal', value: v.amount ? toInput(v.amount) : '', placeholder: '0.00' })),
      labeled('gr-day-' + k, 'Due day', h('input', { 'class': 'cell', type: 'text', id: 'gr-day-' + k, inputmode: 'numeric', value: v.day || '', placeholder: '1' })),
      h('div', {}, [h('label', { 'for': 'gr-acct-' + k, text: 'Paid from' }), selectInput('gr-acct-' + k, acctItems(), checking, function () {}, 'Paid from')])];
  }
  function subRow(k, v) {
    var card = (S.accounts.filter(function (a) { return a.kind === 'credit'; })[0] || S.accounts[0] || {}).id;
    var cat = S.categories.filter(function (c) { return c.name === 'Entertainment'; })[0] || S.categories.filter(function (c) { return c.name === 'Other'; })[0];
    return [labeled('gr-name-' + k, 'Name', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      labeled('gr-amt-' + k, 'Amount', h('input', { 'class': 'cell', type: 'text', id: 'gr-amt-' + k, inputmode: 'decimal', value: v.amount ? toInput(v.amount) : '', placeholder: '0.00' })),
      h('div', {}, [h('label', { 'for': 'gr-every-' + k, text: 'How often' }), selectInput('gr-every-' + k, EVERY_NAMES, 'month', function () {}, 'How often')]),
      labeled('gr-date-' + k, 'Next charge', h('input', { type: 'date', id: 'gr-date-' + k, value: v.date || S.today })),
      h('div', {}, [h('label', { 'for': 'gr-acct-' + k, text: 'Paid with' }), selectInput('gr-acct-' + k, acctItems(), card, function () {}, 'Paid with')]),
      h('div', {}, [h('label', { 'for': 'gr-cat-' + k, text: 'Category' }), selectInput('gr-cat-' + k, [['', 'No category']].concat(catItems()), cat ? cat.id : '', function () {}, 'Category')])];
  }
  function billsTotal() {
    var t = 0; realRows($('g-bills-list')).forEach(function (r) { var c = cents(r.getAttribute('data-k'), 'amt'); if (c > 0) t += c; });
    $('g-bill-total').textContent = t ? 'About ' + money(t) + ' a month in bills.' : '';
  }
  function subsTotal() {
    var per = { week: 52 / 12, month: 1, quarter: 1 / 3, year: 1 / 12 }, t = 0, n = 0;
    realRows($('g-subs')).forEach(function (r) { var k = r.getAttribute('data-k'), c = cents(k, 'amt'); if (val(k, 'name') && c > 0) { t += c * per[val(k, 'every') || 'month']; n++; } });
    $('g-sub-total').textContent = n ? n + (n === 1 ? ' subscription, about ' : ' subscriptions, about ') + money(Math.round(t)) + ' a month.' : '';
    return Math.round(t);
  }
  function guideCats() {
    var box = $('g-catpick'); clear(box);
    var have = {}; S.categories.forEach(function (c) { have[c.name] = 1; });
    PICK_CATS.forEach(function (n, i) {
      var cb = h('input', { type: 'checkbox', id: 'gc-' + i, value: n });
      cb.checked = !!(PICK_ON[n] || have[n]);
      box.appendChild(h('label', { 'class': 'check' }, [cb, document.createTextNode(n)]));
    });
    $('g-cat-own').value = '';
  }
  function showGuide() {
    var fresh = !S.settings.onboarded;
    G.steps = fresh ? GUIDE_ALL.slice() : ['pay', 'style', 'limits', 'done'];
    var inc = S.incomes[0];
    $('appView').hidden = true; $('guideView').hidden = false;
    $('g-freq').value = inc && inc.schedule ? inc.schedule : 'semimonthly';
    $('g-pay').value = inc ? toInput(inc.amount) : '';
    $('g-varies').checked = !!(inc && inc.varies);
    guidePay();
    exampleRows($('g-cards'), cardRow, { name: 'Visa card', owed: 45000, limit: 300000 });
    exampleRows($('g-saves'), saveRow, { name: 'Emergency fund', kind: 'emergency', balance: 100000, goal: 500000 });
    exampleRows($('g-bills-list'), billRow, { name: 'Rent', amount: 120000, day: 1 });
    exampleRows($('g-subs'), subRow, { name: 'Netflix', amount: 1549 });
    $('g-cash').checked = false;
    TOOL_NAMES.forEach(function (x) { $('gt-' + x[0]).checked = toolOn(x[0]); });
    guideCats(); billsTotal(); subsTotal();
    G.fresh = fresh;
    $('banner').hidden = true;
    var resume = fresh && S.settings.guide_step && G.steps.indexOf(S.settings.guide_step) > -1 ? S.settings.guide_step : G.steps[0];
    guideStep(resume);
  }
  function hideGuide() { $('guideView').hidden = true; $('appView').hidden = false; }
  function guideStep(key) {
    G.step = key;
    Object.keys(GUIDE_EL).forEach(function (k) { $(GUIDE_EL[k]).hidden = k !== key; });
    var at = G.steps.indexOf(key), n = G.steps.length;
    $('g-step').textContent = key === 'done' ? 'Done' : 'Step ' + (at + 1) + ' of ' + (n - 1);
    $('g-bar').style.width = Math.round((at + 1) / n * 100) + '%';
    $('g-back').hidden = at === 0 || key === 'done';
    $('g-later').hidden = !G.fresh || key === 'done';
    $('g-skip').hidden = key === 'done' || key === 'limits' || key === 'style';
    $('g-skip').textContent = 'Skip this step';
    $('g-next').textContent = key === 'limits' ? 'Save my budget' : key === 'done' ? 'Go to my budget' : 'Next';
    setMsg('guideMsg', '', false);
    // lists made before your cards and categories existed: draw the example again with them
    if (key === 'bills' && !realRows($('g-bills-list')).length) exampleRows($('g-bills-list'), billRow, { name: 'Rent', amount: 120000, day: 1 });
    if (key === 'subs' && !realRows($('g-subs')).length) exampleRows($('g-subs'), subRow, { name: 'Netflix', amount: 1549 });
    if (!S.settings.onboarded) api('PUT', '/api/guide/step', { step: key }).catch(function () {});
    var first = { pay: $('g-pay'), spending: $('gc-0'), style: document.querySelector('input[name=g-style]:checked'), limits: $('g-cats').querySelector('input') }[key];
    if (first) first.focus(); else window.scrollTo(0, 0);
  }
  function nextStep() { guideStep(G.steps[G.steps.indexOf(G.step) + 1]); }
  function guideTotals() {
    var sum = $('g-sum'); clear(sum);
    var limits = 0, bad = false;
    G.cats.forEach(function (c) { var v = guideMoney('g-cat-' + c.id); if (!(v >= 0)) bad = true; else limits += v; });
    var plan = guideMoney('g-plan'); if (!(plan >= 0)) bad = true;
    function row(label, value, cls, strong) {
      sum.appendChild(h('div', { 'class': strong ? 'strong' : '' }, [h('dt', { text: label }), h('dd', { 'class': cls || '', text: value })]));
    }
    row('Take-home pay', money(G.pay));
    row('Bills and subscriptions', money(G.bills));
    row('Savings', money(plan || 0));
    row('Spending limits', money(limits));
    var left = G.pay - G.bills - (plan || 0) - limits;
    row(left < 0 ? 'Over your pay by' : 'Left over', money(Math.abs(left)), left < 0 ? 'neg' : '', true);
    return bad ? null : { plan: plan, limits: G.cats.map(function (c) { return { id: c.id, monthly_limit: guideMoney('g-cat-' + c.id) }; }) };
  }
  function guideLimits(r, style) {
    G.cats = r.categories;
    $('g-lede').textContent = style === 'scratch'
      ? 'Type a monthly limit for each kind of spending. Leave any at $0 to skip it.'
      : r.tight ? 'Your bills take more than half your pay, so these split what\u2019s left after bills and savings. Change any of them to fit how you really spend.'
      : 'These are a starting point from your pay. Change any of them to fit how you really spend.';
    var box = $('g-cats'); clear(box);
    function field(id, label, c) {
      var inp = h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', value: toInput(c) });
      inp.addEventListener('input', guideTotals);
      box.appendChild(h('div', { 'class': 'limit' }, [h('label', { 'for': id, text: label }), inp]));
    }
    r.categories.forEach(function (c) { field('g-cat-' + c.id, c.name, c.monthly_limit); });
    field('g-plan', 'Savings each month', r.plan);
    guideTotals();
  }
  // How you're paid decides what the amount means and what a month comes to.
  var FREQ_TEXT = {
    semimonthly: ['Each paycheck, after taxes', 'The amount that reaches your bank each payday.'],
    biweekly: ['Each paycheck, after taxes', 'The amount that reaches your bank each payday.'],
    weekly: ['Each paycheck, after taxes', 'The amount that reaches your bank each payday.'],
    monthly: ['Your monthly paycheck, after taxes', 'The amount that reaches your bank.'],
    irregular: ['A slow month, after taxes', 'For contract, gig or commission pay. Budget on a slow month, and put the extra from good months toward savings or goals. When you get paid, add it with + and pick Income.']
  };
  function guidePay() {
    var f = $('g-freq').value, per = guideMoney('g-pay');
    $('g-pay-label').textContent = FREQ_TEXT[f][0]; $('g-pay-hint').textContent = FREQ_TEXT[f][1];
    $('g-anchor-box').hidden = !(f === 'biweekly' || f === 'weekly');
    $('g-week-box').hidden = f !== 'biweekly';
    var wk = $('g-week'), keep = wk.value; clear(wk);
    weekChoices(+$('g-dow').value).forEach(function (c) { wk.appendChild(opt(c[0], c[1])); });
    if (keep && [].some.call(wk.options, function (o) { return o.value === keep; })) wk.value = keep;
    $('g-varies').closest('.q-next').hidden = f === 'irregular';
    if ($('g-varies').checked && f !== 'irregular') $('g-pay-hint').textContent = 'Pick a typical check, or a slow one to be safe. The app asks what came in on each payday.';
    var monthly = per > 0 ? Math.round(per * PER_MONTH[f]) : 0, line = $('g-pay-month');
    line.hidden = !(monthly && f !== 'monthly' && f !== 'irregular');
    if (!line.hidden) line.textContent = 'That’s about ' + money(monthly) + ' a month' + (f === 'biweekly' ? ' (some months have three paychecks).' : f === 'weekly' ? ' (some months have five paychecks).' : '.');
    return monthly;
  }
  function seq(list, fn) { return list.reduce(function (p, x) { return p.then(function () { return fn(x); }); }, Promise.resolve()); }
  function fail(err) { setMsg('guideMsg', plain(err), true); }
  function guideNext(e) {
    e.preventDefault();
    var k = G.step;
    if (k === 'pay') {
      var f = $('g-freq').value, per = guideMoney('g-pay');
      if (!(per > 0)) return setMsg('guideMsg', f === 'irregular' ? 'Type what a slow month brings in, or skip this step.' : 'Type what one paycheck brings in, or skip this step.', true);
      G.pay = guidePay();
      var body = { name: f === 'irregular' ? 'Work' : 'Pay', amount: per, schedule: f, day1: 1, day2: f === 'semimonthly' ? 15 : null,
        anchor: f === 'biweekly' ? $('g-week').value : f === 'weekly' ? nextDow(+$('g-dow').value, 0) : null, varies: f !== 'irregular' && $('g-varies').checked };
      var inc = S.incomes[0];
      return (inc ? api('PUT', '/api/incomes/' + inc.id, Object.assign({}, body, { name: inc.name, hourly_rate: inc.hourly_rate, shift_hours: inc.shift_hours, keep_pct: inc.keep_pct }))
        : api('POST', '/api/incomes', body)).then(load).then(nextStep).catch(fail);
    }
    if (k === 'accounts') {
      var cards = [], bad = false;
      realRows($('g-cards')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), lim = cents(q, 'lim'), owed = cents(q, 'owed');
        if (!name && !lim && !owed) return;
        if (!name || !(lim >= 0) || !(owed >= 0)) bad = true; else cards.push({ name: name, kind: 'credit', credit_limit: lim, owed: owed });
      });
      if (bad) return setMsg('guideMsg', 'Each card needs a name, and amounts need to be numbers.', true);
      if ($('g-cash').checked) cards.push({ name: 'Cash', kind: 'cash' });
      return (cards.length ? api('POST', '/api/guide/setup', { accounts: cards, categories: [] }).then(load) : Promise.resolve()).then(nextStep).catch(fail);
    }
    if (k === 'savings') {
      var pots = [], badS = false;
      realRows($('g-saves')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), b = cents(q, 'bal'), g = cents(q, 'goal');
        if (!name && !b && !g) return;
        if (!name || !(b >= 0) || !(g >= 0)) badS = true; else pots.push({ name: name, kind: val(q, 'kind') || 'hysa', balance: b, goal: g });
      });
      if (badS) return setMsg('guideMsg', 'Each account needs a name, and amounts need to be numbers.', true);
      return (pots.length ? api('POST', '/api/guide/setup', { accounts: pots, categories: [] }).then(load) : Promise.resolve()).then(nextStep).catch(fail);
    }
    if (k === 'spending') {
      var cats = [].slice.call($('g-catpick').querySelectorAll('input:checked')).map(function (c) { return c.value; })
        .concat($('g-cat-own').value.split(',').map(function (x) { return x.trim().slice(0, 60); }).filter(Boolean));
      if (!cats.length) return setMsg('guideMsg', 'Pick at least one thing you spend on.', true);
      return api('POST', '/api/guide/setup', { accounts: [], categories: cats }).then(load).then(nextStep).catch(fail);
    }
    if (k === 'bills') {
      var bills = [], badB = false;
      realRows($('g-bills-list')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), a = cents(q, 'amt'), d = parseInt(val(q, 'day') || '1', 10);
        if (!name && !a) return;
        if (!name || !(a > 0) || !(d >= 1 && d <= 31)) badB = true; else bills.push({ name: name, amount: a, due_day: d, account_id: +val(q, 'acct') });
      });
      if (badB) return setMsg('guideMsg', 'Each bill needs a name, an amount and a due day from 1 to 31.', true);
      return seq(bills, function (b) { return api('POST', '/api/bills', b); }).then(load).then(nextStep).catch(fail);
    }
    if (k === 'subs') {
      var subs = [], badU = false;
      realRows($('g-subs')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), a = cents(q, 'amt'), d = val(q, 'date'), cat = val(q, 'cat');
        if (!name && !a) return;
        if (!name || !(a > 0) || !d) badU = true;
        else subs.push({ name: name, amount: a, every: val(q, 'every') || 'month', start_date: d, account_id: +val(q, 'acct'), category_id: cat ? +cat : null, active: true });
      });
      if (badU) return setMsg('guideMsg', 'Each subscription needs a name, an amount and its next charge date.', true);
      return seq(subs, function (x) { return api('POST', '/api/subscriptions', x); }).then(load).then(nextStep).catch(fail);
    }
    if (k === 'tools') {
      var picked = TOOL_NAMES.map(function (x) { return x[0]; }).filter(function (x) { return $('gt-' + x).checked; });
      return savePrefs({ tools: picked }, null).then(function () { applyTools(); nextStep(); }).catch(fail);
    }
    if (k === 'style') {
      if (!G.pay) { var i0 = S.incomes[0]; G.pay = i0 ? Math.round(i0.amount * PER_MONTH[i0.schedule]) : 0; }
      var perMonth = { week: 52 / 12, month: 1, quarter: 1 / 3, year: 1 / 12 };
      G.bills = S.bills.reduce(function (a, b) { return a + b.amount; }, 0) +
        S.subscriptions.reduce(function (a, x) { return a + (x.active ? Math.round(x.amount * perMonth[x.every]) : 0); }, 0);
      var style = document.querySelector('input[name=g-style]:checked').value;
      return api('POST', '/api/guide/suggest', { style: style, pay: G.pay, bills: G.bills })
        .then(function (r) { guideLimits(r, style); nextStep(); }).catch(fail);
    }
    if (k === 'limits') {
      var lim = guideTotals();
      if (!lim) return setMsg('guideMsg', 'Every amount needs to be a number, $0 or more.', true);
      lim.month = month; lim.pay = null;
      return api('POST', '/api/guide/done', lim).then(load).then(nextStep).catch(fail);
    }
    hideGuide(); selectTab(0, false); window.scrollTo(0, 0);   // done: to Overview
  }
  function guideSkip() {   // skip this one step
    if (G.step === 'done') return;
    nextStep();
  }
  function guideLater() {   // stop the guide for now; it stays in Plan, Setup
    api('POST', '/api/guide/skip', {}).then(function () { hideGuide(); return load(); }).catch(fail);
  }

  /* ---------- login, first-run setup ---------- */
  var SESSION = null;
  function start() {
    return api('GET', '/api/session').then(function (sess) {
      SESSION = sess;
      if (sess.build && BUILD && sess.build !== BUILD) {   // this page is an old copy: get the new one, once
        var tried = null; try { tried = sessionStorage.getItem('budget.reloadedFor'); sessionStorage.setItem('budget.reloadedFor', sess.build); } catch (e) { /* storage blocked */ }
        if (tried !== sess.build) { location.reload(); return; }
        newVersion();
      }
      // a password reset link: take the token out of the address bar, then ask for the new password
      var m = /[?&]reset=([A-Za-z0-9_-]{20,100})/.exec(location.search);
      if (m) { RESET_TOKEN = m[1]; history.replaceState(null, '', location.pathname); }
      if (RESET_TOKEN && !sess.setup_needed) return showAuth('reset');
      var inv = /[?&]invite=([A-Za-z0-9_-]{20,100})/.exec(location.search);
      if (inv) { INVITE = inv[1]; history.replaceState(null, '', location.pathname); }
      if (INVITE && !sess.setup_needed) return openInvite();   // even when this browser is signed in as someone else
      if (sess.setup_needed) showAuth('setup');
      else if (!sess.user) showAuth(sess.mode === 'cloudflare' ? 'denied' : 'login', sess.error);
      else showApp();
    }).catch(showError);
  }
  function showAuth(which, msg) {
    S = null;
    $('appView').hidden = true; $('guideView').hidden = true; $('who').textContent = '';
    $('profile').hidden = true; $('monthNav').hidden = true; $('brand').hidden = false;
    $('authView').hidden = false;
    $('loginForm').hidden = which !== 'login';
    $('forgotForm').hidden = which !== 'forgot';
    $('codeForm').hidden = which !== 'code';
    $('joinForm').hidden = which !== 'join';
    $('resetForm').hidden = which !== 'reset';
    $('forgotLink').hidden = !SESSION.email_reset;
    $('setupForm').hidden = which !== 'setup';
    $('deniedBox').hidden = which !== 'denied';
    $('deniedMsg').textContent = msg || 'Sign in through Cloudflare Access, then reload this page.';
    [].forEach.call(document.querySelectorAll('.pw-only'), function (el) { el.hidden = SESSION.mode !== 'password'; });
    var first = { login: $('l-user'), setup: $('s-name'), forgot: $('f-who'), reset: $('r-pass'), code: $('c-code'), join: $('j-name') }[which] || null;
    if (first) first.focus();
  }
  function showApp() {
    $('authView').hidden = true; $('appView').hidden = false;
    $('profile').hidden = false; $('monthNav').hidden = false; $('brand').hidden = true;
    $('logoutBtn').hidden = SESSION.mode !== 'password';

    showWho();
    // View-only people see the budget without the controls that would change it.
    document.body.classList.toggle('readonly', SESSION.user.role === 'viewer');
    applyLook(SESSION.user.prefs);
    var startId = { purchases: 'tab-purchases', bills: 'tab-bills', subscriptions: 'tab-bills', reports: 'tab-reports' }[SESSION.user.prefs.start];
    selectTab(startId ? tabs.indexOf($(startId)) : 0, false);
    if (location.hash) history.replaceState(null, '', location.pathname);   // drop an old #2026-12 from the address
    var kept = null, now = new Date();
    try { kept = sessionStorage.getItem(MONTH_KEY); } catch (e) { kept = null; }
    setMonth(/^\d{4}-(0[1-9]|1[0-2])$/.test(kept || '') ? kept : now.getFullYear() + '-' + pad(now.getMonth() + 1));
  }
  var RESET_TOKEN = null, TICKET = null, INVITE = null;
  var CHECKIN = null;
  function openCheckin() {
    CHECKIN = month; selectTab(0, false); renderNewMonth(); window.scrollTo(0, 0); $('h-newmonth').setAttribute('tabindex', '-1'); $('h-newmonth').focus();
  }
  var APP_HOME = 'https://github.com/the-best-Knight/budget';   // where people get their own copy   // the month whose balance check was opened from Setup
  function openInvite() {
    api('GET', '/api/invite?token=' + encodeURIComponent(INVITE)).then(function (r) {
      $('j-title').textContent = r.own ? 'Start your own budget' : 'Join ' + r.household;
      $('j-lede').textContent = r.own ? r.from + ' invited you to keep your own budget here. Nobody else sees it.'
        : r.from + ' invited you to share their budget' + (r.role === 'viewer' ? ' (you can look but not change things).' : '.');
      if (SESSION.user) $('j-lede').textContent += ' This browser is signed in as ' + SESSION.user.username + '. Making a new account signs that one out here.';
      $('j-house-box').hidden = !r.own;
      $('j-back-box').hidden = !SESSION.user;
      showAuth('join');
    }).catch(function (err) { INVITE = null; if (SESSION.user) { showApp(); showError(err); } else { showAuth('login'); setMsg('loginMsg', plain(err), true); } });
  }
  function doJoin(e) {
    e.preventDefault();
    var a = $('j-pass').value;
    if (a.length < 10) return setMsg('joinMsg', 'The password needs at least 10 characters.', true);
    if (a !== $('j-pass2').value) return setMsg('joinMsg', 'The passwords don\u2019t match.', true);
    var name = $('j-name').value.trim();
    (SESSION.user ? api('POST', '/api/logout', {}).then(function () { SESSION.user = null; $('j-back-box').hidden = true; }) : Promise.resolve()).then(function () { return api('POST', '/api/invite/accept', { token: INVITE, name: name, username: $('j-user').value.trim(), password: a,
      household: $('j-house').value.trim() || (name ? name + '\u2019s budget' : '') }); })
      .then(function () { INVITE = null; $('j-pass').value = $('j-pass2').value = ''; hideAllPasswords(); return start(); })
      .catch(function (err) { setMsg('joinMsg', plain(err), true); });
  }
  function doCode(e) {
    e.preventDefault();
    var code = $('c-code').value.trim();
    if (!code) return setMsg('codeMsg', 'Type the code from your app.', true);
    api('POST', '/api/login/code', { ticket: TICKET, code: code }).then(function () { TICKET = null; setMsg('codeMsg', '', false); return start(); })
      .catch(function (err) { $('c-code').value = ''; setMsg('codeMsg', plain(err), true); if (err.status === 401 && /too long/.test(err.message)) showAuth('login'); $('c-code').focus(); });
  }
  function doForgot(e) {
    e.preventDefault();
    var who = $('f-who').value.trim();
    if (!who) return setMsg('forgotMsg', 'Type your username or email.', true);
    api('POST', '/api/password/forgot', { who: who }).then(function (r) { setMsg('forgotMsg', r.message, false); })
      .catch(function (err) { setMsg('forgotMsg', plain(err), true); });
  }
  function doReset(e) {
    e.preventDefault();
    var a = $('r-pass').value, b = $('r-pass2').value;
    if (a.length < 10) return setMsg('resetMsg', 'The password needs at least 10 characters.', true);
    if (a !== b) return setMsg('resetMsg', 'The passwords don\u2019t match.', true);
    api('POST', '/api/password/reset', { token: RESET_TOKEN, password: a }).then(function () {
      RESET_TOKEN = null; $('r-pass').value = ''; $('r-pass2').value = ''; hideAllPasswords();
      showAuth('login'); setMsg('loginMsg', 'Password changed. Log in with your new one.', false);
    }).catch(function (err) { setMsg('resetMsg', plain(err), true); });
  }
  function doLogin(e) {
    e.preventDefault();
    var p = $('l-pass');
    api('POST', '/api/login', { username: $('l-user').value.trim(), password: p.value })
      .then(function (r) {
        p.value = ''; hideAllPasswords(); setMsg('loginMsg', '', false);
        if (r.two_step) { TICKET = r.ticket; $('c-code').value = ''; setMsg('codeMsg', '', false); return showAuth('code'); }
        return start();
      })
      .catch(function (err) { p.value = ''; setMsg('loginMsg', plain(err), true); p.focus(); });
  }
  function doSetup(e) {
    e.preventDefault();
    var pw = SESSION.mode === 'password';
    if (pw && $('s-pass').value.length < 10) return setMsg('setupMsg', 'The password needs at least 10 characters.', true);
    if (pw && $('s-pass').value !== $('s-pass2').value) return setMsg('setupMsg', 'The passwords don\u2019t match.', true);
    var name = $('s-name').value.trim();
    if (!$('s-code').value.trim()) return setMsg('setupMsg', 'Type the setup code from the command below.', true);
    api('POST', '/api/setup', { code: $('s-code').value.trim(), household: name ? name + '\u2019s budget' : 'My budget', name: name,
      username: pw ? $('s-user').value.trim() : null, password: pw ? $('s-pass').value : null })
      .then(function () { $('s-pass').value = $('s-pass2').value = ''; hideAllPasswords(); return start(); })
      .catch(function (err) { setMsg('setupMsg', plain(err), true); });
  }
  function doLogout() {
    api('POST', '/api/logout', {}).then(start).catch(showError);
  }

  /* ---------- dropdowns that look the same everywhere ---------- */
  // Every <select> gets a drawn button and list on top. The real <select> stays in the page,
  // hidden, and keeps the value and the change events, so the rest of the code doesn't change.
  // Options with data-light and data-dark show a two-shade color dot.
  var openDD = null;
  function ddDot(o) {
    if (!o || !o.getAttribute('data-light')) return null;
    var dot = h('span', { 'class': 'dd-dot', 'aria-hidden': 'true' });
    dot.style.background = 'linear-gradient(90deg,' + o.getAttribute('data-light') + ' 50%,' + o.getAttribute('data-dark') + ' 50%)';
    return dot;
  }
  function ddRefresh(sel) {
    var dd = sel._dd; if (!dd) return;
    var o = sel.options[sel.selectedIndex];
    clear(dd.label);
    var dot = ddDot(o); if (dot) dd.label.appendChild(dot);
    dd.label.appendChild(document.createTextNode(o ? o.text : ''));
    dd.btn.disabled = sel.disabled;
  }
  function ddClose(focusBtn) {
    if (!openDD) return;
    var dd = openDD; openDD = null;
    dd.list.hidden = true; dd.btn.setAttribute('aria-expanded', 'false'); dd.wrap.classList.remove('open', 'up');
    if (focusBtn) dd.btn.focus();
  }
  function ddOpen(sel) {
    var dd = sel._dd; ddClose(false); if (sel.disabled) return;
    clear(dd.list);
    [].forEach.call(sel.options, function (o, i) {
      var li = h('li', { role: 'option', id: dd.id + '-o' + i, 'class': 'dd-opt', 'aria-selected': i === sel.selectedIndex ? 'true' : 'false', 'data-i': i }, [ddDot(o), o.text]);
      if (o.disabled) li.setAttribute('aria-disabled', 'true');
      dd.list.appendChild(li);
    });
    dd.list.hidden = false; dd.btn.setAttribute('aria-expanded', 'true'); dd.wrap.classList.add('open');
    var r = dd.btn.getBoundingClientRect();   // open upward when there's no room below
    if (window.innerHeight - r.bottom < Math.min(280, dd.list.scrollHeight) + 12 && r.top > window.innerHeight - r.bottom) dd.wrap.classList.add('up');
    openDD = dd;
    ddActive(dd, Math.max(0, sel.selectedIndex));
  }
  function ddActive(dd, i) {
    var items = dd.list.children; if (!items.length) return;
    i = Math.max(0, Math.min(items.length - 1, i)); dd.active = i;
    [].forEach.call(items, function (li, j) { li.classList.toggle('active', j === i); });
    dd.list.setAttribute('aria-activedescendant', items[i].id);
    var li = items[i], top = li.offsetTop, bottom = top + li.offsetHeight;
    if (top < dd.list.scrollTop) dd.list.scrollTop = top; else if (bottom > dd.list.scrollTop + dd.list.clientHeight) dd.list.scrollTop = bottom - dd.list.clientHeight;
  }
  function ddPick(sel, i) {
    if (sel.options[i] && sel.options[i].disabled) return;
    var changed = sel.selectedIndex !== i;
    sel.selectedIndex = i; ddRefresh(sel); ddClose(true);
    if (changed) sel.dispatchEvent(new Event('change', { bubbles: true }));
  }
  var ddN = 0;
  function enhanceSelect(sel) {
    if (sel._dd) return;
    var id = 'dd' + (++ddN), lab = sel.id && document.querySelector('label[for="' + sel.id + '"]');
    var btn = h('button', { type: 'button', 'class': 'dd-btn', 'aria-haspopup': 'listbox', 'aria-expanded': 'false', id: id + '-btn' });
    if (lab) { lab.id = lab.id || id + '-lab'; btn.setAttribute('aria-labelledby', lab.id + ' ' + id + '-btn'); lab.setAttribute('for', id + '-btn'); }
    else if (sel.getAttribute('aria-label')) btn.setAttribute('aria-label', sel.getAttribute('aria-label'));
    var label = h('span', { 'class': 'dd-label' });
    btn.appendChild(label);
    btn.appendChild(s('svg', { viewBox: '0 0 24 24', 'class': 'dd-chev', 'aria-hidden': 'true' })).appendChild(s('path', { d: 'm6 9 6 6 6-6' }));
    var list = h('ul', { role: 'listbox', 'class': 'dd-list', id: id + '-list', tabindex: '-1', hidden: true });
    if (lab) list.setAttribute('aria-labelledby', lab.id);
    list.setAttribute('data-title', lab ? lab.textContent : (sel.getAttribute('aria-label') || ''));
    var wrap = h('span', { 'class': 'dd' + (sel.className ? ' ' + sel.className : '') });
    sel.parentNode.insertBefore(wrap, sel);
    wrap.appendChild(sel); wrap.appendChild(btn); wrap.appendChild(list);
    sel.classList.add('dd-native'); sel.tabIndex = -1; sel.setAttribute('aria-hidden', 'true');
    sel._dd = { id: id, wrap: wrap, btn: btn, label: label, list: list, active: 0 };
    // keep the drawn label right when code sets .value directly
    var proto = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
    Object.defineProperty(sel, 'value', { configurable: true, get: function () { return proto.get.call(sel); },
      set: function (v) { proto.set.call(sel, v); ddRefresh(sel); } });
    sel.addEventListener('change', function () { ddRefresh(sel); });
    btn.addEventListener('click', function () { if (openDD && openDD.btn === btn) ddClose(true); else ddOpen(sel); });
    btn.addEventListener('keydown', function (e) {
      var dd = sel._dd, open = openDD === dd;
      if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); ddOpen(sel); return; }
      if (!open) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); ddActive(dd, dd.active + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); ddActive(dd, dd.active - 1); }
      else if (e.key === 'Home') { e.preventDefault(); ddActive(dd, 0); }
      else if (e.key === 'End') { e.preventDefault(); ddActive(dd, sel.options.length - 1); }
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ddPick(sel, dd.active); }
      else if (e.key === 'Escape') { e.preventDefault(); ddClose(true); }
      else if (e.key === 'Tab') ddClose(false);
      else if (e.key.length === 1) {   // type a letter to jump
        var k = e.key.toLowerCase(), n = sel.options.length;
        for (var j = 1; j <= n; j++) { var t = (dd.active + j) % n; if (sel.options[t].text.toLowerCase().charAt(0) === k) { ddActive(dd, t); break; } }
      }
    });
    list.addEventListener('mousedown', function (e) { e.preventDefault(); });   // keep focus on the button
    list.addEventListener('click', function (e) { var li = e.target.closest('.dd-opt'); if (li) ddPick(sel, +li.getAttribute('data-i')); });
    list.addEventListener('mousemove', function (e) { var li = e.target.closest('.dd-opt'); if (li) ddActive(sel._dd, +li.getAttribute('data-i')); });
    ddRefresh(sel);
  }
  function initDropdowns() {
    [].forEach.call(document.querySelectorAll('select'), enhanceSelect);
    // selects added later (every render builds new ones), and option lists that change
    new MutationObserver(function (muts) {
      muts.forEach(function (m) {
        if (m.target.tagName === 'SELECT') { ddRefresh(m.target); if (openDD && openDD === m.target._dd) ddClose(false); }
        [].forEach.call(m.addedNodes, function (n) {
          if (n.nodeType !== 1) return;
          if (n.tagName === 'SELECT') enhanceSelect(n);
          else [].forEach.call(n.querySelectorAll('select'), enhanceSelect);
        });
      });
    }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    // Money boxes: tapping selects what's there so typing replaces it, and commas go in as you type.
    var picked = null;
    function isNum(t) { return t && t.tagName === 'INPUT' && t.getAttribute('inputmode') === 'decimal'; }
    document.addEventListener('focusin', function (e) {
      var t = e.target;
      if (!isNum(t) || !t.value) return;
      picked = t;
      setTimeout(function () { if (document.activeElement === t) t.setSelectionRange(0, t.value.length); }, 0);
    });
    document.addEventListener('mouseup', function (e) {   // stop the click from undoing the selection
      if (picked && e.target === picked) e.preventDefault();
      picked = null;
    });
    document.addEventListener('beforeinput', function (e) { if (isNum(e.target)) e.target._was = e.target.value; }, true);
    document.addEventListener('input', function (e) {
      var t = e.target;
      if (!isNum(t) || t.hasAttribute('data-plain')) return;
      var old = t.value, at = t.selectionStart === null ? old.length : t.selectionStart;
      // Deleting just a comma would do nothing, so take the digit beside it too.
      if (/^delete/.test(e.inputType || '') && t._was && t._was.replace(/,/g, '') === old.replace(/,/g, '')) {
        if (e.inputType === 'deleteContentBackward' && at > 0) { old = old.slice(0, at - 1) + old.slice(at); at--; }
        else if (e.inputType === 'deleteContentForward') old = old.slice(0, at) + old.slice(at + 1);
      }
      var keep = old.slice(0, at).replace(/[^\d.-]/g, '').length, nv = commas(old);
      if (nv === old) return;
      t.value = nv;
      var pos = 0;
      for (var seen = 0; pos < nv.length && seen < keep; pos++) if (/[\d.-]/.test(nv[pos])) seen++;
      t.setSelectionRange(pos, pos);
    }, true);
    document.addEventListener('mousedown', function (e) {
      if (openDD && !openDD.list.contains(e.target) && !openDD.btn.contains(e.target)) ddClose(false);   // includes the phone backdrop
    });
    window.addEventListener('resize', function () { ddClose(false); });
  }

  function init() {
    initDropdowns();
    initLook();
    $('loginForm').addEventListener('submit', doLogin);
    $('forgotForm').addEventListener('submit', doForgot);
    $('joinForm').addEventListener('submit', doJoin);
    $('j-back').addEventListener('click', function () { INVITE = null; showApp(); });
    $('s-copy').addEventListener('click', function () {
      var b = this; try { navigator.clipboard.writeText($('s-cmd').textContent).then(function () { b.textContent = 'Copied'; setTimeout(function () { b.textContent = 'Copy'; }, 1500); }); } catch (e) { /* select it by hand */ }
    });
    $('codeForm').addEventListener('submit', doCode);
    $('codeBack').addEventListener('click', function () { TICKET = null; showAuth('login'); });
    $('resetForm').addEventListener('submit', doReset);
    $('forgotLink').addEventListener('click', function () { $('f-who').value = $('l-user').value.trim(); setMsg('forgotMsg', '', false); showAuth('forgot'); });
    $('forgotBack').addEventListener('click', function () { showAuth('login'); });
    $('setupForm').addEventListener('submit', doSetup);
    $('logoutBtn').addEventListener('click', doLogout);
    initMenu();
    addReveal($('authView'));
    $('themeBtn').addEventListener('click', toggleTheme);
    document.addEventListener('click', function (e) {
      if (document.body.classList.contains('privacy') && !document.body.classList.contains('revealed') && e.target.closest('.hero-number,.ledger dd,.bill-amt,.cat-amt,.legend .am,#purchBody td.r,.summary,#chartCap,.hero-sub,.stat-value,.money')) {
        document.body.classList.add('revealed');
      }
    });
    if (darkQuery && darkQuery.addEventListener) darkQuery.addEventListener('change', showThemeBtn);
    start();
    $('prevMonth').addEventListener('click', function () { setMonth(shiftMonth(month, -1)); });
    $('nextMonth').addEventListener('click', function () { setMonth(shiftMonth(month, 1)); });
    $('addForm').addEventListener('submit', addPurchase);
    $('addBtn').addEventListener('click', openAdd);
    $('f-card').addEventListener('change', savingsHint);
    $('f-date').addEventListener('change', nextLabel);
    $('addClose').addEventListener('click', closeAdd);
    $('addSheet').addEventListener('click', function (e) { if (e.target === $('addSheet')) closeAdd(); });   // tap outside
    $('payClose').addEventListener('click', closePaySheet);
    $('paySheet').addEventListener('click', function (e) { if (e.target === $('paySheet')) closePaySheet(); });
    $('addSheet').addEventListener('close', function () { if (openDD) ddClose(false); $('addBtn').focus(); });
    $('f-spent').addEventListener('click', function () { setMode('spent'); });
    $('f-refund').addEventListener('click', function () { setMode('refund'); });
    $('f-income').addEventListener('click', function () { setMode('income'); });
    $('f-store').addEventListener('input', autoLabel);
    $('q').addEventListener('input', renderPurchases);
    $('filterBtn').addEventListener('click', function () {
      var box = $('filterBox'); box.hidden = !box.hidden; this.setAttribute('aria-expanded', box.hidden ? 'false' : 'true');
    });
    $('sortBy').addEventListener('change', renderPurchases);
    $('cardFilter').addEventListener('change', renderPurchases);
    $('exportBtn').addEventListener('click', exportCsv);
    $('guideForm').addEventListener('submit', guideNext);
    setupSlides();
    $('g-back').addEventListener('click', function () { guideStep(G.steps[G.steps.indexOf(G.step) - 1]); });
    $('g-skip').addEventListener('click', guideSkip);
    $('g-sub-add').addEventListener('click', function () { addRow($('g-subs'), subRow, {}, false).querySelector('input').focus(); });
    $('g-card-add').addEventListener('click', function () { addRow($('g-cards'), cardRow, {}, false).querySelector('input').focus(); });
    $('g-save-add').addEventListener('click', function () { addRow($('g-saves'), saveRow, {}, false).querySelector('input').focus(); });
    $('g-bill-add').addEventListener('click', function () { addRow($('g-bills-list'), billRow, {}, false).querySelector('input').focus(); });
    $('g-bills-list').addEventListener('input', billsTotal); $('g-bills-list').addEventListener('rows', billsTotal);
    $('g-subs').addEventListener('input', subsTotal); $('g-subs').addEventListener('rows', subsTotal);
    $('g-later').addEventListener('click', guideLater);
    $('g-freq').addEventListener('change', guidePay);
    $('g-dow').addEventListener('change', guidePay);
    $('g-varies').addEventListener('change', guidePay);
    $('g-pay').addEventListener('input', guidePay);
    $('repSpan').addEventListener('change', renderReports);
    $('repMode').addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      REP_MODE = b.getAttribute('data-mode');
      [].forEach.call($('repMode').children, function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
      if (REPORT) { drawChart12(REPORT.months); drawDetail(REPORT.months); }
    });
    // phones: the Plan pages have a back button to the Plan hub
    [].forEach.call(document.querySelectorAll('[data-back]'), function (b) { b.addEventListener('click', function () { selectTab(tabs.indexOf($('tab-plan')), true); }); });
  }
  init();
})();
