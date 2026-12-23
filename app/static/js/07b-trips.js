  /* ---------- trips: TDY, PCS and work travel that gets paid back ---------- */
  /* A purchase on a trip sits in Paid back, so the budget leaves it out. Money paid to you for the trip
     is added here. Settling puts the difference in: extra as income, a shortfall as a purchase. */
  var TRIP_KINDS = [['tdy', 'TDY'], ['pcs', 'PCS'], ['other', 'Other']], TRIP_FORM = null;   // { id or 'new' } or { pay: id }
  function openTrips() { return S.trips.filter(function (t) { return !t.settled; }); }
  function tripsOwed() { return openTrips().reduce(function (n, t) { return n + Math.max(0, t.cost - t.received); }, 0); }
  function tripName(id) { var t = S.trips.filter(function (x) { return x.id === id; })[0]; return t ? t.name : null; }
  function tripItems(none) { return [['', none]].concat(openTrips().map(function (t) { return [t.id, t.name]; })); }
  function fillTrips() {   // the add sheet's Trip box, only while a trip is open
    var sel = $('f-trip'), was = sel.value, items = S ? tripItems('Not on a trip') : [];
    clear(sel); items.forEach(function (x) { sel.appendChild(opt(x[0], x[1], String(x[0]) === was)); });
    $('f-trip-row').hidden = ADD_MODE !== 'spent' || items.length < 2;
    if ($('f-trip-row').hidden) sel.value = '';
  }
  function tripPick(tx) {
    var on = tx.trip_id && S.trips.filter(function (t) { return t.id === tx.trip_id; })[0];
    if (on && on.settled) return h('p', { 'class': 'hint', text: 'On ' + on.name + ', which is settled. Open the trip again to change this purchase.' });
    if (!openTrips().length) return null;
    return h('div', { 'class': 'trip-pick' }, [h('label', { 'for': 'tx-trip-' + tx.id, text: 'Trip' }), selectInput('tx-trip-' + tx.id, tripItems('Not on a trip'), tx.trip_id || '', function (v) {
      api('POST', '/api/transactions/' + tx.id + '/trip', { trip_id: v ? +v : null }).then(load)
        .then(function () { toast(v ? tx.description + ' is on ' + tripName(+v) + ', out of the budget.' : tx.description + ' counts in the budget again.'); })
        .catch(function (e) { showError(e); load(); });
    }, 'Trip')]);
  }
  function shortDay(iso) { return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); }
  function tripForm(t) {
    var v = t ? { kind: t.kind, name: t.name, start: t.start, end: t.end, expected: t.expected } : { kind: 'tdy', name: '', start: null, end: null, expected: 0 }, id = 'trip-' + (t ? t.id : 'new');
    function day(key, label) {
      var i = h('input', { type: 'date', 'class': 'cell', id: id + '-' + key, value: v[key] || '' });
      i.addEventListener('change', function () { v[key] = i.value || null; });
      return labeled(i.id, label, i);
    }
    return h('div', { 'class': 'trip-form' }, [h('div', { 'class': 'fields' }, [
      labeled(id + '-kind', 'Kind', selectInput(id + '-kind', TRIP_KINDS, v.kind, function (x) { v.kind = x; }, 'Kind')),
      labeled(id + '-name', 'Name', h('input', { type: 'text', 'class': 'cell', id: id + '-name', maxlength: '60', value: v.name, placeholder: 'Where, or what for' })),
      day('start', 'Starts'), day('end', 'Ends'),
      labeled(id + '-exp', 'Expected back (optional)', moneyInput(id + '-exp', v.expected, function (n) { v.expected = n; }))]),
      h('div', { 'class': 'form-actions' }, [
        h('button', { 'class': 'btn', type: 'button', text: t ? 'Save' : 'Add trip', onclick: function () {
          v.name = $(id + '-name').value.trim();
          if (!v.name) return showError(new Error('Give it a name first.'));
          if (v.start && v.end && v.end < v.start) return showError(new Error('The trip ends before it starts.'));
          api(t ? 'PUT' : 'POST', '/api/trips' + (t ? '/' + t.id : ''), v).then(function () { TRIP_FORM = null; return load(); }).catch(showError);
        } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { TRIP_FORM = null; drawTrips(); } }),
        t ? rmButton(t.name, '/api/trips/' + t.id) : null])]);
  }
  function tripPayForm(t) {
    var amt = 0, id = 'trip-pay-' + t.id, on = h('input', { type: 'date', 'class': 'cell', id: id + '-date', value: S.today }), note = h('input', { type: 'text', 'class': 'cell', id: id + '-note', maxlength: '60', placeholder: 'Advance, per diem, voucher' });
    return h('div', { 'class': 'trip-form' }, [h('div', { 'class': 'fields' }, [
      labeled(id + '-amt', 'Amount', moneyInput(id + '-amt', 0, function (n) { amt = n; })), labeled(id + '-date', 'Date', on), labeled(id + '-note', 'Note (optional)', note)]),
      h('div', { 'class': 'form-actions' }, [
        h('button', { 'class': 'btn', type: 'button', text: 'Add', onclick: function () {
          if (!(amt > 0)) return showError(new Error('Type an amount.'));
          api('POST', '/api/trip_pay', { trip_id: t.id, date: on.value || S.today, amount: amt, note: note.value.trim() }).then(function () { TRIP_FORM = null; return load(); }).catch(showError);
        } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { TRIP_FORM = null; drawTrips(); } })])]);
  }
  function settle(t) {
    var diff = t.received - t.cost;
    ask({ title: 'Is all the money in for ' + t.name + '?', yes: 'Settle it', no: 'Not yet',
      text: !diff ? 'It paid back exactly what it cost. Nothing changes in your budget.'
        : diff > 0 ? 'You were paid ' + money(diff) + ' more than you claimed. That goes in as income today.'
        : money(-diff) + ' wasn\u2019t paid back. That goes in as a purchase from checking today, so your budget counts it.' })
      .then(function (ok) {
        if (ok) return api('POST', '/api/trips/' + t.id + '/settle').then(load).then(function () { toast(t.name + ' is settled.', 'Undo', function () { reopen(t); }); });
      }).catch(showError);
  }
  function reopen(t) { api('POST', '/api/trips/' + t.id + '/open').then(load).then(function () { toast(t.name + ' is open again.'); }).catch(showError); }
  function drawTrips() {
    var box = $('sec-trips'); clear(box);
    var c = card('card-trips', 'Trips', null);
    c.appendChild(h('p', { 'class': 'lede', text: 'TDY, PCS and work travel you get paid back for. Put a purchase on a trip and it stays out of your budget.' }));
    if (TRIP_FORM && TRIP_FORM.id === 'new') c.appendChild(tripForm(null));
    else c.appendChild(h('button', { 'class': S.trips.length ? 'btn ghost' : 'btn', type: 'button', id: 'tripAdd', text: '+ Add a trip', onclick: function () { TRIP_FORM = { id: 'new' }; drawTrips(); $('trip-new-name').focus(); } }));
    box.appendChild(c);
    S.trips.forEach(function (t) {
      var left = t.cost - t.received, tc = card('card-trip-' + t.id, t.name, t.settled ? null : h('button', { 'class': 'btn ghost small', type: 'button', text: 'Edit', 'aria-label': 'Edit ' + t.name, onclick: function () { TRIP_FORM = { id: t.id }; drawTrips(); } }));
      if (TRIP_FORM && TRIP_FORM.id === t.id) { tc.appendChild(tripForm(t)); box.appendChild(tc); return; }
      var kind = TRIP_KINDS.filter(function (k) { return k[0] === t.kind; })[0][1];
      tc.appendChild(h('p', { 'class': 'hint trip-when', text: (t.kind === 'other' ? 'Work trip' : kind) + (t.start ? ' \u00b7 ' + shortDay(t.start) + (t.end ? ' to ' + shortDay(t.end) : '') : '') + (t.settled ? ' \u00b7 settled ' + shortDay(t.settled) : '') }));
      var rows = [['You paid', money(t.cost)], ['Paid to you', money(t.received)]];
      if (t.expected) rows.push(['You expected', money(t.expected)]);
      tc.appendChild(viewList(rows, [t.settled ? (left > 0 ? 'Not paid back' : left < 0 ? 'Extra, in as income' : 'Even') : left > 0 ? 'Still to come' : left < 0 ? 'Ahead by' : 'Even', money(Math.abs(left))]));
      if (t.purchases.length) {
        tc.appendChild(h('h3', { text: 'Purchases' }));
        tc.appendChild(viewList(t.purchases.map(function (p) { return [shortDay(p.date) + ' \u00b7 ' + p.description, money(p.claim) + (p.claim !== p.amount ? ' of ' + money(p.amount) : '')]; })));
      } else if (!t.settled) tc.appendChild(h('p', { 'class': 'hint', text: 'No purchases yet. Pick this trip when you add one, or open one in Purchases and pick it there.' }));
      if (t.pays.length) {
        tc.appendChild(h('h3', { text: 'Paid to you' }));
        tc.appendChild(h('ul', { 'class': 'paydays num' }, t.pays.map(function (p) {
          return h('li', { 'class': 'payday' }, [h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: p.note || 'Payment' }), h('span', { 'class': 'hint', text: shortDay(p.date) })]),
            h('span', { 'class': 'pd-log' }, [h('span', { 'class': 'money', text: money(p.amount) }), t.settled ? null : rmButton((p.note || 'payment') + ', ' + money(p.amount), '/api/trip_pay/' + p.id)])]);
        })));
      }
      if (TRIP_FORM && TRIP_FORM.pay === t.id) tc.appendChild(tripPayForm(t));
      else tc.appendChild(h('div', { 'class': 'form-actions' }, t.settled ? [h('button', { 'class': 'btn ghost', type: 'button', text: 'Open it again', onclick: function () { reopen(t); } })] : [
        h('button', { 'class': 'btn', type: 'button', text: '+ Money paid to you', 'aria-label': 'Add money paid to you for ' + t.name, onclick: function () { TRIP_FORM = { pay: t.id }; drawTrips(); $('trip-pay-' + t.id + '-amt').focus(); } }),
        t.cost || t.received ? h('button', { 'class': 'btn ghost', type: 'button', text: 'Settle it', onclick: function () { settle(t); } }) : null]));
      box.appendChild(tc);
    });
  }

