  /* ---------- the add sheet (+ button) and a toast for what just happened ---------- */
  /* ---------- payday check-in ----------
     A payday that hasn't been logged shows in Coming up (Needs attention); Log it opens this sheet.
     Fixed pay is one tap; pay that changes asks what landed; hourly pay shows the hours estimate
     and lets you fix the hours right there. Setup opens the same sheet. */
  var PAY = { queue: [], mode: {} };
  function payKey(p) { return p.income_id + '|' + p.date; }
  function gotPay(p) {
    // matched on the payday a check was for, so one that came in early still counts
    if ((S.overview.logged || S.overview.received || []).some(function (r) { return r.source === p.name && (r.payday || r.date) === p.date; })) return true;
    var recent = p.date <= S.today && daysSince(p.date) <= 10;   // the server lists every unlogged payday of the last 10 days
    return recent && !(S.pay_due || []).some(function (x) { return payKey(x) === payKey(p); });
  }
  function daysSince(iso) { return Math.round((new Date(S.today + 'T12:00:00') - new Date(iso + 'T12:00:00')) / 864e5); }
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
      }).catch(function (e) {   // someone else in the house logged it first
        if (e.status !== 409) return showError(e);
        PAY.queue = PAY.queue.filter(function (x) { return x !== k; });
        load().then(function () { renderPaySheet(); toast(e.message); });
      });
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
    savingsHint(); catHint(); nextLabel(); fillTrips();
    if (!d.open) d.showModal();   // the amount field has autofocus, so the phone keyboard opens with it
    keyHints(d);   // now that it's open, its fields know which one comes last
  }
  function nextLabel() {
    var d = $('f-date').value;
    $('f-next-label').textContent = 'Count it in ' + (d ? monthName(shiftMonth(d.slice(0, 7), 1)) : 'next month') + '\u2019s budget instead';
  }
  function savingsAccounts() { return S.accounts.filter(function (a) { return a.kind === 'emergency' || a.kind === 'hysa'; }); }
  function savingsHint() {
    var a = S && S.acctMap[$('f-card').value], hint = $('f-card-hint'), pot = a && (a.kind === 'emergency' || a.kind === 'hysa');
    // dated before the day this account's balance was typed in: history, already in that balance
    var since = a && (a.kind === 'credit' ? a.balance_from : a.kind === 'checking' ? (S.month_values || {}).checking_from : null);
    var old = since && $('f-date').value && $('f-date').value < since;
    hint.hidden = !pot && !old;
    if (pot) hint.textContent = 'Comes out of ' + a.name + ' (' + money(a.balance) + ' now) and doesn\u2019t count against this month\u2019s budget.';
    else if (old) hint.textContent = 'Before ' + shortDate(since) + ', when you entered your ' + a.name + ' balance. It counts in your spending but doesn\u2019t change that balance, since it\u2019s already in it.';
  }
  /* Where to put a purchase that shouldn't count, like one savings will cover: the household's own
     "doesn't count" category (Not spending, unless renamed). It still changes the card or account
     it was paid with, and a card payment can take that part from savings.
     Empty when there's no such category, or it was paid from savings (that never counts anyway). */
  function notSpendingHint(acctId) {
    var c = S.categories.filter(function (x) { return !x.counts && x.name !== 'Paid back'; })[0], a = S.acctMap[acctId];
    if (!c || (a && (a.kind === 'emergency' || a.kind === 'hysa'))) return '';
    if (a && a.kind !== 'credit') return c.name + ': not in the budget, but it still comes out of ' + a.name + '.';
    // the money comes from savings when the card is paid: Overview, Cards, Paid, Split it
    return c.name + ': not in the budget, but the card still owes it. You can pay that part from savings.';
  }
  function catHint() {   // only for a purchase: a refund or income isn't paid back
    var hint = $('f-cat-hint'), text = $('f-spent').getAttribute('aria-pressed') === 'true' ? notSpendingHint(+$('f-card').value) : '';
    hint.textContent = text; hint.hidden = !text;
  }
  function closeAdd() { var d = $('addSheet'); if (d.open) d.close(); }
  var toastHold = null;
  function toast(text, actionLabel, action, sub) {
    var t = $('toast'); clear(t);
    var ico = t.appendChild(s('svg', { viewBox: '0 0 24 24', 'class': 'toast-ico', 'aria-hidden': 'true' }));
    ico.appendChild(s('path', { d: 'm6 12.5 4 4 8-9' }));
    t.appendChild(h('span', { 'class': 'toast-txt money' }, [text].concat(sub ? [h('small', { text: sub })] : [])));
    if (action) t.appendChild(h('button', { 'class': 'toast-btn', type: 'button', text: actionLabel, onclick: function () { t.hidden = true; action(); } }));
    t.appendChild(h('button', { 'class': 'toast-x', type: 'button', 'aria-label': 'Dismiss', text: '\u00d7', onclick: function () { t.hidden = true; if (toastHold) toastHold.stop(); } }));
    t.appendChild(h('span', { 'class': 'toast-time', 'aria-hidden': 'true' }));   // shrinks as the time runs out
    t.hidden = false; t.classList.remove('show'); void t.offsetWidth; t.classList.add('show');
    if (toastHold) toastHold.stop();
    toastHold = holdOpen(t, 6000, function () { t.hidden = true; });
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
    document.querySelector('#addSheet .q-back').hidden = m !== 'spent';   // only a purchase gets paid back
    fillTrips();
    if (inc) $('f-card-hint').hidden = true; else savingsHint();
    catHint();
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
    var trip = ADD_MODE === 'spent' && $('f-trip').value ? +$('f-trip').value : null;
    var back = 0;   // someone's paying some of it back: blank means half
    if (ADD_MODE === 'spent' && $('f-back').checked) {
      var rawBack = $('f-back-amt').value.trim();
      back = rawBack ? toCents(rawBack) : Math.round(amt / 2);
      if (!isFinite(back) || back <= 0) { $('f-back-amt').focus(); return setMsg('addMsg', 'Type how much is coming back.', true); }
      if (back > amt && !e.extraOk) {   // they sent more than it cost: the rest goes in as income
        return ask({ title: 'They sent more than it cost?', text: 'That’s ' + money(back - amt) + ' more than ' + store + '. All ' + money(amt) +
          ' will be paid back, and the extra ' + money(back - amt) + ' goes in as income.', yes: 'Do that', no: 'Cancel' })
          .then(function (ok) { if (ok) addPurchase({ preventDefault: function () {}, extraOk: true }); else $('f-back-amt').focus(); });
      }
    }
    var bm = $('f-next').checked ? shiftMonth(date.slice(0, 7), 1) : null;
    var tx = { date: date, description: store, amount: amt, account_id: acct, category_id: cat ? +cat : null, budget_month: bm };
    api('POST', '/api/transactions', tx).catch(function (err) {
      if (err.status !== 409) throw err;   // someone in the household may have added it already
      return ask({ title: 'Already added?', text: err.message, yes: 'Add it anyway', no: 'Leave it out' }).then(function (ok) {
        if (ok) { tx.duplicate_ok = true; return api('POST', '/api/transactions', tx); }
        $('f-store').value = ''; $('f-amount').value = ''; setMsg('addMsg', '', false); closeAdd();
        toast('Left out ' + store + '. It was already in.');
        return null;
      });
    })
      .then(function (r) {
        if (!r || !back) return r;
        return api('POST', '/api/transactions/' + r.id + '/paid-back', { amount: back, extra_as_income: back > amt })
          .then(function (pb) { r.income_id = pb.income_id; return r; });
      })
      .then(function (r) { return r && trip ? api('POST', '/api/transactions/' + r.id + '/trip', { trip_id: trip }).then(function () { return r; }) : r; })
      .then(function (r) {
        if (!r) return;
        remember(LAST_CARD, String(acct));
        $('f-back').checked = false; $('f-back-amt').value = ''; $('f-back-row').hidden = true;
        $('f-store').value = ''; $('f-amount').value = ''; $('f-date').value = ''; $('f-cat').value = ''; $('f-trip').value = ''; $('f-next').checked = false; $('f-more').open = false; setRefund(false); setMsg('addMsg', '', false);
        closeAdd();
        var counts = bm || date.slice(0, 7), other = counts !== month ? ', counted in ' + monthName(counts) : '';
        var said = 'Added ' + store + ', ' + (amt < 0 ? 'refund of ' + money(-amt) : money(amt)) + other + '.';
        return load().then(function () {
          if (amt > 0 && !cat && !trip) {   // say where "Pick for me" put it, so a wrong guess gets noticed
            var tx = S.transactions.filter(function (x) { return x.id === r.id; })[0], c = tx && S.catMap[tx.auto_category_id];
            if (tx) said = said.slice(0, -1) + (c ? ', in ' + c.name + '.' : '. It needs a category.');
          }
          if (trip) said = said.slice(0, -1) + '. It’s on ' + (tripName(trip) || 'the trip') + ', so it’s not in the budget.';
          else if (back > amt) said += ' All of it is paid back, and ' + money(back - amt) + ' extra is in as income.';
          else if (back) said += ' ' + money(back) + ' is coming back.';
          toast(said, 'Undo', function () {   // removing the purchase takes its paid-back part with it
            (r.income_id ? api('DELETE', '/api/income_log/' + r.income_id) : Promise.resolve())
              .then(function () { return api('DELETE', '/api/transactions/' + r.id); }).then(function () { return load(); })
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

