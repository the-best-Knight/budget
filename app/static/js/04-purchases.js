  /* ---------- purchases ---------- */
  function txCat(tx) { return tx.category_id !== null ? tx.category_id : tx.auto_category_id; }
  function sorted(list, mode) {
    var out = list.slice();
    function cmpDate(a, b) { return a.date < b.date ? -1 : (a.date > b.date ? 1 : a.id - b.id); }
    function text(a, b) { return a < b ? -1 : (a > b ? 1 : 0); }
    function acct(tx) { var a = S.acctMap[tx.account_id]; return a ? acctRank(a) : 1e6; }
    out.sort(function (a, b) {
      switch (mode) {
        case 'date-asc': return cmpDate(a, b);
        case 'card': return (acct(a) - acct(b)) || -cmpDate(a, b);   // cards, then accounts, newest first in each
        case 'category': return text(catName(txCat(a)) || '~', catName(txCat(b)) || '~') || cmpDate(a, b);
        case 'store': return text(a.description.toLowerCase(), b.description.toLowerCase()) || cmpDate(a, b);
        case 'amount-asc': return (a.amount - b.amount) || cmpDate(a, b);
        case 'amount-desc': return (b.amount - a.amount) || cmpDate(a, b);
        default: return -cmpDate(a, b);
      }
    });
    return out;
  }
  // Cards (credit) and accounts (checking, cash, savings), in the order set up, cards first
  function isCard(a) { return a.kind === 'credit'; }
  function acctRank(a) { return (isCard(a) ? 0 : 1e5) + S.accounts.indexOf(a); }
  // The Card or account filter: 'all', 'cards', 'accounts' or one account's id
  function acctMatch(tx, f) {
    if (f === 'all') return true;
    var a = S.acctMap[tx.account_id];
    if (f === 'cards' || f === 'accounts') return !!a && isCard(a) === (f === 'cards');
    return String(tx.account_id) === f;
  }
  function txBody(tx, changes) {
    var b = { date: tx.date, description: tx.description, amount: tx.amount, account_id: tx.account_id, category_id: tx.category_id, budget_month: tx.budget_month || null };
    Object.keys(changes).forEach(function (k) { b[k] = changes[k]; });
    return b;
  }
  var OPEN_TX = {};
  function restore(parts) {   // put a removed purchase back, split the same way it was
    var total = parts.reduce(function (a, p) { return a + p.amount; }, 0);
    api('POST', '/api/transactions', txBody(parts[0], { amount: total, duplicate_ok: true })).then(function (r) {
      if (parts.length > 1) return api('POST', '/api/transactions/' + r.id + '/split', { parts: parts.map(function (p) { return { amount: p.amount, category_id: p.category_id }; }) }).then(function () { return r; });
      return r;
    }).then(function (r) { if (parts[0].trip_id) return api('POST', '/api/transactions/' + r.id + '/trip', { trip_id: parts[0].trip_id }); }).then(load).then(function () { toast('Put back ' + parts[0].description + '.'); }).catch(showError);
  }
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
  // Someone's paying me back: that part sits in the household's "Paid back" category (it doesn't count).
  function paidBackId() { var c = S.categories.filter(function (x) { return x.name === 'Paid back' && !x.counts; })[0]; return c ? c.id : null; }
  function backOf(tx) {   // how much of a purchase is coming back
    var pb = paidBackId();
    return pb === null ? 0 : (tx._parts || [tx]).reduce(function (a, p) { return a + (p.category_id === pb ? p.amount : 0); }, 0);
  }
  function backOnly(tx) { return tx._parts && tx._parts.length === 2 && backOf(tx) > 0; }   // split only into your share and the paid-back part
  function spendOf(tx) {   // what counts toward the budget ("Not spending" parts don't)
    return (tx._parts || [tx]).reduce(function (a, p) { var c = S.catMap[txCat(p)]; return a + (!c || c.counts ? p.amount : 0); }, 0);
  }
  // What the list shows: sort, Show (everything, last 7 days, refunds, needs a category), any number of
  // categories, and one card or account. Kept on this device per person, so it's the same next visit.
  var PF_SORTS = [['date-desc', 'Newest first'], ['date-asc', 'Oldest first'], ['amount-desc', 'Amount, high to low'], ['amount-asc', 'Amount, low to high'],
    ['store', 'Store, A to Z'], ['category', 'Category'], ['card', 'Card or account']];
  function pfBlank() { return { sort: 'date-desc', show: 'all', cats: [], acct: 'all' }; }
  var PF = pfBlank(), PF_READ = false;
  function pfKey() { return 'budget.purchView.' + ((SESSION && SESSION.user && SESSION.user.id) || ''); }
  function pfLoad() {   // once a sign-in: what this person had last time on this device
    PF_READ = true;
    var v = null;
    try { v = JSON.parse(recall(pfKey()) || 'null'); } catch (e) { v = null; }
    PF = pfBlank();
    if (!v || typeof v !== 'object') return;
    if (PF_SORTS.some(function (s) { return s[0] === v.sort; })) PF.sort = v.sort;
    if (['all', 'week', 'refunds', 'unsorted'].indexOf(v.show) > -1) PF.show = v.show;
    if (Array.isArray(v.cats)) PF.cats = v.cats.filter(function (x) { return typeof x === 'number'; });
    if (typeof v.acct === 'string') PF.acct = v.acct;
  }
  function pfSave() { remember(pfKey(), JSON.stringify(PF)); }
  function pfTidy() {   // drop categories and accounts that are gone; 7 days only means something this month
    PF.cats = PF.cats.filter(function (id) { return S.catMap[id]; });
    if (['all', 'cards', 'accounts'].indexOf(PF.acct) < 0 && !S.acctMap[PF.acct]) PF.acct = 'all';
    if (PF.show === 'week' && month !== S.today.slice(0, 7)) PF.show = 'all';
  }
  function pfCount() { return (PF.sort !== 'date-desc' ? 1 : 0) + (PF.show !== 'all' ? 1 : 0) + PF.cats.length + (PF.acct !== 'all' ? 1 : 0); }
  function pfSet(changes) { Object.keys(changes).forEach(function (k) { PF[k] = changes[k]; }); pfSave(); renderPurchases(); if ($('fsSheet').open) drawFilterSheet(); }
  function pfClear() { PF = pfBlank(); pfSave(); renderPurchases(); if ($('fsSheet').open) drawFilterSheet(); }
  function needsCat(tx) { return (tx._parts || [tx]).some(function (p) { return txCat(p) === null; }); }
  // A category's color dot, the same color it has on the Overview (gray for ones that don't count)
  function catDot(id) {
    var c = S.catMap[id], d = h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' });
    d.style.background = c && c.counts ? 'var(' + catVar(id) + ')' : 'var(--muted)';
    return d;
  }
  function catLabel(id) { return h('span', { 'class': 'tx-cat' }, [catDot(id), catName(id)]); }
  function inCat(tx, id) { return (tx._parts || [tx]).some(function (p) { return txCat(p) === id; }); }
  function catPart(tx, id) {   // how much of a purchase is in one category (a split can be in several)
    return (tx._parts || [tx]).reduce(function (a, p) { return a + (txCat(p) === id ? p.amount : 0); }, 0);
  }
  function catsSpend(tx, ids) {   // the part of a purchase in the picked categories that counts toward the budget
    return ids.reduce(function (a, id) { return a + (S.catMap[id] && S.catMap[id].counts ? catPart(tx, id) : 0); }, 0);
  }
  function weekAgo() { var d = new Date(S.today + 'T12:00:00'); d.setDate(d.getDate() - 6); return d.toISOString().slice(0, 10); }
  function showLabel(v, all) {
    if (v === 'week') return 'Last 7 days';
    if (v === 'refunds') return 'Refunds';
    if (v === 'unsorted') return 'Needs a category' + (all ? ' (' + all.filter(needsCat).length + ')' : '');
    return 'Everything';
  }
  function chipBtn(c, on, onclick) {   // c: [key, visible text, category id, full name for screen readers]
    var b = h('button', { 'class': 'chip' + (c[2] ? ' chip-cat' : ''), type: 'button', 'aria-pressed': on ? 'true' : 'false', onclick: onclick },
      c[2] ? [catDot(c[2]), h('span', { 'class': 'chip-txt', text: c[1] })] : [h('span', { 'class': 'chip-txt', text: c[1] })]);
    if (c[3]) b.setAttribute('aria-label', c[3]);
    if (c[0]) b.dataset.k = c[0];
    return b;
  }
  function offChip(text, catId, off) {   // a filter that's on, shown under the search: tap to take it off
    var b = h('button', { 'class': 'chip chip-on' + (catId ? ' chip-cat' : ''), type: 'button', 'aria-label': 'Remove ' + text, onclick: off },
      [catId ? catDot(catId) : null, h('span', { 'class': 'chip-txt', text: text }), h('span', { 'class': 'chip-x', 'aria-hidden': 'true', text: '×' })]);
    return b;
  }
  // Under the search: every filter that's on, each with ×, then Clear all. With no filter on,
  // 7 days and Refunds stay one tap away.
  function drawChips(all) {
    var box = $('pChips'); clear(box);
    var isNow = month === S.today.slice(0, 7), n = pfCount();
    if (PF.sort !== 'date-desc') box.appendChild(offChip('Sort: ' + PF_SORTS.filter(function (s) { return s[0] === PF.sort; })[0][1], null, function () { pfSet({ sort: 'date-desc' }); }));
    if (PF.show !== 'all') box.appendChild(offChip(showLabel(PF.show), null, function () { pfSet({ show: 'all' }); }));
    PF.cats.forEach(function (id) { box.appendChild(offChip(catName(id), id, function () { pfSet({ cats: PF.cats.filter(function (x) { return x !== id; }) }); })); });
    if (PF.acct !== 'all') box.appendChild(offChip(acctFilterName(PF.acct), null, function () { pfSet({ acct: 'all' }); }));
    if (PF.show === 'all' && !PF.cats.length && PF.acct === 'all') {
      if (isNow) box.appendChild(chipBtn(['week', '7 days', null, 'Last 7 days'], false, function () { pfSet({ show: 'week' }); }));
      box.appendChild(chipBtn(['refunds', 'Refunds'], false, function () { pfSet({ show: 'refunds' }); }));
    }
    if (n) box.appendChild(h('button', { 'class': 'linkbtn small chips-clear', type: 'button', text: 'Clear all', onclick: pfClear }));
    var badge = $('fsCount');
    badge.textContent = n ? String(n) : '';
    badge.hidden = !n;
    $('fsBtn').setAttribute('aria-label', 'Filter and sort' + (n ? ', ' + n + ' on' : ''));
  }
  // The Filter & sort sheet: Sort, Show, Category, Card or account, in that order. Taps change the list
  // behind it straight away; Show N closes it.
  var PALL = [], PSHOWN = 0;
  function fsSection(title, kids) {
    return h('div', { 'class': 'fs-sec', role: 'group', 'aria-label': title }, [h('h3', { 'class': 'fs-h', text: title }), h('div', { 'class': 'chips fs-chips' }, kids)]);
  }
  function drawFilterSheet() {
    var root = $('fsRoot'), had = document.activeElement && root.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    clear(root);
    var isNow = month === S.today.slice(0, 7), all = PALL;
    root.appendChild(fsSection('Sort', PF_SORTS.map(function (s) { return chipBtn(['sort:' + s[0], s[1]], PF.sort === s[0], function () { pfSet({ sort: s[0] }); }); })));
    var shows = ['all'].concat(isNow ? ['week'] : []).concat(['refunds']);
    if (all.some(needsCat) || PF.show === 'unsorted') shows.push('unsorted');
    root.appendChild(fsSection('Show', shows.map(function (v) { return chipBtn(['show:' + v, showLabel(v, all)], PF.show === v, function () { pfSet({ show: v }); }); })));
    var cats = [chipBtn(['cat:all', 'All categories'], !PF.cats.length, function () { pfSet({ cats: [] }); })];
    S.categories.forEach(function (c) {
      var n = all.filter(function (tx) { return inCat(tx, c.id); }).length, on = PF.cats.indexOf(c.id) > -1;
      if (!n && !on) return;   // only the ones used this month, and any already picked
      cats.push(chipBtn(['cat:' + c.id, c.name + ' (' + n + ')', c.id], on, function () {
        pfSet({ cats: on ? PF.cats.filter(function (x) { return x !== c.id; }) : PF.cats.concat([c.id]) });
      }));
    });
    root.appendChild(fsSection('Category (pick any)', cats));
    var cards = S.accounts.filter(isCard), others = S.accounts.filter(function (a) { return !isCard(a); });
    var accts = [['all', 'All']].concat(cards.length && others.length ? [['cards', 'All cards'], ['accounts', 'All accounts']] : [])
      .concat(cards.concat(others).map(function (a) { return [String(a.id), a.name]; }));
    root.appendChild(fsSection('Card or account', accts.map(function (a) { return chipBtn(['acct:' + a[0], a[1]], PF.acct === a[0], function () { pfSet({ acct: a[0] }); }); })));
    $('fsShow').textContent = 'Show ' + PSHOWN + (PSHOWN === 1 ? ' purchase' : ' purchases');
    $('fsClear').disabled = !pfCount();
    if (had) { var back = root.querySelector('[data-k="' + had.replace(/"/g, '') + '"]'); if (back) back.focus(); }
  }
  function setMenu(open) {   // the ⋯ menu next to Select: Import and Export CSV
    $('pMenu').hidden = !open;
    $('pMenuBtn').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) $('importBtn').focus();
  }
  function openFilterSheet() { drawFilterSheet(); var d = $('fsSheet'); if (!d.open) d.showModal(); }
  function closeFilterSheet() { var d = $('fsSheet'); if (d.open) d.close(); }
  function acctFilterName(f) {
    if (f === 'cards') return 'All cards';
    if (f === 'accounts') return 'All accounts';
    return (S.acctMap[f] || {}).name || '';
  }
  function renderPurchases() {
    if (!PF_READ) pfLoad();
    pfTidy();
    var q = $('q').value.trim().toLowerCase(), mode = PF.sort, cats = PF.cats;
    var joined = joinSplits(S.transactions), since = weekAgo();
    PALL = joined;
    drawChips(joined);
    var rows = joined.filter(function (tx) {
      if (!acctMatch(tx, PF.acct)) return false;
      if (PF.show === 'week' && tx.date < since) return false;
      if (PF.show === 'unsorted' && !needsCat(tx)) return false;
      if (PF.show === 'refunds' && tx.amount >= 0) return false;
      if (cats.length && !cats.some(function (id) { return inCat(tx, id); })) return false;
      if (!q) return true;
      var acct = (S.acctMap[tx.account_id] || {}).name || '';
      return tx.description.toLowerCase().indexOf(q) > -1 || acct.toLowerCase().indexOf(q) > -1 ||
        (tx._parts || [tx]).some(function (p) { return (catName(txCat(p)) || 'pick a category').toLowerCase().indexOf(q) > -1; });
    });
    rows = sorted(rows, mode);
    var body = $('purchBody'); clear(body);
    var sum = 0, byDate = mode === 'date-desc' || mode === 'date-asc', byAcct = mode === 'card', group = null, dayTotal = null;
    // income logged this month sits with the purchases of its day, in green, outside the spending total
    var incomes = (S.overview.received || []).filter(function (r) { return PF.acct === 'all' && !cats.length && (!q || ('income ' + r.source).toLowerCase().indexOf(q) > -1); });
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
      var tx = item.tx, spend = cats.length ? catsSpend(tx, cats) : spendOf(tx);
      sum += spend;   // "Not spending" rows like payroll and card payments are left out
      if (byDate && tx.date !== group) {
        group = tx.date;
        dayTotal = h('span', { 'class': 'tx-day-total money' });
        body.appendChild(h('li', { 'class': 'tx-day' }, [h('span', { text: dayLabel(tx.date) }), dayTotal]));
        dayTotal._sum = 0;
      }
      if (byAcct && tx.account_id !== group) {   // sorted by card or account: a heading for each, with its total
        group = tx.account_id;
        var ga = S.acctMap[tx.account_id];
        dayTotal = h('span', { 'class': 'tx-day-total money' });
        body.appendChild(h('li', { 'class': 'tx-day' }, [h('span', { text: ga ? ga.name + (isCard(ga) ? ' \u00b7 card' : ' \u00b7 account') : 'No card or account' }), dayTotal]));
        dayTotal._sum = 0;
      }
      if ((byDate || byAcct) && spend) { dayTotal._sum += spend; dayTotal.textContent = money(dayTotal._sum); }
      body.appendChild(txRow(tx, byDate));
    });
    var catF = cats.length === 1 ? cats[0] : null;
    if (!rows.length) body.appendChild(h('li', { 'class': 'empty', text: catF !== null && !q && PF.acct === 'all' && PF.show === 'all' ? 'No ' + S.catMap[catF].name + ' purchases in ' + monthName(month) + (month === S.today.slice(0, 7) ? ' yet.' : '.')
      : S.transactions.length ? 'Nothing this month matches.' : 'Nothing for ' + monthName(month) + ' yet. Tap + to add one.' }));
    $('listCount').textContent = rows.length + (rows.length === 1 ? ' purchase' : ' purchases');
    var fc = catF !== null && S.catMap[catF];
    if (fc) {   // one category: say so plainly at the top, with how it stands against its limit (its chip above takes it off)
      var limit = fc.monthly_limit + ((S.overview.rollover || {})[catF] || 0), note;
      if (!fc.counts) note = 'Doesn’t count toward the budget';
      else if (limit > 0) note = money(sum) + ' of ' + money(limit) + ' \u00b7 ' + (sum > limit ? money(sum - limit) + ' over' : money(limit - sum) + ' left');
      else note = money(sum) + ' spent';
      body.insertBefore(h('li', { 'class': 'cat-banner' }, [catDot(catF),
        h('span', { 'class': 'cat-banner-txt' }, [h('strong', { text: 'Only ' + fc.name }), h('small', { 'class': 'money', text: note + (q || PF.acct !== 'all' || PF.show !== 'all' ? ' (with your search and other filters)' : '') })])]), body.firstChild);
    }
    SHOWN = rows.filter(function (it) { return it.tx && !it.tx._parts; }).map(function (it) { return it.tx.id; });
    PSHOWN = rows.filter(function (it) { return it.tx; }).length;
    if ($('fsSheet').open) $('fsShow').textContent = 'Show ' + PSHOWN + (PSHOWN === 1 ? ' purchase' : ' purchases');
    drawPickBar();
    $('listTotal').textContent = 'Spent ' + money(sum) + (q || PF.acct !== 'all' || PF.show !== 'all' || cats.length ? '' : ' \u00b7 ' + money(S.overview.left) + ' left');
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
    var cardF = PF.acct, byMonth = {};
    joinSplits(SEARCH.results).forEach(function (tx) {
      var m = tx.budget_month || tx.date.slice(0, 7);
      if (m === month || !acctMatch(tx, cardF)) return;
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
    if (open) {
      // Paid early or late: change the day it came in. It still counts as the same scheduled paycheck.
      var when = h('input', { type: 'date', id: 'inc-date-' + r.id, value: r.date });
      when.addEventListener('change', function () {
        if (when.value && when.value !== r.date) save('PUT', '/api/income_log/' + r.id, { date: when.value, amount: r.amount, source: r.source || '' });
      });
      var moved = r.payday && r.payday !== r.date;
      li.appendChild(h('div', { 'class': 'tx-more' }, [
      h('div', { 'class': 'fields' }, [labeled('inc-date-' + r.id, 'Came in on', when)]),
      h('p', { 'class': 'hint', text: (moved ? 'Your ' + shortDate(r.payday) + ' paycheck, in ' + (r.date < r.payday ? 'early' : 'late') + '. ' : '') +
        'Counts toward ' + monthName(r.date.slice(0, 7)) + '’s pay. It doesn’t change your spending.' }),
      h('div', { 'class': 'tx-actions' }, [h('button', { 'class': 'btn ghost small danger', type: 'button', text: 'Remove income', onclick: function () {
        sure((r.source || 'this income') + ' on ' + usDate(r.date)).then(function (ok) { if (ok) { delete OPEN_TX['inc' + r.id]; save('DELETE', '/api/income_log/' + r.id); } }); } })])]));
    }
    return li;
  }
  function txRow(tx, byDate) {
    if (PICK) return pickRow(tx, byDate);
    var open = !!OPEN_TX[tx.id], cid = txCat(tx), cname = catName(cid), acct = (S.acctMap[tx.account_id] || {}).name || '';
    var sub = [];
    if (!byDate) sub.push(dayLabel(tx.date));
    if (tx.budget_month && tx.budget_month !== tx.date.slice(0, 7)) sub.push(h('span', { 'class': 'tx-moved', text: 'Counts in ' + monthName(tx.budget_month) }));
    var ak = (S.acctMap[tx.account_id] || {}).kind;
    if (ak === 'emergency' || ak === 'hysa') sub.push(h('span', { 'class': 'tx-saved', text: 'From ' + (S.acctMap[tx.account_id] || {}).name }));
    else if (backOf(tx) > 0) {
      var own = (tx._parts || []).filter(function (p) { return p.category_id !== paidBackId(); })[0];
      if (own && catName(txCat(own))) sub.push(catLabel(txCat(own)));
      sub.push(h('span', { 'class': 'tx-back money', text: backOf(tx) === tx.amount ? 'All paid back' : money(backOf(tx)) + ' coming back' }));
    }
    else if (tx._parts) sub.push(h('span', { 'class': 'tx-split' }, ['Split: '].concat(tx._parts.reduce(function (a, p, i) {
      if (i) a.push(', ');
      a.push(catName(txCat(p)) ? catLabel(txCat(p)) : 'No category');
      return a;
    }, []))));
    else if (cid === null) sub.push(h('span', { 'class': 'tx-pick', text: 'Pick a category' }));
    else if (cname) sub.push(catLabel(cid));
    if (acct && ak !== 'emergency' && ak !== 'hysa') sub.push(acct);   // which card or account paid
    var subLine = sub.length ? h('span', { 'class': 'tx-sub' }, sub.reduce(function (a, x, i) { if (i) a.push(' · '); a.push(x); return a; }, [])) : null;
    var who = (S.people || {})[tx.added_by];   // only set when more than one person shares the budget
    var toggle = h('button', { type: 'button', 'class': 'tx-row' + (who ? ' has-who' : ''), id: 'tx-' + tx.id, 'aria-expanded': open ? 'true' : 'false', 'aria-controls': 'tx-more-' + tx.id }, [
      h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: tx.description }), subLine]),
      who ? avatar(who, 'tiny') : null,
      who ? h('span', { 'class': 'sr-only', text: 'Added by ' + who.name }) : null,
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
    var mine = backOnly(tx) ? tx._parts.filter(function (p) { return p.category_id !== paidBackId(); })[0] : null;
    function upd(changes, after) {   // a split purchase changes every part
      (tx._parts || [tx]).filter(function (p) { return !mine || !('category_id' in changes) || p === mine; }).reduce(function (pr, p) { return pr.then(function () { return api('PUT', '/api/transactions/' + p.id, txBody(p, changes)); }); }, Promise.resolve())
        .then(load).then(function () { if (after) after(); }).catch(function (e) { showError(e); load(); });
    }
    var auto = catName(tx.auto_category_id);
    var catOf = mine || tx;   // paid back in part: the category is your share's
    var cat = h('select', { id: 'tx-cat-' + tx.id, 'class': cid === null ? 'pick' : '' });
    cat.appendChild(opt('', auto ? 'Automatic (' + auto + ')' : 'Pick a category', catOf.category_id === null));
    S.categories.forEach(function (c) { cat.appendChild(opt(c.id, c.name, catOf.category_id === c.id)); });
    cat.addEventListener('change', function () {
      var v = cat.value ? +cat.value : null;
      upd({ category_id: v }, tx._parts ? null : function () { askRule(tx.description, v); });   // picked by hand: offer a rule for the store
    });
    var date = h('input', { type: 'date', id: 'tx-date-' + tx.id, value: tx.date });
    date.addEventListener('change', function () { if (date.value) upd({ date: date.value }); });
    var rm = h('button', { 'class': 'btn ghost small danger', type: 'button', text: 'Remove purchase' });
    rm.addEventListener('click', function () {   // gone at once, with Undo, like adding one
      var parts = tx._parts || [tx];
      delete OPEN_TX[tx.id];
      api('DELETE', '/api/transactions/' + tx.id)   // the server removes every part with it
        .then(load).then(function () { toast('Removed ' + tx.description + '.', 'Undo', function () { restore(parts); }); })
        .catch(function (e) { showError(e); load(); });
    });
    var splitting = (tx._parts && !backOnly(tx)) || SPLITTING[tx.id];
    var splitBtn = splitting ? null : h('button', { 'class': 'btn ghost small', type: 'button', text: 'Split into categories', onclick: function () {
      SPLITTING[tx.id] = true; var li2 = $('tx-' + tx.id).parentNode; li2.replaceWith(txRow(tx, byDate)); } });
    li.appendChild(h('div', { 'class': 'tx-more', id: 'tx-more-' + tx.id }, [
      h('div', { 'class': 'fields' }, [
        labeled('tx-desc-' + tx.id, 'Store or note', textInput('tx-desc-' + tx.id, tx.description, function (v) { upd({ description: v }); }, { max: 120 })),
        splitting || mine ? null : labeled('tx-amt-' + tx.id, tx.amount < 0 ? 'Amount (a refund)' : 'Amount', moneyInput('tx-amt-' + tx.id, tx.amount, function (n) { if (n) upd({ amount: n }); }, { min: -1e9 })),
        splitting ? null : h('div', {}, [h('label', { 'for': 'tx-cat-' + tx.id, text: 'Category' }), cat]),
        h('div', {}, [h('label', { 'for': 'tx-acct-' + tx.id, text: 'Paid with' }),
          selectInput('tx-acct-' + tx.id, acctItems(), tx.account_id, function (v) { upd({ account_id: +v }); }, 'Paid with')]),
        splitting || tx.amount <= 0 || !notSpendingHint(tx.account_id) ? null : h('p', { 'class': 'hint tx-cat-hint', text: notSpendingHint(tx.account_id) }),
        labeled('tx-date-' + tx.id, 'Date', date),
        h('div', {}, [h('label', { 'for': 'tx-bm-' + tx.id, text: 'Budget month' }),
          selectInput('tx-bm-' + tx.id, [[tx.date.slice(0, 7), monthName(tx.date.slice(0, 7)) + ' (its date)'],
            [shiftMonth(tx.date.slice(0, 7), 1), monthName(shiftMonth(tx.date.slice(0, 7), 1))]],
            tx.budget_month || tx.date.slice(0, 7), function (v) { upd({ budget_month: v === tx.date.slice(0, 7) ? null : v }); }, 'Budget month')])
      ]),
      splitting ? splitEditor(tx, byDate) : null,
      splitting || tx.amount <= 0 ? null : tripPick(tx),
      splitting || tx.amount <= 0 ? null : paybackBox(tx, byDate),
      h('p', { 'class': 'hint', text: (who ? 'Added by ' + who.name + '. ' : '') + 'Changes save on their own.' }),
      h('div', { 'class': 'tx-actions' }, [splitBtn, rm])
    ]));
    return li;
  }

  /* Someone's paying me back: Half, All, or an amount. The part coming back moves into Paid back,
     so only your share counts. The card still owes all of it, and the money that comes back needs no entry. */
  var PAYBACK = {};
  function paybackBox(tx, byDate) {
    var back = backOf(tx), root = tx.split_id || tx.id, msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    function redraw() { var li = $('tx-' + tx.id); if (li) li.parentNode.replaceWith(txRow(tx, byDate)); }
    function setBack(n, extraOk) {
      if (!isFinite(n) || n < 0) return setMsgEl(msg, 'Type how much is coming back.', true);
      if (n > tx.amount && !extraOk) {   // they sent more than it cost, like covering the tip: the rest is income
        var over = n - tx.amount;
        return ask({ title: 'They sent more than it cost?', text: 'That’s ' + money(over) + ' more than ' + tx.description + '. All ' + money(tx.amount) +
          ' will be paid back, and the extra ' + money(over) + ' goes in as income.', yes: 'Do that', no: 'Cancel' })
          .then(function (ok) { if (ok) setBack(n, true); });
      }
      var was = back, wasCat = (backOnly(tx) ? tx._parts.filter(function (p) { return p.category_id !== paidBackId(); })[0] : tx).category_id;
      var all = Math.min(n, tx.amount), extra = n - all;
      api('POST', '/api/transactions/' + root + '/paid-back', { amount: n, extra_as_income: extra > 0 }).then(function (r) {
        delete PAYBACK[tx.id];
        return load().then(function () { return r; });
      }).then(function (r) {
        var said = all ? money(all) + ' of ' + tx.description + ' is coming back.' : tx.description + ' counts in full again.';
        if (extra) said = 'All of ' + tx.description + ' is paid back, and ' + money(extra) + ' extra is in as income.';
        toast(said, 'Undo', function () {
          (r.income_id ? api('DELETE', '/api/income_log/' + r.income_id) : Promise.resolve()).then(function () {
            return api('POST', '/api/transactions/' + root + '/paid-back', { amount: was });
          }).then(function () {   // "All" forgot your share's category: put it back
            if (all === tx.amount && was < tx.amount && wasCat !== null)
              return api('PUT', '/api/transactions/' + root, txBody(tx, { amount: tx.amount - was, category_id: wasCat }));
          }).then(load).catch(showError);
        });
      }).catch(function (e) { setMsgEl(msg, plain(e), true); });
    }
    var box = h('div', { 'class': 'payback' });
    if (back && !PAYBACK[tx.id]) {
      box.appendChild(h('p', { 'class': 'hint money', text: back === tx.amount ? 'All ' + money(tx.amount) + ' is coming back, so none of it counts toward the budget.'
        : money(back) + ' of ' + money(tx.amount) + ' is coming back. Only your ' + money(tx.amount - back) + ' counts toward the budget.' }));
      box.appendChild(h('div', { 'class': 'payback-pick' }, [
        h('button', { 'class': 'btn ghost small', type: 'button', text: 'Change amount', onclick: function () { PAYBACK[tx.id] = true; redraw(); } }),
        h('button', { 'class': 'btn ghost small', type: 'button', text: 'Nobody’s paying me back', onclick: function () { setBack(0); } })]));
    } else if (PAYBACK[tx.id]) {
      var amt = h('input', { 'class': 'cell', type: 'text', id: 'tx-back-' + tx.id, inputmode: 'decimal', placeholder: '0.00', value: back ? toInput(back) : '' });
      box.appendChild(h('p', { 'class': 'hint', text: 'How much is coming back? Only your share will count toward the budget. The money they send you doesn’t need adding.' }));
      box.appendChild(h('div', { 'class': 'payback-pick' }, [
        h('button', { 'class': 'btn ghost small', type: 'button', text: 'Half', onclick: function () { setBack(Math.round(tx.amount / 2)); } }),
        h('button', { 'class': 'btn ghost small', type: 'button', text: 'All of it', onclick: function () { setBack(tx.amount); } }),
        labeled('tx-back-' + tx.id, 'Or an amount', amt),
        h('button', { 'class': 'btn small', type: 'button', text: 'Save', onclick: function () { setBack(toCents(amt.value)); } }),
        h('button', { 'class': 'btn ghost small', type: 'button', text: 'Cancel', onclick: function () { delete PAYBACK[tx.id]; redraw(); } })]));
    } else {
      box.appendChild(h('div', {}, [h('button', { 'class': 'btn ghost small', type: 'button', text: 'Someone’s paying me back',
        onclick: function () { PAYBACK[tx.id] = true; redraw(); var a = $('tx-back-' + tx.id); if (a) a.focus(); } })]));
    }
    box.appendChild(msg);
    return box;
  }

  /* Splitting one purchase across categories (a store run that's part groceries, part household).
     The first line takes whatever the others don't, until you change it yourself. */
  var SPLITTING = {};
  function splitEditor(tx, byDate) {
    var sign = tx.amount < 0 ? -1 : 1, total = Math.abs(tx.amount), n = 0, firstTouched = !!tx._parts;
    var start = tx._parts ? tx._parts.map(function (p) { return { cat: p.category_id, amt: Math.abs(p.amount) }; })
      : [{ cat: tx.category_id, amt: total }, { cat: null, amt: 0 }];
    var rows = h('div', { 'class': 'split-rows' }), left = h('p', { 'class': 'hint money split-left' });
    function amts() { return [].slice.call(rows.querySelectorAll('.split-amt')); }
    function update() {
      var a = amts();
      if (!firstTouched && a.length > 1) {
        var others = a.slice(1).reduce(function (x, i) { var c = inputCents(i); return x + (c > 0 ? c : 0); }, 0);
        a[0].value = toInput(Math.max(0, total - others));
      }
      var rest = total - a.reduce(function (x, i) { var c = inputCents(i); return x + (c > 0 ? c : 0); }, 0);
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
            var c = inputCents(r.querySelector('.split-amt')), v = r.querySelector('select').value;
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
    if (first) first.textContent = found !== null && S.catMap[found] ? S.catMap[found].name + ' (picked for you)' : 'Pick for me';
  }
