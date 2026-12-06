  /* ---------- subscriptions ---------- */
  var EVERY_NAMES = [['month', 'Monthly'], ['quarter', 'Every 3 months'], ['year', 'Yearly'], ['week', 'Weekly']];
  var EVERY_SHORT = { month: '/mo', quarter: '/3 mo', year: '/yr', week: '/wk' };
  function shortDate(iso) { var d = new Date(iso + 'T12:00:00'); return d.toLocaleString(undefined, { month: 'short', day: 'numeric' }); }
  function daysUntil(iso) { return Math.round((new Date(iso + 'T12:00:00') - new Date(S.today + 'T12:00:00')) / 864e5); }
  function renderSubs() {
    var list = S.subscriptions, editing = !!EDITING.subs, slot = $('subsEditSlot');
    clear(slot); slot.appendChild(editButton('subs', 'subscriptions'));
    var active = list.filter(function (x) { return x.active; });
    var perMonth = active.reduce(function (a, x) { return a + x.per_month; }, 0);
    var next = active.filter(function (x) { return x.next_date; }).sort(function (a, b) { return a.next_date < b.next_date ? -1 : 1; })[0];
    var stats = $('subsStats'); clear(stats);
    [['Per month', money(perMonth)], ['Per year', money(perMonth * 12)], ['Active', String(active.length)],
     ['Next charge', next ? next.name + ', ' + shortDate(next.next_date) : '—']].forEach(function (x) {
      stats.appendChild(h('div', { 'class': 'stat' }, [h('span', { 'class': 'stat-label', text: x[0] }), h('span', { 'class': 'stat-value', text: x[1] })]));
    });
    $('subsLede').textContent = editing
      ? 'Each subscription charges again on the same day as its first charge. Untick Active to pause one.'
      : 'Each charge shows up in Purchases on its day. Delete it there if it didn’t happen.';
    $('subsView').hidden = editing; $('subsEditBox').hidden = !editing;

    var view = $('subsView'); clear(view);
    if (!list.length) view.appendChild(emptyNote('li', 'No subscriptions yet: streaming, music, apps and memberships go here.', 'Add a subscription', 'subs'));
    list.slice().sort(function (a, b) { return (a.active ? 0 : 1) - (b.active ? 0 : 1) || ((a.next_date || '9') < (b.next_date || '9') ? -1 : 1); }).forEach(function (x) {
      var acct = (S.acctMap[x.account_id] || {}).name || '', cat = catName(x.category_id) || 'No category', note;
      if (!x.active) note = 'Paused';
      else { var n = daysUntil(x.next_date); note = n === 0 ? 'Charges today' : n === 1 ? 'Charges tomorrow' : 'Next ' + shortDate(x.next_date) + (n <= 7 ? ' (in ' + n + ' days)' : ''); }
      var soon = x.active && daysUntil(x.next_date) <= 7;
      view.appendChild(h('li', { 'class': 'bill' + (x.active ? '' : ' is-paid') + (soon ? ' is-soon' : '') }, [
        h('span', { 'class': 'sub-dot' + (x.active ? '' : ' off'), 'aria-hidden': 'true' }),
        h('div', { 'class': 'bill-main' }, [h('span', { 'class': 'bill-name', text: x.name }),
          h('span', { 'class': 'bill-sub', text: note + ' · ' + acct + ' · ' + cat })]),
        h('span', { 'class': 'bill-amt' }, [money(x.amount), h('span', { 'class': 'per', text: EVERY_SHORT[x.every] })])
      ]));
    });

    var body = $('subsBody'); clear(body);
    if (!editing) return;
    var cats = [['', 'No category']].concat(catItems());
    function putSub(x, changes) {
      var b = {}; ['name', 'amount', 'every', 'start_date', 'account_id', 'category_id', 'active'].forEach(function (k) { b[k] = x[k]; });
      b.active = !!b.active;
      Object.keys(changes).forEach(function (k) { b[k] = changes[k]; });
      save('PUT', '/api/subscriptions/' + x.id, b);
    }
    list.forEach(function (x) {
      var start = h('input', { type: 'date', id: 'sub-start-' + x.id, value: x.start_date, 'aria-label': x.name + ' first charge' });
      start.addEventListener('change', function () { if (start.value) putSub(x, { start_date: start.value }); });
      var amt = moneyInput('sub-amt-' + x.id, x.amount, function (n) { putSub(x, { amount: n }); }, { aria: x.name + ' amount', cls: 'w-amt', min: -1e9 });
      body.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Name' }, [textInput('sub-name-' + x.id, x.name, function (v) { putSub(x, { name: v }); }, { aria: 'Subscription name' })]),
        h('td', { 'data-label': 'Amount' }, [amt]),
        h('td', { 'data-label': 'How often' }, [selectInput('sub-every-' + x.id, EVERY_NAMES, x.every, function (v) { putSub(x, { every: v }); }, x.name + ' how often')]),
        h('td', { 'data-label': 'First charge' }, [start]),
        h('td', { 'data-label': 'Paid with' }, [selectInput('sub-acct-' + x.id, acctItems(), x.account_id, function (v) { putSub(x, { account_id: +v }); }, x.name + ' paid with')]),
        h('td', { 'data-label': 'Category' }, [selectInput('sub-cat-' + x.id, cats, x.category_id === null ? '' : x.category_id, function (v) { putSub(x, { category_id: v ? +v : null }); }, x.name + ' category')]),
        h('td', { 'data-label': 'Active' }, [checkInput('sub-on-' + x.id, !!x.active, function (v) { putSub(x, { active: v }); }, x.name + ' active')]),
        h('td', {}, [rmButton(x.name, '/api/subscriptions/' + x.id)])
      ]));
    });
    var nm = h('input', { type: 'text', id: 'sub-new-name', maxlength: '60', placeholder: 'New subscription', 'aria-label': 'New subscription name' });
    var na = h('input', { 'class': 'cell w-amt', type: 'text', id: 'sub-new-amt', inputmode: 'decimal', 'aria-label': 'New subscription amount' });
    var ne = selectInput('sub-new-every', EVERY_NAMES, 'month', function () {}, 'New subscription how often');
    var nd = h('input', { type: 'date', id: 'sub-new-start', value: S.today, 'aria-label': 'New subscription first charge' });
    var nacc = selectInput('sub-new-acct', acctItems(), '', function () {}, 'New subscription paid with');
    var ncat = selectInput('sub-new-cat', cats, '', function () {}, 'New subscription category');
    var add = h('button', { 'class': 'btn ghost', type: 'button', id: 'sub-new-add', text: 'Add', onclick: function () {
      var a = toCents(na.value);
      if (!nm.value.trim() || !isFinite(a) || !nd.value) return showError(new Error('A new subscription needs a name, an amount and its first charge date.'));
      save('POST', '/api/subscriptions', { name: nm.value.trim(), amount: a, every: ne.value, start_date: nd.value, account_id: +nacc.value, category_id: ncat.value ? +ncat.value : null, active: true });
    } });
    body.appendChild(h('tr', { 'class': 'addrow' }, [h('td', { 'data-label': 'Name' }, [nm]), h('td', { 'data-label': 'Amount' }, [na]),
      h('td', { 'data-label': 'How often' }, [ne]), h('td', { 'data-label': 'First charge' }, [nd]), h('td', { 'data-label': 'Paid with' }, [nacc]),
      h('td', { 'data-label': 'Category' }, [ncat]), h('td', {}), h('td', {}, [add])]));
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
    function rows() { return [].slice.call(body.children).filter(function (r) { return r.hasAttribute('data-id'); }); }
    function rowOf(el) { while (el && el.parentNode !== body) el = el.parentNode; return el; }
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
      var row = rowOf(g), before = order();
      if (e.key === 'ArrowUp' && row.previousElementSibling && row.previousElementSibling.hasAttribute('data-id')) body.insertBefore(row, row.previousElementSibling);
      else if (e.key === 'ArrowDown' && row.nextElementSibling && row.nextElementSibling.hasAttribute('data-id')) body.insertBefore(row.nextElementSibling, row);
      g.focus();
      commit(before, g.id);
    });
    body.addEventListener('pointerdown', function (e) {
      var g = e.target.closest && e.target.closest('.grip');
      if (!g || e.button > 0) return;
      e.preventDefault();
      var row = rowOf(g), before = order();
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

