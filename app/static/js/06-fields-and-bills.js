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
    var input = h('input', { type: 'text', inputmode: 'numeric', pattern: '[0-9]*', maxlength: '2', autocomplete: 'off', id: id, 'class': 'w-day', value: value, 'aria-label': aria });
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
    return h('button', { 'class': 'rm', type: 'button', text: 'Remove', 'aria-label': 'Remove ' + label, onclick: function () { sure(label).then(function (ok) { if (ok) save('DELETE', path); }); } });
  }
  /* The app's own yes-or-no question, in place of the browser's: buttons that say what they do.
     o: { title, text, yes, no, danger }. Resolves true only for the yes button; Esc or the other one is no. */
  function ask(o) {
    var d = $('askSheet'), yes = $('ask-yes'), no = $('ask-no');
    $('ask-title').textContent = o.title;
    $('ask-more').textContent = o.text || ''; $('ask-more').hidden = !o.text;
    yes.textContent = o.yes; yes.className = 'btn' + (o.danger ? ' btn-danger' : '');
    no.textContent = o.no || 'Cancel';
    return new Promise(function (done) {
      var said = false;
      yes.onclick = function () { said = true; d.close(); };
      no.onclick = function () { d.close(); };
      d.onclose = function () { d.onclose = null; done(said); };
      d.showModal();
      (o.danger ? no : yes).focus();   // Enter never removes something by accident
    });
  }
  // Removing can't be undone, so always ask first.
  function sure(what) { return ask({ title: 'Remove ' + what + '?', text: 'This can\u2019t be undone.', yes: 'Remove', no: 'Keep it', danger: true }); }
  function acctItems() { return S.accounts.map(function (a) { return [a.id, a.name]; }); }
  function catItems() { return S.categories.map(function (c) { return [c.id, c.name]; }); }
  /* An editable list for income, goals, debts and assets. cols: [key, label, type, extra]
     with type money, text, day, select or account (extra = items), date, month or pct (hundredths). */
  function planTable(kind, rows, cols, blank, addLabel) {
    function field(id, col, value, onSet) {
      var t = col[2];
      if (t === 'money') return moneyInput(id, value, onSet, { aria: col[1], cls: 'w-amt' });
      if (t === 'day') return dayInput(id, value || 1, onSet, col[1]);
      if (t === 'select') return selectInput(id, col[3], value, onSet, col[1]);
      if (t === 'account') return selectInput(id, col[3], value === null || value === undefined ? '' : value, function (v) { onSet(v ? +v : null); }, col[1]);   // or none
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
    if (!S.bills.length) list.appendChild(emptyNote('li', 'Rent, phone, insurance, a car payment: anything due every month.', 'Add a bill', 'bills'));
    S.bills.forEach(function (b) {
      var st = status[b.id], when = monthName(month, 'short') + ' ' + st.due, note;
      if (st.paid) note = st.marked ? 'Paid' : 'Paid (due date passed)';
      else if (st.marked) note = st.due < t.day || month < S.today.slice(0, 7) ? 'Past due, not paid yet' : 'Not paid yet';   // past due said in words, not only in amber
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
    var due = h('input', { type: 'text', inputmode: 'numeric', pattern: '[0-9]*', maxlength: '2', autocomplete: 'off', id: 'bill-new-due', 'class': 'w-day', 'aria-label': 'New bill due day' });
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
