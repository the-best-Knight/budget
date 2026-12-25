(function () {
  'use strict';

  /* ---------- state ---------- */
  var S = null;                 // last response from /api/state
  var month = null;             // 'YYYY-MM' being viewed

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
  function money(cents) { return fmt.format((cents || 0) / 100).replace('-', '\u2212'); }   // a real minus sign, the same width as +
  function toInput(cents) { return cents === null || cents === undefined ? '' : commas((cents / 100).toFixed(2)); }
  function toCents(raw) { var n = parseFloat(String(raw).replace(/[$,\s]/g, '')); return isFinite(n) ? Math.round(n * 100) : NaN; }
  function inputCents(inp) { var v = inp.value.trim(); return v === '' ? 0 : toCents(v); }   // an empty box is 0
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
  /* One press, one request. The button that started a save is marked busy until it finishes, and
     presses on a busy button are ignored, so a double tap can't send the same thing twice. Safari
     doesn't focus a tapped button, so the last button pressed (by tap, click or Enter) is what
     counts, if it was pressed just now. A button with data-busy-label says what's happening. */
  var lastPress = null;
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('button');
    if (!b) return;
    if (b.hasAttribute('data-busy')) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    lastPress = { btn: b, at: Date.now() };
  }, true);
  document.addEventListener('submit', function (e) {
    var b = e.submitter || (e.target.querySelector && e.target.querySelector('[type=submit]'));
    if (b && b.hasAttribute('data-busy')) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    if (b) lastPress = { btn: b, at: Date.now() };
  }, true);
  function busy(method) {
    var p = lastPress;
    if (method === 'GET' || !p || Date.now() - p.at > 1000 || !p.btn.isConnected || p.btn.hasAttribute('data-busy')) return function () {};
    var b = p.btn, label = b.getAttribute('data-busy-label'), was = b.textContent;
    lastPress = null;
    b.setAttribute('data-busy', ''); b.setAttribute('aria-busy', 'true');
    if (label) b.textContent = label;
    return function () {
      b.removeAttribute('data-busy'); b.removeAttribute('aria-busy');
      if (label && b.textContent === label) b.textContent = was;
    };
  }
  /* Some things need the password typed in the last 15 minutes (the server says 428). Ask for it
     once, then send the same request again. Cancel leaves everything as it was. */
  function api(method, path, body) {
    return apiOnce(method, path, body).catch(function (e) {
      if (e.status !== 428) throw e;
      return confirmPassword().then(function () { return apiOnce(method, path, body); });
    });
  }
  function confirmPassword() {
    var d = $('confirmSheet'), f = $('confirmForm'), inp = $('confirm-pass'), msg = $('confirmMsg');
    inp.value = ''; msg.textContent = ''; msg.className = 'status';
    return new Promise(function (ok, fail) {
      var done = false;
      f.onsubmit = function (e) {
        e.preventDefault();
        apiOnce('POST', '/api/me/confirm', { password: inp.value }).then(function () { done = true; d.close(); })
          .catch(function (err) { msg.textContent = err.message; msg.className = 'status err'; inp.select(); });
      };
      $('confirm-no').onclick = function () { d.close(); };
      d.onclose = function () {
        d.onclose = null; inp.value = '';
        if (done) ok(); else { var e = new Error('Cancelled. Nothing was changed.'); e.status = 428; fail(e); }
      };
      d.showModal(); inp.focus();
    });
  }
  function apiOnce(method, path, body) {
    var done = busy(/\/subscription-charges$/.test(path) ? 'GET' : method);   // part of loading, not a button's save
    var o = { method: method, headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin' };
    if (body !== undefined) o.body = JSON.stringify(body);
    var req = fetch(path, o).then(function (r) {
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
    req.then(done, done);   // the button is ready again however it ended
    return req;
  }
  // The banner at the top: errors stay until closed, good news goes away on its own after a few seconds.
  /* A message that goes away by itself waits while you're reading it: the countdown pauses while
     the pointer is over it, while keyboard focus is inside it, and while the tab is hidden, then
     carries on with the time that was left. */
  function holdOpen(el, ms, done) {
    var left = ms, started = 0, timer = null, reading = false, over = false;
    function run() {
      if (over || timer || reading || document.hidden) return;
      started = Date.now(); timer = setTimeout(finish, left); el.classList.remove('paused');
    }
    function hold() {
      el.classList.add('paused');
      if (!timer) return;
      clearTimeout(timer); timer = null; left = Math.max(800, left - (Date.now() - started));
    }
    function enter() { reading = true; hold(); }
    function leave() { reading = false; run(); }
    function seen() { if (document.hidden) hold(); else run(); }
    function stop() {
      over = true; clearTimeout(timer); timer = null; el.classList.remove('paused');
      ['mouseenter', 'focusin'].forEach(function (e) { el.removeEventListener(e, enter); });
      ['mouseleave', 'focusout'].forEach(function (e) { el.removeEventListener(e, leave); });
      document.removeEventListener('visibilitychange', seen);
    }
    function finish() { stop(); done(); }
    ['mouseenter', 'focusin'].forEach(function (e) { el.addEventListener(e, enter); });
    ['mouseleave', 'focusout'].forEach(function (e) { el.addEventListener(e, leave); });
    document.addEventListener('visibilitychange', seen);
    run();
    return { stop: stop };
  }
  var bannerHold = null;
  function banner(text, ok, retry) {
    var b = $('banner'); if (bannerHold) bannerHold.stop();
    clear(b);
    b.appendChild(h('span', { text: text }));
    if (retry) b.appendChild(h('button', { 'class': 'btn small banner-retry', type: 'button', text: 'Try again', onclick: function () { b.hidden = true; retry(); } }));
    b.appendChild(h('button', { 'class': 'banner-x', type: 'button', 'aria-label': 'Dismiss', text: '\u00d7', onclick: function () { b.hidden = true; if (bannerHold) bannerHold.stop(); } }));
    b.className = ok ? 'banner ok' : 'banner'; b.hidden = false;
    if (ok) bannerHold = holdOpen(b, Math.min(10000, 4000 + text.length * 50), function () { b.hidden = true; });   // longer messages stay a bit longer
  }
  // With `retry`, a lost connection or a server error offers Try again. Mistakes in what was typed,
  // or things you're not allowed to do, just say what's wrong: trying again wouldn't help.
  function showError(e, retry) {
    var again = typeof retry === 'function' && e && (e.status === 0 || e.status >= 500);
    banner(plain(e), false, again ? retry : null);
  }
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
    var b = $('banner'); if (bannerHold) bannerHold.stop();   // stays until refreshed clear(b);
    b.appendChild(h('span', { text: 'There\u2019s a newer version of the app.' }));
    b.appendChild(h('button', { 'class': 'btn small', type: 'button', text: 'Refresh', onclick: function () { location.reload(); } }));
    b.className = 'banner ok'; b.hidden = false;
  }
  // A phone keeps the app open for days, so look again whenever it comes back to the front, and now and then.
  function checkVersion() { if (!NEW_SHOWN && SESSION) api('GET', '/api/session').catch(function () {}); }
  // Back after a minute or more: someone else may have added things and the day may have changed,
  // so reload, unless a sheet is open or you're typing. Viewing this month follows into a new one.
  var AWAY = 0;
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState !== 'visible') { AWAY = Date.now(); return; }
    checkVersion();
    var el = document.activeElement, typing = el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
    if (!S || !AWAY || Date.now() - AWAY < 60000 || typing || document.querySelector('dialog[open]')) return;
    var was = S.today.slice(0, 7);
    load().then(function () { if (month === was && S.today.slice(0, 7) !== was) setMonth(S.today.slice(0, 7)); });
  });
  setInterval(checkVersion, 15 * 60 * 1000);
  function notice(text) { banner(text, true); }
  function load() {
    var admin = SESSION && SESSION.user && SESSION.user.is_admin;
    // The month's subscription charges become purchases first; if that fails the month still loads.
    var charges = api('POST', '/api/months/' + encodeURIComponent(month) + '/subscription-charges', {}).catch(function () { return null; });
    return charges.then(function () { return Promise.all([
      api('GET', '/api/state?month=' + encodeURIComponent(month)),
      admin ? api('GET', '/api/admin/users') : Promise.resolve(null)
    ]); }).then(function (res) {
      S = res[0]; S.admin = res[1]; REPORT = null; HERO_HIST = null; $('banner').hidden = true; render();
      if (S.settings.onboarded === 0 && $('guideView').hidden) showGuide();
      else if (SESSION.user.prefs.welcomed === false && $('guideView').hidden) showHello();
      else if ((SESSION.user.notices || []).length && $('guideView').hidden) showNotices();
    }).catch(function (e) { if (e.status === 401 || e.status === 403) start(); else showError(e, load); });
  }
  /* The server said no: say why, and reload so the page shows what's really saved. Loading clears
     the message, so it goes back up afterwards, unless loading failed and has its own to show. */
  function refused(e) { showError(e); return load().then(function () { if ($('banner').hidden) showError(e); }); }
  function save(method, path, body) { return api(method, path, body).then(load).catch(refused); }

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
    if (still || +from === cents) { el.textContent = money(cents); return; }
    var first = from === null; from = first ? 0 : +from;   // the first time, count up from zero
    var start = null, dur = first ? 700 : 300;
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

