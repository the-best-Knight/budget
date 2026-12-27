  /* ---------- the Overview's ring by category, pace and latest purchases, and the accounts column ---------- */

  /* The ring in the month's colors: one piece per category, as a share of the budget. */
  function drawRingParts(t, wait) {
    var g = $('heroSegs'), key = $('ringKey'); clear(g); clear(key);
    var whole = Math.max(t.budget, t.spent, 1), C = 2 * Math.PI * 40, at = 0;
    var parts = t.by_category.filter(function (b) { return b.spent > 0; }).sort(function (a, b) { return b.spent - a.spent; });
    var list = parts.map(function (b) { return { id: b.id, name: (S.catMap[b.id] || {}).name || 'Other', v: b.spent, c: catVar(b.id) }; });
    if (t.unsorted_amount > 0) list.push({ id: null, name: 'No category', v: t.unsorted_amount, c: '--muted' });
    list.forEach(function (p, i) {
      var len = p.v / whole * C, gap = list.length > 1 ? Math.min(1.5, len / 3) : 0;
      var c = s('circle', { cx: 48, cy: 48, r: 40, 'stroke-dasharray': Math.max(0.5, len - gap).toFixed(2) + ' ' + C.toFixed(2), 'stroke-dashoffset': (-at).toFixed(2) });
      c.style.stroke = 'var(' + p.c + ')'; g.appendChild(c); at += len;
      if (i > 5) return;   // the biggest six are named; every category is in Limits
      var dot = h('i', { 'aria-hidden': 'true' }); dot.style.background = 'var(' + p.c + ')';
      var row = h('button', { type: 'button', onclick: function () { if (p.id !== null) showCatPurchases(p.id); else selectTab(tabNamed('tab-purchases'), false); } },
        [dot, h('span', { 'class': 'rk-name', text: p.name }), h('span', { 'class': 'num money', text: money(p.v) })]);
      function lit(on) { g.classList.toggle('dim', on); c.classList.toggle('lit', on); }
      row.addEventListener('pointerenter', function () { lit(true); }); row.addEventListener('pointerleave', function () { lit(false); });
      row.addEventListener('focus', function () { lit(true); }); row.addEventListener('blur', function () { lit(false); });
      key.appendChild(h('li', {}, [row]));
    });
    // on the first open the ring runs once round before the colors take over
    var ring = $('heroRing');
    ring.classList.toggle('parts', list.length > 0 && !wait);
    if (wait && list.length) setTimeout(function () { ring.classList.add('parts'); }, 1400);
    function round(c) { return money(Math.round(c / 100) * 100).replace(/[.,]00$/, ''); }
    $('ringSpent').textContent = round(t.spent);
    $('ringOf').textContent = 'of ' + round(t.budget);
    $('ringMid').classList.toggle('over', t.spent > t.budget);
  }

  function renderOverviewExtras(t) {
    drawPace($('ovPaceChart'), t);
    var diff = t.expected - t.spent;
    $('ovPaceCap').textContent = !t.day || !t.spent ? 'Nothing spent yet.' : diff >= 0 ? money(diff) + ' under an even pace. The dashed line is an even pace.' : money(-diff) + ' ahead of an even pace. The dashed line is an even pace.';
    var ul = $('latestList'); clear(ul);
    var list = sorted(joinSplits(S.transactions), 'date-desc').slice(0, 8);
    list.forEach(function (tx) {
      var cid = txCat(tx), split = !!tx._parts, icon = h('span', { 'class': 'lt-dot', 'aria-hidden': 'true', text: (tx.description || '?').trim().charAt(0).toUpperCase() });
      icon.style.setProperty('--c', !split && cid !== null && (S.catMap[cid] || {}).counts ? 'var(' + catVar(cid) + ')' : 'var(--muted)');
      ul.appendChild(h('li', {}, [h('button', { 'class': 'lt-row', type: 'button', onclick: function () { openLatest(tx); } }, [icon,
        h('span', { 'class': 'feed-main' }, [h('span', { 'class': 'feed-name', text: tx.description }),
          h('span', { 'class': 'feed-sub', text: (split ? 'Split' : catName(cid) || 'Pick a category') + ' \u00b7 ' + shortDate(tx.date) })]),
        h('span', { 'class': 'feed-amt num money' + (tx.amount < 0 ? ' pos' : ''), text: tx.amount < 0 ? '+' + money(-tx.amount) : money(tx.amount) })])]));
    });
    if (!list.length) ul.appendChild(h('li', { 'class': 'hint', text: 'No purchases in ' + monthName(month) + ' yet.' }));
  }
  function openLatest(tx) {   // that purchase on the Purchases page, opened, with no filters in the way
    if (!PF_READ) pfLoad();
    $('q').value = ''; PF.cats = []; PF.show = 'all'; PF.acct = 'all'; pfSave();
    OPEN_TX[tx.id] = true; DIRTY['view-purchases'] = true;
    selectTab(tabNamed('tab-purchases'), false);
    var row = document.querySelector('#purchBody .tx.open');
    if (row) { row.scrollIntoView({ block: 'center' }); var b = row.querySelector('button'); if (b) b.focus({ preventScroll: true }); }
  }

  /* The page's name over the page, on a computer or tablet. */
  function showPageName() {
    var on = tabs.filter(function (t) { return t.getAttribute('aria-selected') === 'true'; })[0];
    if (!on || !S) return;
    var home = on.id === 'tab-overview', now = month === S.today.slice(0, 7), t = S.overview;
    $('pageNameTxt').textContent = home ? monthName(month) + (now ? ' so far' : ' ' + month.slice(0, 4)) : on.textContent.trim();
    $('pageNameSub').textContent = home && now ? 'Day ' + t.day + ' of ' + t.days_in_month : home ? '' : monthName(month) + ' ' + month.slice(0, 4);
  }

  /* The accounts column. From 1180px wide it holds the Overview's Savings, What you owe and Coming up
     sections, so nothing shows twice. Below that they go back to the Overview. */
  var SIDE = { show: 'all', have: false, owe: false }, sideWide = window.matchMedia ? window.matchMedia('(min-width:1180px)') : null;
  function sideOn() { return !!(sideWide && sideWide.matches); }
  function placeSide() {
    var on = sideOn(), end = $('ovLatest');
    $('side').hidden = !on;
    [['ov-savings', 'haveBox'], ['ov-cards', 'oweBox'], ['ov-coming', 'nextBox']].forEach(function (x) {
      var pane = $(x[0]);
      if (on) { $(x[1]).appendChild(pane); pane.removeAttribute('role'); pane.removeAttribute('aria-labelledby'); }
      else { end.parentNode.insertBefore(pane, x[0] === 'ov-coming' ? end.nextSibling : end);   /* the long list goes last, so the two columns end close together */
        pane.setAttribute('role', 'tabpanel'); pane.setAttribute('aria-labelledby', 'ovp-' + x[0].slice(3)); }
    });
  }
  function sideRow(color, name, sub, amount, cls, label, go) {
    var dot = h('span', { 'class': 'lt-dot', 'aria-hidden': 'true', text: name.trim().charAt(0).toUpperCase() });
    dot.style.setProperty('--c', color);
    return h('li', {}, [h('button', { 'class': 'side-row', type: 'button', title: label, onclick: go }, [dot,
      h('span', { 'class': 'feed-main' }, [h('span', { 'class': 'feed-name', text: name }), sub ? h('span', { 'class': 'feed-sub', text: sub }) : null]),
      h('span', { 'class': 'feed-amt num money ' + cls, text: amount })])]);
  }
  function renderSide(t) {
    if (!sideOn()) return;
    if ($('view-overview').hidden) { renderAttention(t); renderFeed(t); renderCards(t); renderSavings(t); }   // the Overview draws these itself when it's open
    [].forEach.call($('sideSeg').children, function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-show') === SIDE.show ? 'true' : 'false'); });
    var pots = savingsAccounts(), chk = S.accounts.filter(function (a) { return a.kind === 'checking'; })[0], now = S.forecast ? S.forecast.now : null, cards = t.cards || [];
    $('sideHave').hidden = SIDE.show === 'owe'; $('sideOwe').hidden = SIDE.show === 'have';
    $('haveSum').textContent = money(pots.reduce(function (n, a) { return n + a.balance; }, 0) + (now || 0));
    $('oweSum').textContent = money(cards.reduce(function (n, c) { return n + Math.max(0, c.owed); }, 0));
    var have = $('haveList'), owe = $('oweList'); clear(have); clear(owe);
    if (chk) have.appendChild(sideRow('var(--kc-blue)', chk.name, now === null ? 'Add your balance' : 'Checking', now === null ? '' : money(now), now < 0 ? 'neg' : '', 'Update balances', openCheckin));
    if (!SIDE.have) pots.forEach(function (a) {
      have.appendChild(sideRow('var(--kc-teal)', a.name, a.goal > 0 ? Math.round(Math.max(0, a.balance) / a.goal * 100) + '% of goal' : 'Savings', money(a.balance), a.balance < 0 ? 'neg' : '', 'Savings details', function () { sideOpen('have', true); }));
    });
    var colors = cardColors(S.accounts);
    if (!SIDE.owe) cards.forEach(function (o) {
      var lim = (S.acctMap[o.account_id] || {}).credit_limit;
      owe.appendChild(sideRow(colors[o.account_id], o.name, lim ? Math.round(Math.max(0, o.owed) / lim * 100) + '% used' : 'Card', o.owed < 0 ? money(-o.owed) + ' credit' : money(o.owed), o.owed < 0 ? 'pos' : '', 'Open ' + o.name,
        function () { CARD_OPEN[o.account_id] = true; renderCards(S.overview); sideOpen('owe', true); }));
    });
    if (!cards.length && !SIDE.owe) owe.appendChild(h('li', { 'class': 'hint', text: 'No credit cards.' }));
    [['have', 'Savings and moving money', 'Close savings'], ['owe', 'Pay or update cards', 'Close cards']].forEach(function (x) {
      $(x[0] + 'Box').hidden = !SIDE[x[0]];
      $(x[0] + 'More').textContent = SIDE[x[0]] ? x[2] : x[1];
      $(x[0] + 'More').setAttribute('aria-expanded', SIDE[x[0]] ? 'true' : 'false');
    });
  }
  function sideOpen(k, on) { SIDE[k] = on; renderSide(S.overview); $(k + 'More').focus({ preventScroll: true }); }
  function initSide() {
    placeSide();
    if (sideWide && sideWide.addEventListener) sideWide.addEventListener('change', function () { placeSide(); if (S) renderSide(S.overview); });
    $('sideSeg').addEventListener('click', function (e) { var b = e.target.closest('button'); if (b && S) { SIDE.show = b.getAttribute('data-show'); renderSide(S.overview); } });
    ['have', 'owe'].forEach(function (k) { $(k + 'More').addEventListener('click', function () { sideOpen(k, !SIDE[k]); }); });
    $('sideCal').addEventListener('click', showCalendar);
    $('latestAll').addEventListener('click', function () { selectTab(tabNamed('tab-purchases'), false); window.scrollTo(0, 0); });
    $('hideBtn').addEventListener('click', function () {
      document.body.classList.remove('revealed');
      savePrefs({ privacy: !SESSION.user.prefs.privacy }).then(showHidden).catch(showError);
    });
    var last = '', box = $('ovPaceBox');
    if (window.ResizeObserver) new ResizeObserver(function () {
      var size = box.clientWidth + 'x' + box.clientHeight; if (!box.clientWidth || size === last || !S) return; last = size; drawPace($('ovPaceChart'), S.overview);
    }).observe(box);
    var rail = document.querySelector('.tabs'), wide = window.matchMedia ? window.matchMedia('(min-width:681px)') : null;
    function turn() { rail.setAttribute('aria-orientation', wide && wide.matches ? 'vertical' : 'horizontal'); }
    turn(); if (wide && wide.addEventListener) wide.addEventListener('change', turn);
  }
  function showHidden() {   // the eye button and the Hide amounts setting are the same switch
    var on = !!SESSION.user.prefs.privacy, b = $('hideBtn');
    document.body.classList.toggle('privacy', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false'); b.title = on ? 'Show amounts' : 'Hide amounts';
  }
