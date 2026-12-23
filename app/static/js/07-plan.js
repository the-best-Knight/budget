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

  var REP_MODE = 'total';   // or 'card': each month's bar split by card or account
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
        // The name starts with the month as the bar shows it, so "click Jul" works by voice (WCAG 2.5.3).
        'aria-label': monthName(m.month, 'short') + ': ' + money(m.spent) + ' spent' + (over ? ', ' + money(m.spent - bud) + ' over budget' : '') });
      g.appendChild(s('rect', { x: (L + slot * i).toFixed(1), y: 0, width: slot.toFixed(1), height: H, 'class': 'rep-hit' }));   // easy to tap
      var base = Math.min(m.spent, bud || m.spent), yb = y(base), yt = y(m.spent);
      var stack = s('g', { 'class': 'rep-stack' + (m.partial ? ' partial' : '') });   // a month still going fades as one piece, so no seams show where its parts meet
      if (byCard) {   // one stacked piece per card, bottom up, in each card's color
        var top = H - B;
        accts.forEach(function (a, k) {
          var v = (m.by_account || {})[a.id] || 0; if (v <= 0) return;
          var hgt = v / maxV * (H - T - B), piece = s('rect', { x: x.toFixed(1), y: (top - hgt).toFixed(1), width: bw.toFixed(1), height: Math.max(1, hgt).toFixed(1),
            'class': 'rep-bar rep-piece' });
          piece.style.fill = colors[a.id]; piece.style.animationDelay = (i * 25 + k * 40) + 'ms';
          piece.appendChild(s('title', {}, a.name + ': ' + money(v)));
          stack.appendChild(piece); top -= hgt;
        });
        over = false;
      } else {
      var bar = s('rect', { x: x.toFixed(1), y: yb.toFixed(1), width: bw.toFixed(1), height: Math.max(0, H - B - yb).toFixed(1), rx: 5,
        'class': 'rep-bar' });
      bar.style.animationDelay = (i * 25) + 'ms';
      stack.appendChild(bar);
      }
      if (over) {   // the part above the budget, in red, stacked on top
        var ob = s('rect', { x: x.toFixed(1), y: yt.toFixed(1), width: bw.toFixed(1), height: Math.max(2, yb - yt).toFixed(1), rx: 5, 'class': 'rep-bar over' });
        ob.style.animationDelay = (i * 25 + 120) + 'ms';
        stack.appendChild(ob);
        g.appendChild(s('text', { x: cx.toFixed(1), y: (yt - 20).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-over money', 'aria-hidden': 'true' }, '+' + (compact ? shortMoney(m.spent - bud) : money(m.spent - bud))));
      }
      if (m.spent) g.appendChild(s('text', { x: cx.toFixed(1), y: (yt - 6).toFixed(1), 'text-anchor': 'middle', 'class': 'rep-val money', 'aria-hidden': 'true' }, compact ? shortMoney(m.spent) : money(m.spent)));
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
      ? 'Each color is a card or account. Tap a bar to see that month. You can change their colors in Setup.'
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
          h('span', { 'class': 'hint money', text: 'Average ' + money(a) + (c.limit ? ' · limit ' + money(c.limit) : '') + (c.limit && now > c.limit ? ' · ' + money(now - c.limit) + ' over' : '') })]),   // over said in words, not only in red
        spark,
        h('span', { 'class': 'repcat-now money' + (c.limit && now > c.limit ? ' neg' : '') }, [money(now)])
      ]));
    });
  }

  /* ---------- More (phones; the tab was called Plan): one card per planning page, each with its key number ---------- */
  // Extra tools: on if you turned them on, or (until you choose) if they already hold something.
  var TOOL_NAMES = [['goals', 'Goals'], ['debt', 'Debt payoff'], ['net', 'Net worth'], ['retire', 'Retirement'], ['trips', 'Trips']];
  function toolOn(k) {
    var t = SESSION.user.prefs.tools;
    if (t) return t.indexOf(k) > -1;
    return !!{ goals: S.goals.length, debt: S.debts.length, net: S.assets.length, retire: S.retirement.length, trips: S.trips.length }[k];
  }
  function applyTools() {
    var lost = false;
    TOOL_NAMES.forEach(function (x) { var tab = $('tab-' + x[0]); tab.hidden = !toolOn(x[0]); if (tab.hidden && tab.getAttribute('aria-selected') === 'true') lost = true; });
    if (lost) selectTab(0, false);
  }
  var PLAN_PICK = false;   // the Add tools choices are open
  function drawPlan() {
    var box = $('planHub'); clear(box);
    var o = S.overview, nw = S.networth, R = S.retire;
    var goalNeed = S.goals.reduce(function (a, g) { var n = monthsUntil(g.due), left = Math.max(0, g.target - g.saved); return a + (n && left ? Math.ceil(left / n) : 0); }, 0);
    var debtTotal = S.debts.reduce(function (a, d) { return a + d.balance; }, 0), pay = S.debts.length ? payoff(S.debts, S.settings.debt_extra || 0, 'avalanche') : null;
    var tiles = [
      ['tab-reports', 'Reports', 'reports', money(o.spent) + ' of ' + money(o.budget), 'this month · trends and stores'],
      ['tab-goals', 'Goals', 'goals', S.goals.length ? money(goalNeed) + ' a month' : 'Add a goal', S.goals.length ? S.goals.length + (S.goals.length === 1 ? ' goal' : ' goals') + ' you’re saving for' : 'Tires, a trip, Christmas'],
      ['tab-debt', 'Debt', 'debt', S.debts.length ? (pay && pay.months !== null ? 'Debt-free ' + monthsLater(pay.months) : money(debtTotal)) : 'No debts added', S.debts.length ? money(debtTotal) + ' to pay off' : 'Plan the fastest way out'],
      ['tab-net', 'Net worth', 'net', money(nw.assets - nw.debts), 'what you own minus what you owe'],
      ['tab-retire', 'Retirement', 'retire', R.projection ? 'About ' + shortMoney(R.projection.total) + ' at ' + R.projection.at : S.retirement.length ? money(S.retirement.reduce(function (a, r) { return a + r.balance; }, 0)) : 'Add your TSP or 401(k)',
        R.projection ? 'if you keep putting in ' + money(R.monthly_you + R.monthly_employer) + ' a month' : 'Track it and see where it could be'],
      ['tab-trips', 'Trips', 'trips', tripsOwed() > 0 ? money(tripsOwed()) + ' to come' : openTrips().length ? 'Nothing owed to you' : 'Add a trip', 'TDY, PCS and work travel']
    ];
    tiles = tiles.filter(function (t) { return !$(t[0]).hidden; });
    var tray = h('div', { 'class': 'plan-tray' });   // the tools sit in a tray, like the Overview's boxes
    box.appendChild(tray);
    tiles.forEach(function (t) {
      var icon = $(t[0]).querySelector('svg').cloneNode(true); icon.setAttribute('class', 'plan-ico');
      tray.appendChild(h('button', { 'class': 'plan-tile', type: 'button', 'data-tile': t[2], onclick: function () { selectTab(tabs.indexOf($(t[0])), false); window.scrollTo(0, 0); } }, [
        h('span', { 'class': 'plan-tile-icon' }, [icon]),
        h('span', { 'class': 'plan-tile-main' }, [h('span', { 'class': 'plan-tile-title', text: t[1] }), h('span', { 'class': 'plan-tile-value money', text: t[3] }), h('span', { 'class': 'plan-tile-sub', text: t[4] })]),
        s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })
      ]));
      tray.lastChild.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
    });
    // The extra tools are picked right here, where they show up: the tile opens the four choices in
    // place, and ticking one adds its tile at once. Once they're all on there's nothing left to add
    // (Settings > Preferences still turns them off).
    if (!TOOL_NAMES.every(function (x) { return toolOn(x[0]); })) {
      tray.appendChild(h('button', { 'class': 'plan-tile plan-more', type: 'button', id: 'plan-tools', 'aria-expanded': PLAN_PICK ? 'true' : 'false', 'aria-controls': 'plan-pick',
        onclick: function () { PLAN_PICK = !PLAN_PICK; drawPlan(); $('plan-tools').focus(); } }, [
        h('span', { 'class': 'plan-tile-icon', 'aria-hidden': 'true', text: PLAN_PICK ? '\u2212' : '+' }),
        h('span', { 'class': 'plan-tile-main' }, [h('span', { 'class': 'plan-tile-title', text: 'Add tools' }), h('span', { 'class': 'plan-tile-sub', text: 'Goals, debt, net worth, retirement, trips' })])]));
      if (PLAN_PICK) tray.appendChild(h('fieldset', { 'class': 'tools-pick plan-pick', id: 'plan-pick' }, [h('legend', { 'class': 'sr-only', text: 'Tools to show' })].concat(TOOL_NAMES.map(function (x) {
        var cb = h('input', { type: 'checkbox', id: 'plan-pick-' + x[0] });
        cb.checked = toolOn(x[0]);
        cb.addEventListener('change', function () {
          var on = TOOL_NAMES.filter(function (y) { return y[0] === x[0] ? cb.checked : toolOn(y[0]); }).map(function (y) { return y[0]; });
          savePrefs({ tools: on }, null).then(function () { applyTools(); drawPlan(); var c = $('plan-pick-' + x[0]) || $('plan-tools'); if (c) c.focus(); }).catch(showError);
        });
        return h('label', { 'class': 'check' }, [cb, document.createTextNode(x[1])]);
      }))));
    }
    // Setup, Share and Settings: also in the menu under your name, but on a phone the bottom bar is
    // where people look first
    box.appendChild(h('h3', { 'class': 'plan-group-h', text: 'Setup and settings' }));
    var utils = h('div', { 'class': 'plan-tray' });
    box.appendChild(utils);
    [['setup', 'Setup', 'Pay, categories, cards and savings', function () { showSetup(); },
      ['M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z']],
     ['share', 'Share', SESSION.mode === 'password' && SESSION.user.is_admin ? 'Invite someone to this budget' : 'Send someone a link to get Budget', function () { $('shareBtn').click(); },
      ['M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8', 'm16 6-4-4-4 4', 'M12 2v13']],
     ['settings', 'Settings', 'Look, account, people and your data', function () { $('settingsBtn').click(); },
      ['M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z', 'M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0z']]
    ].forEach(function (t) {
      var icon = s('svg', { viewBox: '0 0 24 24', 'class': 'plan-ico', fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
      t[4].forEach(function (d) { icon.appendChild(s('path', { d: d })); });
      var chev = s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' }); chev.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
      utils.appendChild(h('button', { 'class': 'plan-tile plan-util', type: 'button', id: 'plan-' + t[0], onclick: t[3] }, [
        h('span', { 'class': 'plan-tile-icon' }, [icon]),
        h('span', { 'class': 'plan-tile-main' }, [h('span', { 'class': 'plan-tile-title plan-util-title', text: t[1] }), h('span', { 'class': 'plan-tile-sub', text: t[2] })]), chev]));
    });
  }

  /* ---------- More: search for a place in the app ----------
     Each place has its title, a line saying what's there, and extra words people might type for it
     ("wife" finds Invite someone, "dark" finds App appearance). Every word typed has to start a word
     in one of those. It finds places, never purchases (Purchases has its own search). */
  function morePlaces() {
    var admin = SESSION.mode === 'password' && SESSION.user.is_admin;
    var tab = function (id) { return function () { selectTab(tabs.indexOf($(id)), false); window.scrollTo(0, 0); }; };
    var setup = function (k) { return function () { showSetup(); openSetupPart(k); }; };
    var settings = function (k) { return function () { $('settingsBtn').click(); openSettingsPart(k); }; };
    var tools = function () { PLAN_PICK = true; clearMore(); drawPlan(); var b = $('plan-pick') || $('planHub'); b.scrollIntoView({ block: 'center' }); var c = b.querySelector('input'); if (c) c.focus(); };
    var places = [
      ['Pay', 'Setup \u00b7 paychecks and paydays', 'income salary paycheck payday wages', setup('pay')],
      ['Categories and limits', 'Setup \u00b7 what you spend on and how much', 'category categories limit limits budget spending groceries dining fuel', setup('categories')],
      ['Cards and accounts', 'Setup \u00b7 cards, credit limits, checking', 'card cards credit limit limits account accounts checking bank balance colors', setup('accounts')],
      ['Savings', 'Setup \u00b7 savings accounts and plan', 'savings hysa emergency fund save', setup('savings')],
      ['Auto-categorize', 'Setup \u00b7 stores that sort themselves', 'rules auto store stores sort categorize', setup('rules')],
      ['App appearance', 'Settings \u00b7 theme, colors, text size', 'theme dark light mode color colors text font size look accent', settings('lookRoot')],
      ['Preferences', 'Settings \u00b7 start tab, default card, hide amounts', 'start default card cents privacy hide blur round tools', settings('prefsRoot')],
      ['Budget settings', 'Settings \u00b7 currency and warnings', 'currency dollar euro warn warning warnings alert', settings('budgetRoot')],
      ['Account', 'Settings \u00b7 name, password, passkeys', 'name password passkey passkeys face touch id two-step 2fa sign login security', settings('accountRoot')],
      [admin ? 'People and sharing' : 'Share', admin ? 'Settings \u00b7 invite someone' : 'Send someone a link to get Budget',   // the Share button picks the same way
        'invite share people household wife husband partner spouse family member add person', function () { $('shareBtn').click(); }],
      ['Your data', 'Settings \u00b7 download a copy and backups', 'download export backup backups csv data copy', settings('dataRoot')],
      ['Reports', 'Spending trends, stores and limit tips', 'report reports trends chart charts stores history last month spent spending', tab('tab-reports')],
      ['Bills', 'Bills and subscriptions coming up', 'bill bills subscription subscriptions due recurring rent mortgage', tab('tab-bills')],
      ['Purchases', 'Every purchase, with its own search', 'purchase purchases transactions search find spent', tab('tab-purchases')],
      ['Someone’s paying me back', 'Open the purchase in Purchases and tap Someone’s paying me back', 'paid back pay friend friends split dinner venmo zelle cash app reimburse reimbursed owe owes half share', tab('tab-purchases')],
      ['Add a purchase', 'Log something you bought', 'add log new purchase expense spend bought', function () { $('addBtn').click(); }]
    ];
    TOOL_NAMES.forEach(function (x) {
      var words = { goals: 'goal goals bucket buckets set aside saving trip christmas', debt: 'debt debts loan loans payoff pay off interest', net: 'net worth assets own house car', retire: 'retirement retire tsp 401k ira pension', trips: 'trip trips tdy pcs travel per diem voucher dts reimbursement reimbursed move' }[x[0]];
      places.push(toolOn(x[0]) ? [x[1], 'Your ' + x[1].toLowerCase(), words, tab('tab-' + x[0])] : [x[1], 'Add this tool to More', words + ' tool tools add', tools]);
    });
    S.categories.forEach(function (c) { places.push([c.name, 'Spending in Reports', 'category spending ' + c.name, tab('tab-reports')]); });
    return places;
  }
  function clearMore() { $('moreQ').value = ''; showMore(); }
  function showMore() {
    var q = $('moreQ').value.toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').trim(), list = $('moreResults');
    clear(list); list.hidden = !q; $('planHub').hidden = !!q;
    if (!q) return;
    var want = q.split(/\s+/);
    var hits = morePlaces().filter(function (p) {
      var words = (p[0] + ' ' + p[2]).toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').split(/\s+/);
      return want.every(function (w) { return words.some(function (x) { return x.indexOf(w) === 0; }); });
    }).slice(0, 6);
    if (!hits.length) { list.appendChild(h('li', { 'class': 'more-none', text: 'Nothing called that. Try a word like limit, card, theme or invite.' })); return; }
    hits.forEach(function (p) {
      var chev = s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' }); chev.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
      list.appendChild(h('li', {}, [h('button', { 'class': 'more-hit', type: 'button', onclick: function () { clearMore(); p[3](); } }, [
        h('span', { 'class': 'more-hit-main' }, [h('span', { 'class': 'more-hit-title', text: p[0] }), h('span', { 'class': 'more-hit-sub', text: p[1] })]), chev])]));
    });
  }

  /* ---------- goals: saving up for something ---------- */
  function monthsUntil(ym) {
    if (!ym) return null;
    var now = S.today.slice(0, 7), n = (+ym.slice(0, 4) - +now.slice(0, 4)) * 12 + (+ym.slice(5, 7) - +now.slice(5, 7));
    return Math.max(1, n);
  }
  var GOAL_ADD = null;   // the open form: { id, out } to put money in or take it out
  function goalHome(g) { return g.account_id ? S.acctMap[g.account_id] : null; }
  function goalPlaces() { return [['', 'Not set']].concat(S.accounts.filter(function (a) { return a.kind === 'checking'; }).concat(savingsAccounts()).map(function (a) { return [a.id, a.name]; })); }
  function moveGoal(g, cents, undone) {
    return api('POST', '/api/goals/' + g.id + '/move', { amount: cents }).then(load).then(function () {
      if (!undone) toast((cents > 0 ? 'Set aside ' : 'Took out ') + money(Math.abs(cents)) + (cents > 0 ? ' for ' : ' from ') + g.name + '.', 'Undo', function () { moveGoal(g, -cents, true); });
    }).catch(function (e) { load(); showError(e); });
  }
  function card(id, title, extra) { return h('section', { 'class': 'panel', id: id }, [h('div', { 'class': 'card-head' }, [h('h2', { text: title }), extra || null])]); }
  function drawGoals() {
    var box = $('sec-goals'); clear(box);
    var c = card('card-goals', 'Goals and buckets', editButton('goals', 'goals'));
    var perMonth = 0, chk = S.accounts.filter(function (a) { return a.kind === 'checking'; })[0];
    if (EDITING.goals) {
      c.appendChild(h('p', { 'class': 'lede', text: 'Target is the total cost, or 0 for no target. Saved is what you have so far. The "By" date is optional. Money kept in checking is left out of Safe to spend.' }));
      c.appendChild(planTable('goals', S.goals, [['name', 'Goal', 'text'], ['target', 'Target', 'money'], ['saved', 'Saved', 'money'], ['due', 'By (month)', 'month'], ['account_id', 'Kept in', 'account', goalPlaces()]],
        { target: 0, saved: 0, due: null, account_id: chk ? chk.id : null }, 'Add goal'));
    } else {
      var ul = h('ul', { 'class': 'goals num' });
      S.goals.forEach(function (g) {
        var left = Math.max(0, g.target - g.saved), n = monthsUntil(g.due), need = n ? Math.ceil(left / n) : null, done = g.target > 0 && g.saved >= g.target, home = goalHome(g), form = GOAL_ADD && GOAL_ADD.id === g.id ? GOAL_ADD : null;
        if (need && !done) perMonth += need;
        var pct = g.target ? Math.min(1, g.saved / g.target) : 0;
        var meter = h('div', { 'class': 'meter' }, [h('span')]); meter.firstChild.style.width = Math.round(pct * 100) + '%';
        var li = h('li', { 'class': 'goal' + (done ? ' done' : '') }, [
          h('div', { 'class': 'cat-head' }, [h('span', { 'class': 'cat-name', text: g.name }), h('span', { 'class': 'cat-amt money', text: money(g.saved) + (g.target ? ' of ' + money(g.target) : '') })]),
          g.target ? meter : null,
          h('div', { 'class': 'hint money goal-home', text: (done ? 'Done.' : !g.target ? 'No target.' : money(left) + ' to go' + (g.due ? ' by ' + monthName(g.due) + ' ' + g.due.slice(0, 4) + ' \u00b7 ' + money(need) + ' a month.' : '.')) +
            ' ' + (!home ? 'Tap Edit to say which account it\u2019s kept in.' : home.kind === 'checking' ? 'Kept in ' + home.name + ', left out of Safe to spend.' : 'Kept in ' + home.name + '.') }),
          h('div', { 'class': 'goal-foot' }, [goalBtn(g, false, form), g.saved > 0 ? goalBtn(g, true, form) : null])
        ]);
        if (form) {
          var out = form.out, amt = h('input', { 'class': 'cell', type: 'text', id: 'goal-add-' + g.id, inputmode: 'decimal', value: !out && need ? toInput(Math.min(need, left)) : '', 'aria-label': (out ? 'Amount to take out of ' : 'Amount to set aside for ') + g.name });
          li.appendChild(h('div', { 'class': 'pay-form' }, [labeled('goal-add-' + g.id, out ? 'Take out' : 'Set aside', amt), h('button', { 'class': 'btn', type: 'button', text: out ? 'Take out' : 'Add', onclick: function () {
            var n = toCents(amt.value.replace(/[$,]/g, ''));
            if (!isFinite(n) || n <= 0) return showError(new Error('Type an amount.'));
            if (out && n > g.saved) return showError(new Error('There\u2019s only ' + money(g.saved) + ' in it.'));
            GOAL_ADD = null; moveGoal(g, out ? -n : n);
          } })]));
        }
        ul.appendChild(li);
      });
      if (!S.goals.length) ul.appendChild(emptyNote('li', 'Save toward something, like tires, Christmas or a trip, and see how close you are.', 'Add a goal', 'goals'));
      c.appendChild(ul);
      goalPlaces().slice(1).forEach(function (p) {   // what's in buckets, against what each account has
        var sum = S.goals.reduce(function (n, g) { return n + (g.account_id === p[0] ? g.saved : 0); }, 0), a = S.acctMap[p[0]];
        var has = a.kind === 'checking' ? (S.forecast ? S.forecast.now : null) : a.balance;
        if (!sum) return;
        c.appendChild(h('p', { 'class': 'hint money goal-acct' + (has !== null && sum > has ? ' neg' : ''), text: a.name + ': ' + money(sum) + ' in buckets' +
          (has === null ? '.' : sum > has ? ', ' + money(sum - has) + ' more than what\u2019s in it.' : ', ' + money(has - sum) + ' not set aside.') }));
      });
      if (perMonth) c.appendChild(h('p', { 'class': 'goal-total money' }, ['Your goals need about ' + money(perMonth) + ' a month. Your savings plan is ' + money(S.settings.plan) + ' a month' +
        (perMonth > S.settings.plan ? ', so you’re ' + money(perMonth - S.settings.plan) + ' short.' : '.')]));
    }
    box.appendChild(c);
  }

  function openBuckets() {
    var go = function () { if (!S.goals.length) EDITING.goals = true; drawGoals(); selectTab(tabs.indexOf($('tab-goals')), false); window.scrollTo(0, 0); };
    if (toolOn('goals')) return go();
    var on = TOOL_NAMES.map(function (x) { return x[0]; }).filter(function (k) { return k === 'goals' || toolOn(k); });
    savePrefs({ tools: on }, null).then(function () { applyTools(); go(); }).catch(showError);
  }
  function goalBtn(g, out, form) {
    var open = form && form.out === out;
    return h('button', { 'class': 'btn ghost small', type: 'button', text: open ? 'Cancel' : out ? 'Take out' : 'Add money', 'aria-label': (open ? 'Cancel ' : out ? 'Take money out of ' : 'Add money to ') + g.name,
      onclick: function () { GOAL_ADD = open ? null : { id: g.id, out: out }; drawGoals(); var f = $('goal-add-' + g.id); if (f) f.focus(); } });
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
      c.appendChild(emptyNote('div', 'Add a loan or a card balance you’re paying down to see when each one is paid off.', 'Add a debt', 'debts'));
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
    var nw = S.networth, net = nw.assets - nw.debts;
    var top = card('card-net', 'Net worth');
    top.appendChild(h('p', { 'class': 'net-big money' + (net < 0 ? ' neg' : ''), text: money(net) }));
    top.appendChild(h('p', { 'class': 'hint', text: 'What you own minus what you owe. It’s saved once a month so you can watch it change.' }));
    var cardsOwed = (S.overview.cards || []).reduce(function (a, c) { return a + Math.max(0, c.owed); }, 0);
    var own = savingsAccounts().map(function (a) { return [a.name, money(a.balance)]; });
    if (S.forecast) own.push(['Checking', money(S.forecast.now)]);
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
      c.appendChild(emptyNote('div', 'Add a TSP, 401(k) or IRA to see what it could grow to. Balances are typed in and never fetched from anywhere.', 'Add an account', 'retire'));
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

