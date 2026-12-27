  /* ---------- overview ---------- */
  // go: what tapping the row does. The name becomes a real button that covers the whole row,
  // so a tap anywhere opens it and a screen reader hears one button, not a clickable box.
  function meterRow(cls, name, amt, pct, aria, foot, color, parts, go) {
    var fill = h('span');
    fill.style.width = Math.max(0, Math.min(100, pct * 100)) + '%';
    if (parts) fill = parts.map(function (p) {   // a bar in pieces, one per category in its color
      var s = h('span'); s.style.width = p[0] * 100 + '%'; s.style.background = 'var(' + p[1] + ')'; return s;
    });
    var dot = color ? h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' }) : null;
    if (dot) dot.style.background = 'var(' + color + ')';
    var label = go ? h('button', { 'class': 'cat-go', type: 'button', onclick: go }, [dot, name, h('span', { 'class': 'sr-only', text: ' purchases' })]) : [dot, name];
    var chev = null;
    if (go) { chev = s('svg', { viewBox: '0 0 24 24', 'class': 'cat-chev', 'aria-hidden': 'true' }); chev.appendChild(s('path', { d: 'm9 6 6 6-6 6' })); }
    return h('div', { 'class': 'cat ' + cls + (go ? ' go' : '') }, [
      h('div', { 'class': 'cat-head' }, [h('span', { 'class': 'cat-name', title: name }, go ? [label] : label), h('span', { 'class': 'cat-amt num', text: amt })]),
      h('div', { 'class': 'meter' + (parts ? ' parts' : ''), role: 'img', 'aria-label': aria }, parts ? fill : [fill]),
      go ? h('div', { 'class': 'cat-foot num with-chev' }, [h('span', { text: foot }), chev]) : h('div', { 'class': 'cat-foot num', text: foot })
    ]);
  }
  /* Coming up: the next 30 days of paydays, bills and subscriptions, and checking along the way. */
  function renderComingUp() {
    var box = $('comingUp'); clear(box);
    var fc = S.forecast, st = S.settings;
    box.appendChild(h('div', { 'class': 'card-head' }, [h('h2', { id: 'h-coming', text: 'Coming up' }),
      fc ? h('button', { 'class': 'btn ghost small', type: 'button', text: 'Update balances', onclick: openCheckin }) : null]));   // the same form as everywhere else
    if (!fc) {
      var inp = h('input', { 'class': 'cell', type: 'text', id: 'chk-now', inputmode: 'decimal', value: st.checking_now !== null && st.checking_now !== undefined ? toInput(st.checking_now) : '' });
      box.appendChild(h('p', { 'class': 'lede', text: 'Add your checking balance to see the next 30 days of paydays, bills and subscriptions.' }));
      box.appendChild(h('div', { 'class': 'inline-form' }, [labeled('chk-now', 'Checking right now', inp), h('div', {}, [h('button', { 'class': 'btn', type: 'button', text: 'Save', onclick: function () {
        var n = toCents(inp.value.replace(/[$,]/g, ''));
        if (!isFinite(n)) return showError(new Error('Type your checking balance.'));
        api('PUT', '/api/plan-prefs', { checking_now: n, debt_extra: st.debt_extra || 0 }).then(load).catch(showError);
      } })])]));
      if (!S.incomes.length) box.appendChild(h('p', { 'class': 'hint', text: 'Add your pay in Setup → Income so paydays show up here.' }));
      return;
    }
    var low = fc.lowest, bp = fc.before_payday;
    var rows = [['Checking now', money(fc.now)]];   // the typed balance, plus pay and less spending and bills since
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

  /* Paying a card: one amount from one account (the full balance filled in, change it if you paid part),
     or split across several (checking and savings, say).
     Each part is saved as its own payment, so a part from savings comes out of that balance. */
  function cardPayForm(o) {
    var sources = S.accounts.filter(function (a) { return a.kind !== 'credit'; });
    var choices = sources.map(function (a) { return [a.id, a.name]; });
    var first = (sources.filter(function (a) { return a.kind === 'checking'; })[0] || sources[0] || {}).id;
    var split = PAYING.mode === 'split', n = 0;
    var rows = h('div', { 'class': 'pay-rows' });
    var left = h('p', { 'class': 'hint money pay-left' });
    function update() {
      if (!split) return;
      var sum = 0; rows.querySelectorAll('.pay-amt').forEach(function (i) { var c = inputCents(i); if (c > 0) sum += c; });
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
    setTimeout(function () { firstAmt.focus(); firstAmt.select(); }, 0);   // type over the full balance if you paid part
    return h('div', { 'class': 'card-pay' }, [rows,
      split ? h('div', { 'class': 'pay-more' }, [left, h('button', { 'class': 'linkbtn small', type: 'button', text: '+ Another account', onclick: function () { addRow(0).focus(); } })])
        : h('p', { 'class': 'hint', text: 'The whole balance is filled in. If you paid part of it, type what you paid.' }),
      h('div', { 'class': 'pay-end' }, [labeled('pay-date-' + o.account_id, 'Date', day),
        h('button', { 'class': 'btn', type: 'button', text: 'Save payment', onclick: function () {
          var parts = [], bad = false;
          rows.querySelectorAll('.pay-part').forEach(function (r) {
            var c = inputCents(r.querySelector('.pay-amt'));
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
          }).catch(refused);
        } })])
    ]);
  }

  /* Cards to pay off: a running balance per card, and a Paid button to record a payment. */
  var PAYING = null, CARD_OPEN = {};
  function renderCards(t) {
    var bar = $('cardsBar'); clear(bar);
    var list = $('cardsList'); clear(list);
    var cards = t.cards || [], total = cards.reduce(function (a, c) { return a + Math.max(0, c.owed); }, 0), colors = cardColors(S.accounts);
    // the bar is all your card limits, so it fills as you use them (only cards without limits fall back to a full bar)
    var room = Math.max(total, cards.reduce(function (a, c) { return a + ((S.acctMap[c.account_id] || {}).credit_limit || 0); }, 0));
    cards.forEach(function (o, idx) {
      var color = colors[o.account_id];
      if (total > 0 && o.owed > 0) { var seg = h('span'); seg.style.width = (o.owed / room * 100) + '%'; seg.style.background = color; bar.appendChild(seg); }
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
        h('button', { 'class': 'btn', type: 'button', text: 'Enter amount', onclick: function () { PAYING.mode = 'full'; renderCards(t); } }),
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
    bar.setAttribute('aria-label', 'Card balances total ' + money(total) + (room > total ? ' of ' + money(room) + ' in card limits' : ''));
  }

  function renderOverview(t) {
    var box = $('catList'), allSpent = 0, allLimit = 0, parts = []; clear(box); clear($('catTotal'));
    t.by_category.forEach(function (bc) {
      var c = S.catMap[bc.id], limit = c.monthly_limit, spent = bc.spent;
      var pct = limit > 0 ? spent / limit : (spent > 0 ? 2 : 0);
      var cls = pct > 1 ? 'over' : (pct >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok');
      var roll = (t.rollover || {})[bc.id] || 0;
      limit += roll;   // rollover adds last month's leftover (or takes last month's overspending)
      pct = limit > 0 ? spent / limit : (spent > 0 ? 2 : 0);
      cls = pct > 1 ? 'over' : (pct >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok');
      var left = limit - spent;
      allSpent += spent; allLimit += limit; if (spent > 0) parts.push([spent, catVar(c.id)]);
      var foot = (left >= 0 ? money(left) + ' left' : money(-left) + ' over the limit') +
        (roll ? ' \u00b7 ' + (roll > 0 ? 'includes ' + money(roll) + ' rolled over' : money(-roll) + ' overspent last month taken off') : '');
      box.appendChild(meterRow(cls, c.name, money(spent) + ' of ' + money(limit), pct,
        Math.round(pct * 100) + ' percent of the ' + c.name + ' limit used', foot, catVar(c.id), null, function () { showCatPurchases(c.id); }));
    });
    if (!t.by_category.length) box.appendChild(h('p', { 'class': 'lede', text: 'Add categories in Setup.' }));
    if (t.by_category.length > 1 || (t.by_category.length && t.unsorted_count)) {   // everything spent this month, first in the list
      // purchases with no category count too, so this always agrees with Left to spend and Safe to spend
      var loose = t.unsorted_amount;
      allSpent += loose; if (loose > 0) parts.push([loose, '--muted']);
      var tp = allLimit > 0 ? allSpent / allLimit : (allSpent > 0 ? 2 : 0), tl = allLimit - allSpent;
      var whole = Math.max(allLimit, allSpent);   // over budget: the pieces fill the bar
      parts.forEach(function (p) { p[0] = whole > 0 ? p[0] / whole : 0; });
      $('catTotal').appendChild(meterRow(tp > 1 ? 'over' : tp >= (S.settings.warn_at || 85) / 100 ? 'near' : 'ok', 'Total budget', money(allSpent) + ' of ' + money(allLimit), tp,
        Math.round(tp * 100) + ' percent of the total budget used', (tl >= 0 ? money(tl) + ' left' : money(-tl) + ' over the budget') + (loose ? ' \u00b7 includes ' + money(loose) + ' with no category' : ''), null, parts)).classList.add('cat-total');
    }

    renderAttention(t);
    renderFeed(t);
    renderCards(t);
    renderSavings(t);
    renderOverviewExtras(t);
    if (!ovShown) { ovShown = true; var open = document.querySelector('#view-overview .ov-pane:not([hidden])'); if (open) staggerIn(open); }   // first load comes in too
  }
  var ovShown = false;
  /* Coming up: paydays, bills and subscriptions for the next 30 days, in date order. */
  function renderFeed(t) {
    var box = $('feed'); clear(box);
    if (month !== S.today.slice(0, 7)) return;
    var today = new Date(S.today + 'T12:00:00'), end = new Date(today.getTime() + 30 * 864e5), items = [], status = byId(t.bills);
    function iso(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function acct(id) { return (S.acctMap[id] || {}).name || ''; }
    var got = (t.logged || t.received || []).map(function (r) { return (r.payday || r.date) + '|' + r.source; });   // paychecks already logged aren't coming up, early ones too
    // the next 30 days of pay from the server, so next month's first payday shows too
    (S.pay_soon || S.paydays || []).forEach(function (p) { if (p.date >= S.today && p.date <= iso(end) && got.indexOf(p.date + '|' + p.name) < 0) items.push({ date: p.date, name: p.name, kind: 'Pay', amount: p.amount, cls: 'f-pay' }); });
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
    // everything from earlier this month, the most recent first: bills paid, pay that came in and
    // subscriptions already charged, so the whole month shows at a glance
    var paid = S.bills.filter(function (b) { return status[b.id] && status[b.id].paid; }).map(function (b) {
      return { date: S.today.slice(0, 8) + pad(status[b.id].due), name: b.name, kind: 'Paid', where: acct(b.account_id), amount: -b.amount, cls: 'f-paid' };
    });
    (t.received || []).forEach(function (r) { if (r.date <= S.today) paid.push({ date: r.date, name: r.source || 'Income', kind: 'Pay', amount: r.amount, cls: 'f-pay' }); });
    S.subscriptions.forEach(function (x) { (x.charged || []).forEach(function (d) { paid.push({ date: d, name: x.name, kind: 'Subscription', where: acct(x.account_id), amount: -x.amount, cls: 'f-sub' }); }); });
    paid.sort(function (a, b) { return a.date < b.date ? 1 : a.date > b.date ? -1 : b.amount - a.amount; });
    if (!items.length && !paid.length) return;
    var week = iso(new Date(today.getTime() + 7 * 864e5)), groups = [['This week', items.filter(function (x) { return x.date <= week; })], ['Later', items.filter(function (x) { return x.date > week; })], ['Earlier this month', paid]];
    groups.forEach(function (g) {
      if (!g[1].length) return;
      var past = g[0] === 'Earlier this month';
      box.appendChild(h('h3', { 'class': 'feed-h' + (past ? ' feed-h-past' : ''), text: g[0] }));
      var ul = h('ul', { 'class': past ? 'feed feed-past' : 'feed' });
      (past ? g[1] : g[1].slice(0, 8)).forEach(function (x) {   // the whole month so far
        var d = new Date(x.date + 'T12:00:00');
        ul.appendChild(h('li', { 'class': 'feed-row' + (x.cls === 'f-paid' ? ' is-paid' : '') }, [
          h('span', { 'class': 'feed-date', 'aria-hidden': 'true' }, [h('span', { 'class': 'feed-dow', text: d.toLocaleDateString(undefined, { weekday: 'short' }) }), h('span', { 'class': 'feed-day', text: String(d.getDate()) })]),
          h('span', { 'class': 'feed-main' }, [h('span', { 'class': 'feed-name', text: x.name }), h('span', { 'class': 'feed-sub ' + x.cls, text: x.kind + (x.where ? ' \u00b7 ' + x.where : '') + ' \u00b7 ' + shortDate(x.date) })]),
          h('span', { 'class': 'feed-amt money' + (x.amount > 0 ? ' pos' : ''), text: (x.amount > 0 ? '+' : '\u2212') + money(Math.abs(x.amount)) })]));
      });
      box.appendChild(ul);
      // beside other cards the list stops at 5 (see .feed-past), or it leaves a hole next to it late in the month
      if (past && g[1].length > 5) box.appendChild(h('div', { 'class': 'show-all feed-more' }, [h('button', { 'class': 'linkbtn small', type: 'button', text: 'See all ' + g[1].length + ' on the calendar', onclick: showCalendar })]));
    });
  }
  /* The Overview pills: one list at a time, remembered for this visit. */
  var OV_PANES = ['spending', 'coming', 'cards', 'savings'];
  function showPane(k, focus) {
    OV_PANES.forEach(function (x) {
      var on = x === k, b = $('ovp-' + x);
      b.setAttribute('aria-selected', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1;
      $('ov-' + x).hidden = !on;
      $('ov-' + x).classList.toggle('no-anim', on && !!focus);   // arrow keys: show it at once
    });
    if (focus) $('ovp-' + k).focus();
    else staggerIn($('ov-' + k));
    try { sessionStorage.setItem('budget.ovPane', k); } catch (e) { /* storage blocked */ }
  }
  /* A list's rows come in one after another. Only when a list is switched to, not on every
     refresh after a save, which would make the whole screen twitch. */
  function staggerIn(pane) {
    [].forEach.call(pane.querySelectorAll('.feed, #catTotal, #catList, #cardsList, #goals'), function (list) {
      [].forEach.call(list.children, function (row, i) { row.style.setProperty('--i', i); });
      list.classList.remove('stagger'); void list.offsetWidth; list.classList.add('stagger');
      setTimeout(function () { list.classList.remove('stagger'); }, 600);
    });
    // meters fill up from empty
    [].forEach.call(pane.querySelectorAll('.meter>span'), function (s) { s.style.transition = 'none'; s.style.transform = 'scaleX(0)'; void s.offsetWidth; s.style.transition = s.style.transform = ''; });   // grow with transform, not width, so it stays smooth on slow phones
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
    showPane(OV_PANES.indexOf(kept) >= 0 ? kept : 'spending', false);
  }
  // The month's math. Lives on Reports, where the numbers are.
  function renderLedger(t) {
    var dl = $('ledger'); clear(dl);
    function row(label, value, cls, strong) {
      dl.appendChild(h('div', { 'class': strong ? 'strong' : '' }, [h('dt', { text: label }), h('dd', { 'class': cls || '', text: value })]));
    }
    // Pay you've logged, or what the pay schedule expects this month when nothing is logged yet
    var expected = (S.paydays || []).reduce(function (a, p) { return a + p.amount; }, 0);
    var pay = t.take_home > 0 ? t.take_home : expected;
    row(t.take_home > 0 ? 'Take-home pay so far' : 'Take-home pay expected', t.take_home > 0 ? money(t.take_home) + (t.income_logged ? ' (' + money(t.income_logged) + ' logged)' : '')
      : expected ? money(expected) + ' (' + S.paydays.length + (S.paydays.length === 1 ? ' payday' : ' paydays') + ')' : 'Add your pay in Setup');
    if (t.take_home > 0 && t.income_coming) row('Paychecks still coming', money(t.income_coming));
    row('Fixed bills', money(t.bills_total) + ' (' + t.bills_paid_count + ' of ' + S.bills.length + ' paid)');
    row('Spending budget', money(t.budget));
    row('Savings plan', money(S.settings.plan));
    if (t.from_savings) row('Paid from savings', money(t.from_savings) + ' (not in the budget)');
    var over = t.left_over !== null ? t.left_over : pay ? pay - t.bills_total - t.budget - S.settings.plan : null;
    if (over === null) row('If you spend the whole budget', 'Add your pay in Setup', '', true);
    else row('If you spend the whole budget', money(over), over < 0 ? 'neg' : 'pos', true);
    row('Checking after paying cards', t.checking_after === null ? 'Add your balance in Setup' : money(t.checking_after),
      t.checking_after !== null && t.checking_after < 0 ? 'neg' : '', true);
  }

  /* Needs attention: the few things to do now, newest worry first. Each one goes where it's handled. */
  function tabNamed(id) { return tabs.indexOf($(id)); }
  // A category on the Overview opens Purchases with only that category's purchases for the month.
  // Back returns to the Overview; its chip above the list takes the filter off. A card or account picked
  // earlier comes off, so the list adds up to the number that was tapped.
  function showCatPurchases(id) {
    if (!PF_READ) pfLoad();
    PF.cats = [id]; PF.show = 'all'; PF.acct = 'all'; pfSave(); DIRTY['view-purchases'] = true;   // drawn again even if it was open before
    selectTab(tabNamed('tab-purchases'), false);
    window.scrollTo(0, 0);
    var top = document.querySelector('#purchBody .cat-banner');   // screen readers start at "Only Groceries & Food"
    if (top) { top.setAttribute('tabindex', '-1'); top.focus({ preventScroll: true }); }
  }
  function renderAttention(t) {
    var ul = $('attention'); clear(ul);
    var items = [], isNow = month === S.today.slice(0, 7);
    function add(kind, text, sub, go, btn) { items.push({ kind: kind, text: text, sub: sub, go: go, btn: btn }); }
    if (S.settings.onboarded === 2 && SESSION.user.role !== 'viewer')
      add('warn', 'Finish setting up', 'Pick up the setup guide where you left off', null, { label: 'Continue', act: showGuide });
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

  /* Moving money between checking and savings: saved as a payment into the account it went to,
     so checking and the savings balance both change. Undo takes it back. */
  var MOVING = false;
  function moveForm(chk, pots, t) {
    var ways = [];
    pots.forEach(function (a) { ways.push(['to:' + a.id, 'Checking to ' + a.name]); });
    pots.forEach(function (a) { ways.push(['from:' + a.id, a.name + ' to checking']); });
    var amt = h('input', { 'class': 'cell', type: 'text', id: 'move-amt', inputmode: 'decimal', placeholder: '0.00' });
    var way = selectInput('move-way', ways, ways[0][0], function () {}, 'Which way');
    var day = h('input', { type: 'date', id: 'move-date', value: S.today.slice(0, 7) === month ? S.today : month + '-01' });
    return h('div', { 'class': 'card-pay' }, [
      h('div', { 'class': 'pay-part' }, [labeled('move-amt', 'Amount', amt), labeled('move-way', 'From and to', way)]),
      h('div', { 'class': 'pay-end' }, [labeled('move-date', 'Date', day),
        h('button', { 'class': 'linkbtn small', type: 'button', text: 'Cancel', onclick: function () { MOVING = false; renderSavings(t); } }),
        h('button', { 'class': 'btn', type: 'button', text: 'Save move', onclick: function () {
          var c = inputCents(amt), w = way.value.split(':'), pot = S.acctMap[w[1]];
          if (!isFinite(c) || c <= 0 || !day.value) return showError(new Error('Type how much you moved and pick the date.'));
          var body = w[0] === 'to' ? { account_id: pot.id, from_id: null } : { account_id: chk.id, from_id: pot.id };
          MOVING = false;
          api('POST', '/api/payments', Object.assign(body, { date: day.value, amount: c, note: 'Moved' })).then(function (r) {
            return load().then(function () {
              toast('Moved ' + money(c) + (w[0] === 'to' ? ' to ' + pot.name : ' to checking'), 'Undo', function () {
                api('DELETE', '/api/payments/' + r.id).then(load).catch(showError);
              });
            });
          }).catch(refused);
        } })])]);
  }
  function renderSavings(t) {
    var g = $('goals'); clear(g);
    var pots = savingsAccounts(), plan = S.settings.plan || 0;
    if (plan || pots.length) g.appendChild(h('div', { 'class': 'save-sum' }, [
      h('div', {}, [h('span', { 'class': 'hint', text: 'Planned each month' }), h('strong', { 'class': 'money', text: money(plan) })]),
      h('div', {}, [h('span', { 'class': 'hint', text: 'Total savings' }), h('strong', { 'class': 'money', text: money(pots.reduce(function (n, a) { return n + a.balance; }, 0)) })])]));
    pots.slice(0, SHOW_ALL.savings ? pots.length : 4).forEach(function (a) {
      var pct = a.goal > 0 ? Math.max(0, Math.min(1, a.balance / a.goal)) : 0, under = a.balance < 0;   // overdrawn: an empty meter, and say by how much
      g.appendChild(meterRow(under ? 'over' : 'ok', a.name, money(a.balance) + (a.goal ? ' of ' + money(a.goal) : ''), pct,
        Math.round(pct * 100) + ' percent of the goal saved', under ? 'Overdrawn by ' + money(-a.balance)
          : a.goal ? (a.balance >= a.goal ? 'Goal reached' : money(a.goal - a.balance) + ' to go') : 'No goal set'));
    });
    if (pots.length > 4) g.appendChild(showAllRow('savings', pots.length, 'accounts', function () { renderSavings(t); }, 'div'));
    if (!pots.length) g.appendChild(h('p', { 'class': 'hint', text: 'No savings accounts yet. Add them in Setup → Savings.' }));
    var chk = S.accounts.filter(function (a) { return a.kind === 'checking'; })[0];
    if (pots.length && chk) g.appendChild(MOVING ? moveForm(chk, pots, t)
      : h('button', { 'class': 'btn ghost small mt-s', type: 'button', text: 'Move money', onclick: function () { MOVING = true; renderSavings(t); $('move-amt').focus(); } }));
    // money set aside for something, wherever it's kept; the first tap turns the Goals page on
    var inB = S.goals.reduce(function (n, x) { return n + x.saved; }, 0);
    g.appendChild(h('button', { 'class': 'btn ghost small mt-s', type: 'button', id: 'toBuckets', text: S.goals.length ? 'Buckets: ' + money(inB) + ' set aside' : 'Set money aside', onclick: openBuckets }));
    var split = (t.savings_split || []).map(function (x) { return money(x.amount) + ' to ' + ((S.acctMap[x.account_id] || {}).name || 'savings'); });
    // one account: "you could move $50 to Emergency". More: the total, then how it splits.
    $('goalNote').textContent = !t.savings_now || !split.length ? ''
      : split.length === 1 ? 'If the month ended today you could move ' + split[0] + '.'
      : 'If the month ended today you could move ' + money(t.savings_now) + ': ' + split.join(', then ') + '.';
  }

