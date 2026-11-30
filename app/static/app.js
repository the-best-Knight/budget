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
  var fmt = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  function money(cents) { return fmt.format((cents || 0) / 100); }
  function toInput(cents) { return cents === null || cents === undefined ? '' : (cents / 100).toFixed(2); }
  function toCents(raw) { var n = parseFloat(raw); return isFinite(n) ? Math.round(n * 100) : NaN; }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function monthDate(m) { var p = m.split('-'); return new Date(+p[0], +p[1] - 1, 1); }
  function monthName(m, style) { return monthDate(m).toLocaleString('en-US', { month: style || 'long' }); }
  function shiftMonth(m, by) { var d = monthDate(m); d.setMonth(d.getMonth() + by); return d.getFullYear() + '-' + pad(d.getMonth() + 1); }
  function usDate(iso) { return parseInt(iso.slice(5, 7), 10) + '/' + parseInt(iso.slice(8, 10), 10) + '/' + iso.slice(0, 4); }

  /* ---------- API ---------- */
  function api(method, path, body) {
    var o = { method: method, headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin' };
    if (body !== undefined) o.body = JSON.stringify(body);
    return fetch(path, o).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) {
          var d = data && data.detail;
          if (Array.isArray(d)) d = d.map(function (x) { return (x.loc || []).slice(-1)[0] + ': ' + x.msg; }).join('; ');
          var err = new Error(d || ('Request failed (' + r.status + ')'));
          err.status = r.status;
          throw err;
        }
        return data;
      });
    });
  }
  function showError(e) { var b = $('banner'); b.textContent = e.message || String(e); b.className = 'banner'; b.hidden = false; }
  function notice(text) { var b = $('banner'); b.textContent = text; b.className = 'banner ok'; b.hidden = false; }
  function load() {
    var admin = SESSION && SESSION.user && SESSION.user.is_admin;
    return Promise.all([
      api('GET', '/api/state?month=' + encodeURIComponent(month)),
      admin ? api('GET', '/api/admin/users') : Promise.resolve(null)
    ]).then(function (res) {
      S = res[0]; S.admin = res[1]; $('banner').hidden = true; render();
      if (!S.settings.onboarded && $('guideView').hidden) showGuide();
    }).catch(function (e) { if (e.status === 401 || e.status === 403) start(); else showError(e); });
  }
  function save(method, path, body) { return api(method, path, body).then(load).catch(function (e) { showError(e); load(); }); }

  /* ---------- lookups ---------- */
  function byId(list) { var m = {}; list.forEach(function (x) { m[x.id] = x; }); return m; }
  function catName(id) { var c = id !== null && S.catMap[id]; return c ? c.name : null; }

  /* ---------- motion ---------- */
  // Short and quiet: things fade in where they appear, numbers count to their new value, and
  // a tapped control gives a small pop. All of it is off when the device asks for less motion.
  var calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
  function countTo(el, cents) {
    var from = el.getAttribute('data-cents');
    el.setAttribute('data-cents', cents);
    if (from === null || calm && calm.matches || +from === cents) { el.textContent = money(cents); return; }
    from = +from;
    var start = null, dur = 420;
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
    var sub = 'You have spent ' + money(t.spent) + ' of a ' + money(t.budget) + ' budget';
    if (t.day === 0) sub += '. ' + name + ' hasn’t started yet.';
    else if (S.month < S.today.slice(0, 7)) sub += ' in ' + name + '.';
    else {
      var diff = t.expected - t.spent;
      sub += ', which is ' + money(Math.abs(diff)) + (diff >= 0 ? ' under' : ' over') + ' an even pace for day ' + t.day + ' of ' + t.days_in_month + '.';
      var daysLeft = t.days_in_month - t.day + 1;
      if (t.left > 0) sub += ' That works out to ' + money(t.left / daysLeft) + ' a day for the rest of the month.';
    }
    $('heroSub').textContent = sub;
    drawChart(t);
  }
  function drawChart(t) {
    var svgEl = $('paceChart');
    clear(svgEl);
    var DIM = t.days_in_month, DAY = t.day;
    var W = 640, H = 220, L = 10, R = 10, T = 22, B = 28;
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
    [1, 8, 15, 22, DIM].forEach(function (d) {
      svgEl.appendChild(s('text', { x: x(d), y: H - 8, 'text-anchor': d === 1 ? 'start' : (d === DIM ? 'end' : 'middle'), 'class': 'ch-txt' }, short + ' ' + d));
    });
    svgEl.setAttribute('aria-label', 'Spending so far this month is ' + money(t.spent) + ', against an even pace of ' + money(t.expected) + '.');
    $('chartCap').textContent = 'The solid line is what you have spent. The dashed line is an even pace toward your budget.';
  }

  /* ---------- overview ---------- */
  function meterRow(cls, name, amt, pct, aria, foot) {
    var fill = h('span');
    fill.style.width = Math.max(0, Math.min(100, pct * 100)) + '%';
    return h('div', { 'class': 'cat ' + cls }, [
      h('div', { 'class': 'cat-head' }, [h('span', { 'class': 'cat-name', text: name }), h('span', { 'class': 'cat-amt num', text: amt })]),
      h('div', { 'class': 'meter', role: 'img', 'aria-label': aria }, [fill]),
      h('div', { 'class': 'cat-foot num', text: foot })
    ]);
  }
  function renderOverview(t) {
    var box = $('catList'); clear(box);
    t.by_category.forEach(function (bc) {
      var c = S.catMap[bc.id], limit = c.monthly_limit, spent = bc.spent;
      var pct = limit > 0 ? spent / limit : (spent > 0 ? 2 : 0);
      var cls = pct > 1 ? 'over' : (pct >= 0.85 ? 'near' : 'ok');
      var left = limit - spent;
      box.appendChild(meterRow(cls, c.name, money(spent) + ' of ' + money(limit), pct,
        Math.round(pct * 100) + ' percent of the ' + c.name + ' limit used',
        left >= 0 ? money(left) + ' left' : money(-left) + ' over the limit'));
    });
    if (!t.by_category.length) box.appendChild(h('p', { 'class': 'lede', text: 'Add categories in Setup.' }));
    if (t.unsorted_count > 0) {
      var btn = h('button', { 'class': 'linkbtn', type: 'button', text: 'Pick them in Purchases' });
      btn.addEventListener('click', function () { selectTab(1, true); });
      box.appendChild(h('div', { 'class': 'note-row' }, [
        t.unsorted_count + (t.unsorted_count === 1 ? ' purchase needs' : ' purchases need') + ' a category (' + money(t.unsorted_amount) + '). ', btn
      ]));
    }

    var bar = $('cardsBar'); clear(bar);
    var list = $('cardsList'); clear(list);
    var total = t.cards_owed;
    t.owed.forEach(function (o, i) {
      var color = COLORS[i % COLORS.length];
      if (total > 0 && o.amount > 0) { var seg = h('span'); seg.style.width = (o.amount / total * 100) + '%'; seg.style.background = color; bar.appendChild(seg); }
      var sw = h('span', { 'class': 'sw' }); sw.style.background = color;
      list.appendChild(h('li', {}, [sw, h('span', { 'class': 'nm', text: o.name }), h('span', { 'class': 'am num', text: money(o.amount) })]));
    });
    list.appendChild(h('li', {}, [h('span', { 'class': 'sw' }), h('span', { 'class': 'nm', text: 'Total to pay off' }), h('span', { 'class': 'am num', text: money(total) })]));
    bar.setAttribute('aria-label', 'Card balances total ' + money(total));

    var dl = $('ledger'); clear(dl);
    function row(label, value, cls, strong) {
      dl.appendChild(h('div', { 'class': strong ? 'strong' : '' }, [h('dt', { text: label }), h('dd', { 'class': cls || '', text: value })]));
    }
    row('Take-home pay so far', t.take_home > 0 ? money(t.take_home) : 'Not entered yet');
    row('Fixed bills', money(t.bills_total) + ' (' + t.bills_paid_count + ' of ' + S.bills.length + ' paid)');
    row('Spending budget', money(t.budget));
    row('Savings plan', money(S.settings.plan));
    if (t.left_over === null) row('If you spend the whole budget', 'Add both paychecks in Setup', '', true);
    else row('If you spend the whole budget', money(t.left_over), t.left_over < 0 ? 'neg' : 'pos', true);
    row('Checking after paying cards', t.checking_after === null ? 'Add your balance in Setup' : money(t.checking_after),
      t.checking_after !== null && t.checking_after < 0 ? 'neg' : '', true);

    var nb = $('nextBills'); clear(nb);
    var status = byId(t.bills);
    var upcoming = S.bills.filter(function (b) { return !status[b.id].paid; })
      .sort(function (a, b) { return status[a.id].due - status[b.id].due; }).slice(0, 4);
    if (!S.bills.length) nb.appendChild(h('li', { text: 'Add your bills on the Bills tab.' }));
    else if (!upcoming.length) nb.appendChild(h('li', { text: 'Every bill for this month is paid.' }));
    upcoming.forEach(function (b) {
      nb.appendChild(h('li', {}, [h('span', { 'class': 'd', text: monthName(month, 'short') + ' ' + status[b.id].due }), h('span', { text: b.name }), h('span', { 'class': 'a', text: money(b.amount) })]));
    });

    var g = $('goals'); clear(g);
    var st = S.settings;
    [['High-yield savings', st.savings, st.goal_savings], ['Emergency fund', st.emergency, st.goal_emergency]].forEach(function (x) {
      var pct = x[2] > 0 ? Math.min(1, x[1] / x[2]) : 0;
      g.appendChild(meterRow('ok', x[0], money(x[1]) + ' of ' + money(x[2]), pct,
        Math.round(pct * 100) + ' percent of the goal saved', money(Math.max(0, x[2] - x[1])) + ' to go'));
    });
    $('goalNote').textContent = 'If the month ended today you could move ' + money(t.savings_now) + ': ' + money(t.to_savings) +
      ' to high-yield savings first, then ' + money(t.to_emergency) + ' to the emergency fund.';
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
    var b = { date: tx.date, description: tx.description, amount: tx.amount, account_id: tx.account_id, category_id: tx.category_id };
    Object.keys(changes).forEach(function (k) { b[k] = changes[k]; });
    return b;
  }
  function renderPurchases() {
    var q = $('q').value.trim().toLowerCase();
    var cardF = $('cardFilter').value;
    var rows = S.transactions.filter(function (tx) {
      if (cardF !== 'all' && String(tx.account_id) !== cardF) return false;
      if (!q) return true;
      var acct = (S.acctMap[tx.account_id] || {}).name || '';
      return tx.description.toLowerCase().indexOf(q) > -1 || acct.toLowerCase().indexOf(q) > -1 ||
        (catName(txCat(tx)) || 'pick a category').toLowerCase().indexOf(q) > -1;
    });
    rows = sorted(rows, $('sortBy').value);
    var body = $('purchBody'); clear(body);
    var sum = 0;
    rows.forEach(function (tx) {
      var c = S.catMap[txCat(tx)];
      if (!c || c.counts) sum += tx.amount;   // leave out "Not spending" rows like payroll and card payments
      var auto = catName(tx.auto_category_id);
      var sel = h('select', { id: 'tx-cat-' + tx.id, 'aria-label': 'Category for ' + tx.description, 'class': txCat(tx) === null ? 'pick' : '' });
      sel.appendChild(opt('', auto ? 'Auto: ' + auto : 'Pick a category', tx.category_id === null));
      S.categories.forEach(function (c) { sel.appendChild(opt(c.id, c.name, tx.category_id === c.id)); });
      sel.addEventListener('change', function () {
        save('PUT', '/api/transactions/' + tx.id, txBody(tx, { category_id: sel.value ? +sel.value : null }));
      });
      var rm = h('button', { 'class': 'rm', type: 'button', text: 'Remove', 'aria-label': 'Remove ' + tx.description + ' from ' + usDate(tx.date) });
      rm.addEventListener('click', function () { if (sure(tx.description + ' on ' + usDate(tx.date))) save('DELETE', '/api/transactions/' + tx.id); });
      body.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Date', text: usDate(tx.date) }),
        h('td', { 'data-label': 'Store or note', text: tx.description }),
        h('td', { 'class': 'r', 'data-label': 'Amount', text: tx.amount < 0 ? '(' + money(-tx.amount) + ')' : money(tx.amount) }),
        h('td', { 'data-label': 'Paid with', text: (S.acctMap[tx.account_id] || {}).name || '' }),
        h('td', { 'data-label': 'Category' }, [sel]),
        h('td', {}, [rm])
      ]));
    });
    if (!rows.length) {
      body.appendChild(h('tr', {}, [h('td', { colspan: '6', 'class': 'empty', text: S.transactions.length ? 'No purchases match. Clear the search.' : 'Nothing for ' + monthName(month) + ' yet. Add a purchase above.' })]));
    }
    $('listCount').textContent = rows.length + (rows.length === 1 ? ' purchase' : ' purchases');
    $('listTotal').textContent = 'Spending ' + money(sum);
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
  function isRefund() { return $('f-refund').getAttribute('aria-pressed') === 'true'; }
  function setRefund(on) {
    $('f-refund').setAttribute('aria-pressed', on ? 'true' : 'false');
    $('f-spent').setAttribute('aria-pressed', on ? 'false' : 'true');
    $('f-submit').textContent = on ? 'Add refund' : 'Add purchase';
  }
  function addPurchase(e) {
    e.preventDefault();
    var date = $('f-date').value, store = $('f-store').value.trim();
    var amt = toCents($('f-amount').value.replace(/[$,\s]/g, ''));
    var acct = +$('f-card').value, cat = $('f-cat').value;
    if (!isFinite(amt) || amt === 0) { $('f-amount').focus(); return setMsg('addMsg', 'Type an amount.', true); }
    if (!store) { $('f-store').focus(); return setMsg('addMsg', 'Type a store or note.', true); }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return setMsg('addMsg', 'Pick a date.', true);
    if (isRefund()) amt = -Math.abs(amt);
    api('POST', '/api/transactions', { date: date, description: store, amount: amt, account_id: acct, category_id: cat ? +cat : null })
      .then(function (r) {
        remember(LAST_CARD, String(acct));
        $('f-store').value = ''; $('f-amount').value = ''; $('f-cat').value = ''; setRefund(false);
        var m = $('addMsg'); clear(m); m.className = 'status';
        var other = date.slice(0, 7) !== month ? ' in ' + monthName(date.slice(0, 7)) : '';
        m.appendChild(document.createTextNode('Added ' + store + ', ' + (amt < 0 ? 'refund of ' + money(-amt) : money(amt)) + other + '. '));
        m.appendChild(h('button', { 'class': 'linkbtn', type: 'button', text: 'Undo', onclick: function () {
          api('DELETE', '/api/transactions/' + r.id).then(function () { setMsg('addMsg', 'Removed ' + store + '.', false); return load(); }).catch(showError);
        } }));
        return load();
      })
      .catch(function (err) { setMsg('addMsg', err.message, true); });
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
    var input = h('input', { 'class': 'cell' + (o.cls ? ' ' + o.cls : ''), id: id, type: 'number', step: '0.01', inputmode: 'decimal', autocomplete: 'off', value: toInput(cents), 'aria-label': o.aria });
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
    var wrap = h('div', {}, [h('label', { 'for': id, text: label }), input]);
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
      ? 'Drag the grip to reorder. Change an amount when the bill arrives. Put bill payments in the Not spending category so they aren’t counted twice.'
      : 'Tap the circle to mark a bill paid. A bill you don’t mark counts as paid once its due date passes, for autopay.';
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
        POP = 'paid-' + b.id;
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
    var amt = h('input', { 'class': 'cell w-amt', type: 'number', id: 'bill-new-amt', step: '0.01', inputmode: 'decimal', 'aria-label': 'New bill amount' });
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
    function rows() { return [].slice.call(body.querySelectorAll('tr[data-id]')); }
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
      var row = g.closest('tr'), before = order();
      if (e.key === 'ArrowUp' && row.previousElementSibling && row.previousElementSibling.hasAttribute('data-id')) body.insertBefore(row, row.previousElementSibling);
      else if (e.key === 'ArrowDown' && row.nextElementSibling && row.nextElementSibling.hasAttribute('data-id')) body.insertBefore(row.nextElementSibling, row);
      g.focus();
      commit(before, g.id);
    });
    body.addEventListener('pointerdown', function (e) {
      var g = e.target.closest && e.target.closest('.grip');
      if (!g || e.button > 0) return;
      e.preventDefault();
      var row = g.closest('tr'), before = order();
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
  function renderSetup(t) {
    var root = $('setupRoot'); clear(root);
    function section(title, lede, content, view, key) {
      var editing = !view || EDITING[key];
      var head = h('div', { 'class': 'card-head' }, [h('h2', { text: title }), view ? editButton(key, title) : null]);
      var sec = h('section', { 'class': 'panel' + (view && editing ? ' editing' : ''), id: key ? 'card-' + key : null }, [head]);
      if (editing && lede) sec.appendChild(h('p', { 'class': 'lede', text: lede }));
      sec.appendChild(editing ? content : view);
      root.appendChild(sec);
    }
    function orNot(c) { return c === null || c === undefined ? 'Not set' : money(c); }
    var mv = S.month_values, st = S.settings, name = monthName(month);
    function putMonth(k, v) { var b = { paycheck1: mv.paycheck1, paycheck2: mv.paycheck2, checking_start: mv.checking_start }; b[k] = v; save('PUT', '/api/months/' + month, b); }
    function putSettings(k, v) { var b = {}; Object.keys(st).forEach(function (x) { b[x] = st[x]; }); b[k] = v; save('PUT', '/api/settings', b); }
    function mField(id, label, cents, onSet, o) { o = o || {}; return labeled(id, label, moneyInput(id, cents, onSet, o), o.hint); }

    section('Paychecks for ' + name, 'Type the amount that reaches your bank account. Each month keeps its own numbers.', h('div', { 'class': 'fields' }, [
      mField('m-p1', '1st paycheck', mv.paycheck1, function (n) { putMonth('paycheck1', n); }, { nullable: true, hint: 'Type it when it lands.' }),
      mField('m-p2', '2nd paycheck', mv.paycheck2, function (n) { putMonth('paycheck2', n); }, { nullable: true }),
      mField('m-chk', 'Checking on the 1st', mv.checking_start, function (n) { putMonth('checking_start', n); }, { nullable: true, min: -1e9, hint: 'After you pay off your cards.' })
    ]), viewList([['1st paycheck', orNot(mv.paycheck1)], ['2nd paycheck', orNot(mv.paycheck2)], ['Checking on the 1st', orNot(mv.checking_start)]],
      ['Take-home', money((mv.paycheck1 || 0) + (mv.paycheck2 || 0))]), 'pay');
    // One row per account: what's in it now, then the goal. Planned savings sits on its own row.
    section('Savings and goals', null, h('div', { 'class': 'fields pairs' }, [
      mField('s-sv', 'High-yield savings', st.savings, function (n) { putSettings('savings', n); }),
      mField('s-gsv', 'High-yield goal', st.goal_savings, function (n) { putSettings('goal_savings', n); }),
      mField('s-em', 'Emergency savings', st.emergency, function (n) { putSettings('emergency', n); }),
      mField('s-gem', 'Emergency fund goal', st.goal_emergency, function (n) { putSettings('goal_emergency', n); }),
      mField('s-plan', 'Planned savings each month', st.plan, function (n) { putSettings('plan', n); })
    ]), viewList([['High-yield savings', money(st.savings) + (st.goal_savings ? ' of ' + money(st.goal_savings) : '')],
      ['Emergency savings', money(st.emergency) + (st.goal_emergency ? ' of ' + money(st.goal_emergency) : '')],
      ['Planned savings each month', money(st.plan)]]), 'savings');

    // categories
    var catBody = h('tbody');
    S.categories.forEach(function (c) {
      catBody.appendChild(h('tr', { 'data-id': c.id }, [
        grip('categories', c.id, c.name),
        h('td', { 'data-label': 'Category' }, [textInput('cat-name-' + c.id, c.name, function (v) { put('categories', c, { name: v }); }, { aria: 'Category name' })]),
        h('td', { 'data-label': 'Monthly limit' }, [moneyInput('cat-lim-' + c.id, c.monthly_limit, function (n) { put('categories', c, { monthly_limit: n }); }, { aria: c.name + ' monthly limit', cls: 'w-amt' })]),
        h('td', { 'data-label': 'Counts as spending' }, [checkInput('cat-cnt-' + c.id, !!c.counts, function (v) { put('categories', c, { counts: v }); }, c.name + ' counts as spending')]),
        h('td', {}, [rmButton(c.name, '/api/categories/' + c.id)])
      ]));
    });
    var cn = h('input', { type: 'text', id: 'cat-new-name', maxlength: '60', placeholder: 'New category', 'aria-label': 'New category name' });
    var cl = h('input', { 'class': 'cell w-amt', type: 'number', id: 'cat-new-lim', step: '0.01', 'aria-label': 'New category limit' });
    catBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}), h('td', {}, [cn]), h('td', {}, [cl]), h('td', {}),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'cat-new-add', text: 'Add', onclick: function () {
        var lim = cl.value.trim() ? toCents(cl.value) : 0;
        if (!cn.value.trim() || !isFinite(lim) || lim < 0) return showError(new Error('A new category needs a name and a limit of zero or more.'));
        save('POST', '/api/categories', { name: cn.value.trim(), monthly_limit: lim, counts: true });
      } })])]));
    section('Categories and monthly limits', 'Drag the grip to reorder. Untick "counts" for things that aren’t spending, like card payments and transfers.',
      h('table', { 'class': 'tbl num' }, [h('thead', {}, [h('tr', {}, [h('th', {}, [h('span', { 'class': 'sr-only', text: 'Order' })]), h('th', { text: 'Category' }), h('th', { text: 'Monthly limit' }), h('th', { text: 'Counts' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), sortable(catBody, 'categories')]),
      viewList(S.categories.map(function (c) {
        return c.counts ? [c.name, money(c.monthly_limit)] : [h('span', {}, [c.name, ' ', h('span', { 'class': 'badge', text: 'Not counted' })]), '\u2014', 'muted'];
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
    var ruleView = h('div', {}, [h('p', { 'class': 'lede', text: 'A purchase whose store name contains one of these words gets that category automatically. A category you pick by hand always wins.' })]);
    S.categories.forEach(function (c) {
      var pats = S.rules.filter(function (r) { return r.category_id === c.id; }).map(function (r) { return r.pattern; });
      if (pats.length) ruleView.appendChild(h('p', { 'class': 'rulegroup' }, [h('strong', { text: c.name }), h('span', { text: pats.join(', ') })]));
    });
    if (!S.rules.length) ruleView.appendChild(h('p', { 'class': 'hint', text: 'No rules yet.' }));
    section('Category rules', 'If a store name contains the text, the purchase gets that category. When two rules match, the one lower in the list wins. A category picked by hand always wins.',
      h('table', { 'class': 'tbl' }, [h('thead', {}, [h('tr', {}, [h('th', { text: 'Store name contains' }), h('th', { text: 'Category' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), ruleBody]),
      ruleView, 'rules');

    // accounts
    var acBody = h('tbody');
    var kinds = [['credit', 'Credit card'], ['checking', 'Checking'], ['cash', 'Cash']];
    S.accounts.forEach(function (a) {
      acBody.appendChild(h('tr', { 'data-id': a.id }, [
        grip('accounts', a.id, a.name),
        h('td', { 'data-label': 'Account' }, [textInput('acct-name-' + a.id, a.name, function (v) { put('accounts', a, { name: v }); }, { aria: 'Account name' })]),
        h('td', { 'data-label': 'Type' }, [selectInput('acct-kind-' + a.id, kinds, a.kind, function (v) { put('accounts', a, { kind: v }); }, a.name + ' type')]),
        h('td', {}, [rmButton(a.name, '/api/accounts/' + a.id)])
      ]));
    });
    var an = h('input', { type: 'text', id: 'acct-new-name', maxlength: '60', placeholder: 'New account', 'aria-label': 'New account name' });
    var ak = selectInput('acct-new-kind', kinds, 'credit', function () {}, 'New account type');
    acBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}), h('td', {}, [an]), h('td', {}, [ak]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'acct-new-add', text: 'Add', onclick: function () {
        if (!an.value.trim()) return showError(new Error('A new account needs a name.'));
        save('POST', '/api/accounts', { name: an.value.trim(), kind: ak.value, csv_negative_is_spend: true });
      } })])]));
    var kindName = { credit: 'Credit card', checking: 'Checking', cash: 'Cash' };
    section('Cards and accounts', 'Drag the grip to reorder. The order here is the order in "Paid with".',
      h('table', { 'class': 'tbl' }, [h('thead', {}, [h('tr', {}, [h('th', {}, [h('span', { 'class': 'sr-only', text: 'Order' })]), h('th', { text: 'Account' }), h('th', { text: 'Type' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), sortable(acBody, 'accounts')]),
      viewList(S.accounts.map(function (a) { return [a.name, kindName[a.kind]]; })), 'accounts');
    section('Setup guide', 'Rebuild your limits from your pay and a starting style. Nothing changes until you press Finish.',
      h('div', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'guideAgain', text: 'Run the setup guide', onclick: showGuide })]), null, 'guide');
  }

  /* ---------- settings page: appearance (static markup), your account, people ---------- */
  function renderSettings() {
    var acc = $('accountRoot'), ppl = $('peopleRoot');
    clear(acc); clear(ppl);
    renderAccount(acc); renderPeople(ppl);
    acc.hidden = !acc.firstChild; ppl.hidden = !ppl.firstChild;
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
      savePrefs({ name: nameIn.value }, null).then(function () { render(); setMsgEl($('me-name-msg'), 'Saved.', false); }).catch(function (e) { setMsgEl(nameMsg, e.message, true); });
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
      }).catch(function (e) { setMsgEl(msg, e.message, true); });
    });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Password' }),
      h('div', { 'class': 'fields' }, [pwInput('me-cur', 'Current password', 'current-password'), pwInput('me-new', 'New password'), pwInput('me-new2', 'New password again')]),
      h('div', { 'class': 'mt' }, [btn]), msg]));
  }
  function setMsgEl(m, text, isErr) { m.textContent = text; m.className = 'status' + (isErr ? ' err' : ''); }

  function renderPeople(root) {
    if (!S.admin) return;
    var pw = SESSION.mode === 'password';
    root.appendChild(cardHead('h-people', 'Manage users'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Everyone in the same household shares one budget. Type a new household name to give someone their own.' + (pw ? '' : ' Usernames are email addresses, and Cloudflare Access must let them in too.') }));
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
      if (!me && pw) {
        var inp = h('input', { type: 'password', id: 'user-pw-' + u.id, autocomplete: 'new-password', placeholder: 'New password', 'aria-label': 'New password for ' + u.username });
        actions.appendChild(h('details', { 'class': 'reset' }, [h('summary', { text: 'Reset password' }), h('div', { 'class': 'inline-form' }, [inp,
          h('button', { 'class': 'btn ghost small', type: 'button', text: 'Set', onclick: function () {
            if (inp.value.length < 10) return showError(new Error('Passwords need at least 10 characters.'));
            api('PUT', '/api/admin/users/' + u.id + '/password', { password: inp.value })
              .then(function () { inp.value = ''; notice('Password set for ' + u.username + '. They’ve been signed out.'); }).catch(showError);
          } })])]));
      }
      if (!me) actions.appendChild(rmButton(u.username, '/api/admin/users/' + u.id));
      list.appendChild(h('li', { 'class': 'user' }, [
        avatar({ name: u.name || u.username, icon: u.icon }),
        h('div', { 'class': 'user-main' }, [h('span', { 'class': 'user-name', text: (u.name || u.username) + (me ? ' (you)' : '') }),
          h('span', { 'class': 'hint', text: u.username + ' · ' + u.household })]),
        h('div', { 'class': 'user-role' }, [role]),
        actions
      ]));
    });
    root.appendChild(list);

    // add someone
    var dl = h('datalist', { id: 'houseList' });
    S.admin.households.forEach(function (n) { dl.appendChild(h('option', { value: n })); });
    var nu = h('input', { type: 'text', id: 'nu-name', autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' });
    var np = h('input', { type: 'password', id: 'nu-pass', autocomplete: 'new-password' });
    var nh = h('input', { type: 'text', id: 'nu-house', list: 'houseList', value: SESSION.user.household });
    var nr = selectInput('nu-role', ROLE_NAMES, 'editor', function (v) { $('nu-role-hint').textContent = ROLE_HINT[v]; }, 'Access');
    var add = h('button', { 'class': 'btn', type: 'button', text: 'Add user', onclick: function () {
      api('POST', '/api/admin/users', { username: nu.value.trim(), password: pw ? np.value : null, household: nh.value.trim(), role: nr.value })
        .then(load).then(function () { notice('Added ' + nu.value.trim() + '.'); }).catch(showError);
    } });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Add a user' }),
      h('div', { 'class': 'fields' }, [
        labeled('nu-name', pw ? 'Username' : 'Email', nu),
        pw ? labeled('nu-pass', 'Password', np, 'At least 10 characters.') : null,
        labeled('nu-house', 'Household', nh),
        h('div', {}, [h('label', { 'for': 'nu-role', text: 'Access' }), nr, h('p', { 'class': 'hint', id: 'nu-role-hint', text: ROLE_HINT.editor })])
      ]), h('div', { 'class': 'mt' }, [add]), dl]));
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
    var fc = $('f-card'), last = recall(LAST_CARD);
    if (!fc.dataset.init && last && S.acctMap[last]) { fc.value = last; fc.dataset.init = '1'; }
    var dl = $('storeList'); clear(dl);
    S.stores.forEach(function (n) { dl.appendChild(h('option', { value: n })); });
    autoLabel();
    var d = $('f-date');
    if (!d.value || d.value.slice(0, 7) !== month) d.value = S.today.slice(0, 7) === month ? S.today : month + '-01';
  }

  /* ---------- tabs ---------- */
  var tabs = [].slice.call(document.querySelectorAll('[role=tab]'));
  function selectTab(i, focus) {
    tabs.forEach(function (tab, j) {
      var on = i === j;
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      $(tab.getAttribute('aria-controls')).hidden = !on;
    });
    $('view-setup').hidden = true; $('view-settings').hidden = true;
    $('appView').classList.remove('on-page');
    if (focus) tabs[i].focus();
  }
  // Setup and Settings live in the profile menu, not the tabs. Opening one hides the tab views.
  function showPage(id, headingId) {
    tabs.forEach(function (tab, j) {
      tab.setAttribute('aria-selected', 'false'); tab.tabIndex = j === 0 ? 0 : -1;
      $(tab.getAttribute('aria-controls')).hidden = true;
    });
    $('view-setup').hidden = id !== 'view-setup'; $('view-settings').hidden = id !== 'view-settings';
    $('appView').classList.add('on-page');   // hides the summary, Add a purchase and the tabs
    window.scrollTo(0, 0);
    $(headingId).setAttribute('tabindex', '-1'); $(headingId).focus();
  }
  function showSetup() { showPage('view-setup', 'h-setup'); }

  /* ---------- profile menu: Setup, Settings, Log out ---------- */
  function menuItems() { return [].slice.call($('profileMenu').querySelectorAll('[role=menuitem]')).filter(function (b) { return !b.hidden; }); }
  function openMenu(open, focusFirst) {
    $('profileMenu').hidden = !open;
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
    document.addEventListener('click', function (e) { if (!e.target.closest('.profile')) openMenu(false); });
    $('setupBtn').addEventListener('click', showSetup);
    $('setupDone').addEventListener('click', function () { selectTab(0, true); });
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener('click', function () { selectTab(i, false); });
    tab.addEventListener('keydown', function (e) {
      var next = null;
      if (e.key === 'ArrowRight') next = (i + 1) % tabs.length;
      else if (e.key === 'ArrowLeft') next = (i + tabs.length - 1) % tabs.length;
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = tabs.length - 1;
      if (next !== null) { e.preventDefault(); selectTab(next, true); }
    });
  });

  /* ---------- wiring ---------- */
  function render() {
    var focusId = document.activeElement && document.activeElement.id;
    S.catMap = byId(S.categories);
    S.acctMap = byId(S.accounts);
    var t = S.overview;
    $('monthLabel').textContent = monthName(month) + ' ' + month.slice(0, 4);
    renderHero(t); renderNewMonth(); renderOverview(t); renderForms(); renderPurchases(); renderBills(t); renderSetup(t); renderSettings();
    if (focusId && $(focusId) && document.activeElement !== $(focusId)) $(focusId).focus();
    popAfterRender();
  }
  function setMonth(m) {
    month = m;
    if (location.hash.slice(1) !== m) history.replaceState(null, '', '#' + m);
    load();
  }
  /* ---------- look: theme, accent, text size ---------- */
  // Fixed choices only. The server rejects anything else, and anything unexpected here falls
  // back to the default, so a bad value can never leave the page unreadable.
  var LOOK_KEY = 'budget.look.v2';   // v2: ignores looks saved before green became the default
  var LOOK_DEFAULT = { theme: 'system', accent: 'green', text: 'normal' };
  var LOOK_CHOICES = { theme: ['system', 'light', 'dark'], accent: ['green', 'blue', 'teal', 'purple', 'orange', 'pink'], text: ['normal', 'large'] };
  var ACCENT_NAMES = { blue: ['Blue', '#66a5f6'], green: ['Green', '#4bbf8a'], teal: ['Teal', '#2fc4b2'], purple: ['Purple', '#a48ce0'], orange: ['Orange', '#f0a04b'], pink: ['Pink', '#f07ab0'] };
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
    ['theme', 'accent', 'text'].forEach(function (k) { p[k] = f.elements[k].value; });
    return cleanLook(p);
  }
  function showLook(p) {
    var f = $('lookForm');
    ['theme', 'accent', 'text'].forEach(function (k) { f.elements[k].value = p[k]; });
    $('accentSwatch').style.background = ACCENT_NAMES[p.accent][1];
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
    }).catch(function (e) { if (msgId) setMsg(msgId, e.message, true); throw e; });
  }
  function saveLook(p) {
    p = applyLook(p);
    if (!(SESSION && SESSION.user)) return;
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
    var sel = $('look-accent');
    LOOK_CHOICES.accent.forEach(function (a) { sel.appendChild(opt(a, ACCENT_NAMES[a][0])); });
    var saved = null;
    try { saved = JSON.parse(recall(LOOK_KEY) || 'null'); } catch (e) { saved = null; }
    applyLook(saved);
    $('lookForm').addEventListener('change', function () { saveLook(currentLook()); });
    $('lookForm').addEventListener('submit', function (e) { e.preventDefault(); });
    $('settingsDone').addEventListener('click', function () { selectTab(0, true); });
    sortable($('billsBody'), 'bills');
    $('lookReset').addEventListener('click', function () { showLook(LOOK_DEFAULT); saveLook(LOOK_DEFAULT); });
    $('settingsBtn').addEventListener('click', function () {
      showLook(cleanLook(SESSION && SESSION.user ? SESSION.user.prefs : null));
      setMsg('lookMsg', '', false);
      showPage('view-settings', 'h-settings');
    });
  }

  /* ---------- new month: starting numbers carried over from last month ---------- */
  function renderNewMonth() {
    var box = $('newMonth'), c = S.carry;
    clear(box); box.hidden = !c;
    if (!c) return;
    var name = monthName(month), prev = monthName(c.from);
    function field(id, label, cents, hint) {
      return h('div', {}, [h('label', { 'for': id, text: label }),
        h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', autocomplete: 'off', value: toInput(cents) }),
        h('p', { 'class': 'hint', text: hint })]);
    }
    function read(id, min) {
      var raw = $(id).value.trim().replace(/[$,]/g, '');
      if (raw === '') return null;
      var n = toCents(raw);
      return isFinite(n) && n >= min && n <= 1e9 ? n : undefined;
    }
    function send(body, done) {
      api('PUT', '/api/months/' + month, body).then(function () { return load(); })
        .then(function () { notice(done); }).catch(showError);
    }
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    box.appendChild(h('h2', { id: 'h-newmonth', text: 'New month: ' + name }));
    box.appendChild(h('p', { 'class': 'lede', text: 'Check these against your bank, then save. You can change them later in Setup.' }));
    box.appendChild(h('div', { 'class': 'fields' }, [
      field('nm-chk', 'Checking right now', c.checking_start,
        c.checking_start === null ? 'Type what your bank shows.' : 'Estimated from where ' + prev + ' ended.'),
      field('nm-p1', '1st paycheck', c.paycheck1, 'Same as ' + prev + '.'),
      field('nm-p2', '2nd paycheck', c.paycheck2, 'Same as ' + prev + '.')
    ]));
    box.appendChild(msg);
    box.appendChild(h('div', { 'class': 'actions' }, [
      h('button', { 'class': 'btn', type: 'button', text: 'Save', onclick: function () {
        var b = { checking_start: read('nm-chk', -1e9), paycheck1: read('nm-p1', 0), paycheck2: read('nm-p2', 0) };
        if (b.checking_start === undefined || b.paycheck1 === undefined || b.paycheck2 === undefined)
          return setMsgEl(msg, 'Each amount needs to be a number, or left blank.', true);
        send(b, 'Saved the starting numbers for ' + name + '.');
      } }),
      h('button', { 'class': 'btn ghost', type: 'button', text: 'Dismiss', onclick: function () {
        send({ checking_start: null, paycheck1: null, paycheck2: null }, 'Dismissed. You can type ' + name + '’s numbers in Setup any time.');
      } })
    ]));
  }

  /* ---------- first-run guide: pay, a starting style, then limits ---------- */
  var G = { step: 1, pay: 0, bills: 0, cats: [] };
  function showGuide() {
    var mv = S.month_values, pay = (mv.paycheck1 || 0) + (mv.paycheck2 || 0);
    $('appView').hidden = true; $('guideView').hidden = false;
    $('g-pay').value = pay ? toInput(pay) : '';
    $('g-bills').value = S.overview.bills_total ? toInput(S.overview.bills_total) : '';
    guideStep(1);
  }
  function hideGuide() { $('guideView').hidden = true; $('appView').hidden = false; }
  function guideStep(n) {
    G.step = n;
    [1, 2, 3].forEach(function (i) { $('g' + i).hidden = i !== n; });
    $('g-step').textContent = 'Step ' + n + ' of 3';
    $('g-back').hidden = n === 1;
    $('g-next').textContent = n === 3 ? 'Finish' : 'Next';
    setMsg('guideMsg', '', false);
    var first = n === 1 ? $('g-pay') : (n === 2 ? document.querySelector('input[name=g-style]:checked') : $('g-cats').querySelector('input'));
    if (first) first.focus();
  }
  function guideMoney(id) { var raw = $(id).value.trim(); return raw === '' ? 0 : toCents(raw.replace(/[$,]/g, '')); }
  function guideTotals() {
    var sum = $('g-sum'); clear(sum);
    var limits = 0, bad = false;
    G.cats.forEach(function (c) { var v = guideMoney('g-cat-' + c.id); if (!(v >= 0)) bad = true; else limits += v; });
    var plan = guideMoney('g-plan'); if (!(plan >= 0)) bad = true;
    function row(label, value, cls, strong) {
      sum.appendChild(h('div', { 'class': strong ? 'strong' : '' }, [h('dt', { text: label }), h('dd', { 'class': cls || '', text: value })]));
    }
    row('Take-home pay', money(G.pay));
    row('Fixed bills', money(G.bills));
    row('Savings', money(plan || 0));
    row('Spending limits', money(limits));
    var left = G.pay - G.bills - (plan || 0) - limits;
    row(left < 0 ? 'Over your pay by' : 'Not given a job yet', money(Math.abs(left)), left < 0 ? 'neg' : '', true);
    return bad ? null : { plan: plan, limits: G.cats.map(function (c) { return { id: c.id, monthly_limit: guideMoney('g-cat-' + c.id) }; }) };
  }
  function guideLimits(r, style) {
    G.cats = r.categories;
    $('g-lede').textContent = style === 'scratch'
      ? 'Type a monthly limit for each kind of spending. Leave any at $0 to skip it.'
      : 'These are a starting point from your pay. Change any of them to fit how you really spend.';
    var box = $('g-cats'); clear(box);
    function field(id, label, cents) {
      var inp = h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', value: toInput(cents) });
      inp.addEventListener('input', guideTotals);
      box.appendChild(h('div', { 'class': 'limit' }, [h('label', { 'for': id, text: label }), inp]));
    }
    r.categories.forEach(function (c) { field('g-cat-' + c.id, c.name, c.monthly_limit); });
    field('g-plan', 'Savings each month', r.plan);
    guideTotals();
  }
  function guideNext(e) {
    e.preventDefault();
    if (G.step === 1) {
      G.pay = guideMoney('g-pay'); G.bills = guideMoney('g-bills');
      if (!(G.pay > 0)) return setMsg('guideMsg', 'Type what you take home in a month, or skip for now.', true);
      if (!(G.bills >= 0)) return setMsg('guideMsg', 'The bills amount needs to be a number.', true);
      return guideStep(2);
    }
    if (G.step === 2) {
      var style = document.querySelector('input[name=g-style]:checked').value;
      return api('POST', '/api/guide/suggest', { style: style, pay: G.pay, bills: G.bills })
        .then(function (r) { guideLimits(r, style); guideStep(3); })
        .catch(function (err) { setMsg('guideMsg', err.message, true); });
    }
    var body = guideTotals();
    if (!body) return setMsg('guideMsg', 'Every amount needs to be a number, $0 or more.', true);
    body.month = month; body.pay = G.pay;
    api('POST', '/api/guide/done', body).then(function () {
      hideGuide(); selectTab(2, false);
      return load().then(function () { notice('Your budget is set. Add your bills here so the monthly math is complete.'); });
    }).catch(function (err) { setMsg('guideMsg', err.message, true); });
  }
  function guideSkip() {
    api('POST', '/api/guide/skip', {}).then(function () { hideGuide(); return load(); }).catch(function (err) { setMsg('guideMsg', err.message, true); });
  }

  /* ---------- login, first-run setup ---------- */
  var SESSION = null;
  function start() {
    return api('GET', '/api/session').then(function (sess) {
      SESSION = sess;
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
    $('setupForm').hidden = which !== 'setup';
    $('deniedBox').hidden = which !== 'denied';
    $('deniedMsg').textContent = msg || 'Sign in through Cloudflare Access, then reload this page.';
    [].forEach.call(document.querySelectorAll('.pw-only'), function (el) { el.hidden = SESSION.mode !== 'password'; });
    var first = which === 'login' ? $('l-user') : (which === 'setup' ? $('s-code') : null);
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
    var fromHash = location.hash.slice(1), now = new Date();
    setMonth(/^\d{4}-(0[1-9]|1[0-2])$/.test(fromHash) ? fromHash : now.getFullYear() + '-' + pad(now.getMonth() + 1));
  }
  function doLogin(e) {
    e.preventDefault();
    var p = $('l-pass');
    api('POST', '/api/login', { username: $('l-user').value.trim(), password: p.value })
      .then(function () { p.value = ''; setMsg('loginMsg', '', false); return start(); })
      .catch(function (err) { p.value = ''; setMsg('loginMsg', err.message, true); p.focus(); });
  }
  function doSetup(e) {
    e.preventDefault();
    var pw = SESSION.mode === 'password';
    if (pw && $('s-pass').value.length < 10) return setMsg('setupMsg', 'The password needs at least 10 characters.', true);
    if (pw && $('s-pass').value !== $('s-pass2').value) return setMsg('setupMsg', 'The passwords don\u2019t match.', true);
    api('POST', '/api/setup', { code: $('s-code').value, household: $('s-house').value.trim(),
      username: pw ? $('s-user').value.trim() : null, password: pw ? $('s-pass').value : null })
      .then(function () { $('s-pass').value = $('s-pass2').value = ''; return start(); })
      .catch(function (err) { setMsg('setupMsg', err.message, true); });
  }
  function doLogout() {
    api('POST', '/api/logout', {}).then(start).catch(showError);
  }

  function init() {
    initLook();
    $('loginForm').addEventListener('submit', doLogin);
    $('setupForm').addEventListener('submit', doSetup);
    $('logoutBtn').addEventListener('click', doLogout);
    initMenu();
    $('themeBtn').addEventListener('click', toggleTheme);
    if (darkQuery && darkQuery.addEventListener) darkQuery.addEventListener('change', showThemeBtn);
    start();
    $('prevMonth').addEventListener('click', function () { setMonth(shiftMonth(month, -1)); });
    window.addEventListener('hashchange', function () {
      var m = location.hash.slice(1);
      if (/^\d{4}-(0[1-9]|1[0-2])$/.test(m) && m !== month) setMonth(m);
    });
    $('nextMonth').addEventListener('click', function () { setMonth(shiftMonth(month, 1)); });
    $('addForm').addEventListener('submit', addPurchase);
    $('f-spent').addEventListener('click', function () { setRefund(false); });
    $('f-refund').addEventListener('click', function () { setRefund(true); });
    $('f-store').addEventListener('input', autoLabel);
    $('q').addEventListener('input', renderPurchases);
    $('sortBy').addEventListener('change', renderPurchases);
    $('cardFilter').addEventListener('change', renderPurchases);
    $('exportBtn').addEventListener('click', exportCsv);
    $('guideForm').addEventListener('submit', guideNext);
    $('g-back').addEventListener('click', function () { guideStep(G.step - 1); });
    $('g-skip').addEventListener('click', guideSkip);
  }
  init();
})();
