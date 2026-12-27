  /* ---------- hero + chart ---------- */
  /* One balance card. The ring is the month's budget. The number is what's safe to spend until the
     next payday; in another month, or before checking is typed in, it's what's left in the month. */
  function renderHero(t) {
    var v = S.safe, name = monthName(month), left = v ? v.amount : t.left, over = left < 0;
    $('heroLabel').textContent = v ? 'Safe to spend until ' + safeWhen(v) : (over ? 'Over budget in ' : 'Left to spend in ') + name;   // said in words, not only in red
    var big = $('heroLeft');
    if (v && over) { big.setAttribute('data-cents', left); big.textContent = money(-left) + ' over'; } else countTo(big, left);
    big.className = 'safe-number num' + (over ? ' neg' : '');
    var sub, pace = '', diff = t.expected - t.spent, daysLeft = t.days_in_month - t.day + 1;
    if (t.day === 0) sub = name + ' hasn\u2019t started yet.';
    else if (S.month < S.today.slice(0, 7)) sub = 'Spent ' + money(t.spent) + ' of ' + money(t.budget) + '.';
    else {
      pace = !t.spent ? 'Nothing spent yet' : diff >= 0 ? 'On track, ' + money(diff) + ' under an even pace' : money(-diff) + ' ahead of an even pace';   // pace: an even share of the budget for each day so far
      if (v) sub = safeSub(v);
      else if (left > 0) sub = 'About ' + money(left / daysLeft) + ' a day for ' + daysLeft + (daysLeft === 1 ? ' day' : ' days');
      else { sub = pace; pace = ''; }
    }
    $('heroSub').textContent = sub;
    $('heroPace').textContent = pace; $('heroPace').hidden = !pace;
    // when payday comes before the month ends (or checking is the tighter limit), the month's own number is different: say it
    var month2 = !v || v.amount === t.left ? '' : t.left < 0 ? money(-t.left) + ' over for ' + name : money(t.left) + ' left for ' + name;
    $('heroMonth').textContent = month2; $('heroMonth').hidden = !month2;
    // the ring: how much of the budget is spent
    var pct = t.budget > 0 ? t.spent / t.budget : (t.spent > 0 ? 1 : 0), C = 2 * Math.PI * 40;
    var fg = $('heroRingFg'), first = !fg.hasAttribute('stroke-dasharray');
    $('heroRing').setAttribute('class', 'hero-ring ' + (pct > 1 ? 'over' : pct >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok'));
    var dash = (C * Math.min(1, pct)).toFixed(1) + ' ' + C.toFixed(1);
    var still = calm && calm.matches || document.documentElement.getAttribute('data-motion') === 'reduce';
    fg.setAttribute('stroke-dasharray', dash);
    if (first && !still && fg.animate) {
      // first open, read like a clock with 0 at 12: a short snake runs once round 1, 2, 3 ... 12,
      // then a second one grows from 12 to the amount spent
      var L = C / 6, c = C.toFixed(1);
      fg.animate([
        { strokeDasharray: L + ' ' + c, strokeDashoffset: L, easing: 'ease-in-out' },
        { strokeDasharray: L + ' ' + c, strokeDashoffset: -C, offset: .55 },
        { strokeDasharray: '0 ' + c, strokeDashoffset: 0, offset: .55, easing: 'cubic-bezier(.22,1,.36,1)' },
        { strokeDasharray: dash, strokeDashoffset: 0 }
      ], 1400);
    }
    $('heroRing').setAttribute('aria-label', Math.round(pct * 100) + ' percent of the budget spent');
    drawRingParts(t, first && !still);
    renderSafe(t);
    sizeCharts(); drawChart(t); drawFlowChart(t); drawCatChart(t);
    var cur = slideList()[SLIDE.i]; if (cur && cur.querySelector('#histChart')) drawHistChart();   // fresh numbers if it's on screen
  }
  function safeWhen(v) { return v.payday ? shortDate(v.until) : 'the end of ' + monthName(v.until.slice(0, 7)); }
  function safeSub(v) {
    var then = v.payday ? 'payday' : 'then';
    if (v.amount < 0) return v.limit === 'budget' ? 'Over the budget for the month.' : 'More is going out of checking than it has before ' + then + '.';
    return !v.amount ? 'Nothing to spare before ' + then : v.days > 1 ? 'About ' + money(v.per_day) + ' a day for ' + v.days + ' days' : 'For today';
  }
  /* Tapping the card shows the lines behind its number. The server works out Safe to spend from the
     checking forecast and the budget; without it, the lines are the month's budget less what's spent. */
  var SAFE_OPEN = false;
  function renderSafe(t) {
    var v = S.safe, btn = $('safeBtn'), list = $('safeLines');
    btn.setAttribute('aria-expanded', SAFE_OPEN ? 'true' : 'false');
    list.hidden = !SAFE_OPEN;
    clear(list);
    if (!SAFE_OPEN) return;
    var dl = h('dl', { 'class': 'ledger safe-ledger' });
    function row(name, amt, cls) { dl.appendChild(h('div', { 'class': cls || '' }, [h('dt', { text: name }), h('dd', { 'class': 'num money' + (cls && amt < 0 ? ' neg' : ''), text: (amt < 0 ? '\u2212' : '') + money(Math.abs(amt)) })])); }
    if (!v) {
      row('Budget for ' + monthName(month), t.budget); row('Spent', -t.spent); row('Left to spend', t.left, 'strong');
      list.appendChild(dl);
      return;
    }
    v.lines.forEach(function (x) {
      var name = x.kind === 'save' ? 'Planned savings this pay period' : x.kind === 'card' ? x.name + ', spent this month' : x.kind === 'bucket' ? 'Set aside for ' + x.name : x.name;
      row(x.date ? name + ' \u00b7 ' + shortDate(x.date) : name, x.amount);
    });
    row('Checking can spend', v.cash, 'strong');
    if (v.budget !== t.left) row('Left in the ' + monthName(month) + ' budget', t.left);
    if (v.budget != null) row('Budget left until ' + safeWhen(v), v.budget, 'strong');
    row('Safe to spend', v.amount, 'strong');
    list.appendChild(dl);
    list.appendChild(h('p', { 'class': 'hint', text: (v.budget == null ? '' : (v.limit === 'budget' ? 'The budget sets this number: it has less left for these days than checking does. ' : 'Checking sets this number: it has less than the budget has left for these days. '))
      + 'This month\u2019s card spending is counted as paid from checking. Purchases that don\u2019t count, like ones savings covers, are left out.' }));
  }
  // Charts are drawn at the width they show at, so text is always its real size.
  function chartSize(svgEl) {
    var w = Math.round((svgEl.closest('.slides') || svgEl.parentNode).clientWidth || 0) || 640, h = w < 420 ? 160 : 210, box = svgEl.parentNode;
    if (box.id === 'ovPaceBox') h = Math.max(h, box.clientHeight || 0);   // on the Overview it fills its card
    svgEl.setAttribute('viewBox', '0 0 ' + w + ' ' + h); return [w, h];
  }
  // The slides share one row, so the tallest sets the height for all. Every chart gets its size up
  // front, even one that isn't drawn until it's shown, or its placeholder size leaves a gap under the rest.
  function sizeCharts() { [].forEach.call($('heroSlides').querySelectorAll('svg'), chartSize); }
  function narrow() { return (($('heroSlides') || {}).clientWidth || 640) < 420; }
  function drawChart(t) {
    drawPace($('paceChart'), t);
    $('chartCap').textContent = PACE_CAP;
  }
  var PACE_CAP = 'The solid line is what you have spent. The dashed line is an even pace toward your budget.';
  function drawPace(svgEl, t) {   // on Reports, and on the Overview when there's room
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
    var late = DAY > DIM / 2;   // the label sits away from where the line is now
    svgEl.appendChild(s('text', { x: late ? L : W - R, y: y(t.budget) - 6, 'text-anchor': late ? 'start' : 'end', 'class': 'ch-txt money' }, 'Budget ' + money(t.budget)));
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
    (W < 420 ? [1, 15, DIM] : [1, 8, 15, 22, DIM]).forEach(function (d) {
      svgEl.appendChild(s('text', { x: x(d), y: H - 8, 'text-anchor': d === 1 ? 'start' : (d === DIM ? 'end' : 'middle'), 'class': 'ch-txt' }, short + ' ' + d));
    });
    svgEl.setAttribute('aria-label', 'Spending so far this month is ' + money(t.spent) + ', against an even pace of ' + money(t.expected) + '.');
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
    var pay = t.take_home > 0 ? t.take_home + (t.income_coming || 0) : expected, guessed = !(t.take_home > 0);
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
      ins = [{ name: guessed ? 'Expected pay' : t.income_coming ? 'Pay, with what’s coming' : 'Pay', v: pay, c: '--fl-pay' }];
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
        // one line: the amount right after its name, or at the edge on a phone, where the names line up under each other
        var room = Math.floor((W - lx - 46) / 7.4), label = o.name.length > room ? o.name.slice(0, Math.max(4, room - 1)).trim() + '\u2026' : o.name;
        var line = svgEl.appendChild(s('text', { x: lx, y: (cy + 4).toFixed(1), 'class': 'ch-name' }, label));
        if (thin) svgEl.appendChild(s('text', { x: W, y: (cy + 4).toFixed(1), 'text-anchor': 'end', 'class': 'ch-txt' }, shortMoney(o.v)));
        else line.appendChild(s('tspan', { dx: 10, 'class': 'ch-txt ch-amt' }, money(o.v) + pct));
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
    var mx = Math.max.apply(null, rows.map(function (b) { return b.spent; }).concat([1]));   // only for categories without a limit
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
      svgEl.appendChild(s('rect', { x: barX, y: barY, width: barW.toFixed(1), height: 14, rx: 7, 'class': 'ch-track' }));
      svgEl.appendChild(s('rect', { x: barX, y: barY, width: Math.max(4, Math.min(1, b.spent / (lim || mx)) * barW).toFixed(1), height: 14, rx: 7, 'class': over ? 'ch-bar over' : 'ch-bar', fill: over ? null : 'var(' + catVar(b.id) + ')' }));
      said.push(c.name + ' ' + amt);
    });
    svgEl.setAttribute('aria-label', 'Top spending this month: ' + said.join(', ') + '.');
    $('catCap').textContent = 'Your biggest categories this month. Each bar fills as you use that category\u2019s limit.';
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
      // from the keyboard, the next chart shows at once: no slide to wait for
      if (e.key === 'ArrowRight') { e.preventDefault(); showSlide(SLIDE.i + 1, false); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); showSlide(SLIDE.i - 1, false); }
    });
    // redraw the charts whenever their width changes
    var lastW = 0;
    if (window.ResizeObserver) new ResizeObserver(function () {
      var w = box.clientWidth; if (!w || w === lastW || !S) return; lastW = w;
      sizeCharts(); drawChart(S.overview); drawFlowChart(S.overview); drawCatChart(S.overview); if (HERO_HIST && HERO_HIST.month === month) drawHistChart();
    }).observe(box);
    markSlide(); slideTick();
  }

