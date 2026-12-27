  /* ---------- bill calendar: the month at a glance ---------- */
  var CAL_DAY = null;   // the day picked, as a date
  function calendarItems() {
    var t = S.overview, status = byId(t.bills), items = [], where = function (id) { return (S.acctMap[id] || {}).name || ''; };
    var got = {}, days = {}; (t.logged || []).forEach(function (r) { got[(r.payday || r.date) + '|' + r.source] = r.amount; });
    S.paydays.forEach(function (p) {
      var k = p.date + '|' + p.name, done = k in got; days[k] = true;
      items.push({ date: p.date, name: p.name, kind: 'pay', amount: done ? got[k] : p.amount, note: done ? 'Payday · Added' : 'Payday' });
    });
    // money in that isn't one of those paydays: side work, a payback, a check that came early
    (t.received || []).forEach(function (r) {
      if (!days[r.payday + '|' + r.source]) items.push({ date: r.date, name: r.source || 'Income', kind: 'pay', amount: r.amount, note: 'Money in' });
    });
    S.bills.forEach(function (b) {
      var st = status[b.id]; if (!st) return;
      items.push({ date: S.month + '-' + pad(st.due), name: b.name, kind: 'bill', amount: -b.amount, done: st.paid, note: (st.paid ? 'Bill · Paid · ' : 'Bill · ') + where(b.account_id) });
    });
    S.subscriptions.forEach(function (x) {
      x.month_dates.forEach(function (d) { items.push({ date: d, name: x.name, kind: 'sub', amount: -x.amount, done: d < S.today, note: 'Subscription · ' + where(x.account_id) }); });
    });
    return items.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : b.amount - a.amount; });
  }
  function showCalendar() {
    CAL_DAY = null; DIRTY['view-bills'] = true;
    selectTab(tabNamed('tab-bills'), false);
    var head = $('h-calendar'); head.setAttribute('tabindex', '-1'); head.focus({ preventScroll: true });
    $('billCalendar').scrollIntoView({ block: 'start' });
  }
  function renderCalendar() {
    var box = $('billCalendar'); clear(box);
    var items = calendarItems(), days = {}, first = new Date(S.month + '-01T12:00:00');
    items.forEach(function (x) { (days[x.date] = days[x.date] || []).push(x); });
    if (!CAL_DAY || CAL_DAY.slice(0, 7) !== S.month) CAL_DAY = days[S.today] ? S.today : null;
    box.appendChild(h('h2', { id: 'h-calendar', text: 'Calendar' }));
    if (!items.length) { box.appendChild(h('p', { 'class': 'lede', text: 'Bills, subscriptions and paydays show here once you add them.' })); return; }
    box.appendChild(h('p', { 'class': 'cal-key' }, [['pay', 'Pay'], ['bill', 'Bill'], ['sub', 'Subscription']].map(function (k) {
      return h('span', {}, [h('i', { 'class': 'cal-dot cal-' + k[0], 'aria-hidden': 'true' }), k[1]]); })));
    var names = [0, 1, 2, 3, 4, 5, 6].map(function (n) { return new Date(2023, 0, 1 + n); });   // Jan 1, 2023 was a Sunday
    var body = h('tbody'), row = null, last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate(), lead = first.getDay();
    for (var n = 1 - lead; n <= last || (n + lead - 1) % 7; n++) {
      if ((n + lead - 1) % 7 === 0) row = body.appendChild(h('tr'));
      row.appendChild(n < 1 || n > last ? h('td', { 'class': 'cal-off' }) : calendarCell(S.month + '-' + pad(n), n, days));
    }
    box.appendChild(h('table', { 'class': 'cal num', 'aria-label': first.toLocaleDateString(undefined, { month: 'long', year: 'numeric' }) }, [
      h('thead', {}, [h('tr', {}, names.map(function (d) {
        return h('th', { scope: 'col' }, [h('span', { 'aria-hidden': 'true', text: d.toLocaleDateString(undefined, { weekday: 'short' }) }), h('span', { 'class': 'sr-only', text: d.toLocaleDateString(undefined, { weekday: 'long' }) })]); }))]), body]));
    box.appendChild(h('div', { id: 'calDay', 'aria-live': 'polite' }));
    showCalendarDay(days);
  }
  function calendarCell(date, n, days) {
    var list = days[date] || [], said = shortDate(date) + (date === S.today ? ', today' : '') + ': '
      + (list.length ? list.map(function (x) { return x.name + ' ' + money(Math.abs(x.amount)) + (x.kind === 'pay' ? ' in' : ''); }).join(', ') : 'nothing due');
    return h('td', {}, [h('button', { 'class': 'cal-btn' + (date === S.today ? ' is-today' : ''), type: 'button', 'data-day': date, 'aria-pressed': 'false', 'aria-label': said,
      onclick: function () { CAL_DAY = CAL_DAY === date ? null : date; showCalendarDay(days); } }, [
      h('span', { 'class': 'cal-num', text: String(n) }),
      h('span', { 'class': 'cal-marks' }, list.slice(0, 3).map(function (x) {
        return h('span', { 'class': 'cal-mark cal-' + x.kind + (x.done ? ' is-done' : '') }, [h('span', { 'class': 'cal-name', text: x.name })]);
      }).concat(list.length > 3 ? [h('span', { 'class': 'cal-more', text: '+' + (list.length - 3) })] : []))])]);
  }
  // The picked day's list under the calendar. With no day picked, the whole month's money in and out.
  function showCalendarDay(days) {
    var box = $('calDay'), list = CAL_DAY ? days[CAL_DAY] || [] : [];
    clear(box);
    document.querySelectorAll('.cal-btn').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-day') === CAL_DAY)); });
    if (!CAL_DAY) {
      var all = [].concat.apply([], Object.keys(days).map(function (d) { return days[d]; })), sum = function (pay) {
        return all.reduce(function (a, x) { return (x.kind === 'pay') === pay ? a + Math.abs(x.amount) : a; }, 0); };
      box.appendChild(viewList([['Pay this month', money(sum(true))], ['Bills and subscriptions', money(sum(false))]]));
      return;
    }
    box.appendChild(h('h3', { 'class': 'feed-h', text: new Date(CAL_DAY + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' }) }));
    if (!list.length) { box.appendChild(h('p', { 'class': 'hint', text: 'Nothing due and no payday.' })); return; }
    box.appendChild(h('ul', { 'class': 'billlist num' }, list.map(function (x) {
      return h('li', { 'class': 'bill found' + (x.done ? ' is-paid' : '') }, [h('div', { 'class': 'bill-main' }, [h('span', { 'class': 'bill-name', text: x.name }), h('span', { 'class': 'bill-sub', text: x.note })]),
        h('span', { 'class': 'bill-amt money' + (x.amount > 0 ? ' pos' : ''), text: (x.amount > 0 ? '+' : '') + money(x.amount) })]);
    })));
  }

