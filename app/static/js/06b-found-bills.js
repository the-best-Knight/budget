  /* ---------- bills found in purchases ---------- */
  // Charges that repeat and aren't a bill or subscription yet. Nothing is added without a tap.
  function renderFound() {
    var box = $('foundBills'), list = S.found || [];
    clear(box); box.hidden = !list.length || SESSION.user.role === 'viewer';
    if (box.hidden) return;
    box.appendChild(h('h2', { id: 'h-found', text: 'Found in your purchases' }));
    box.appendChild(h('p', { 'class': 'lede', text: 'These look like they repeat. Add one and it shows in Coming up. Subscriptions also log each charge for you.' }));
    var ul = h('ul', { 'class': 'billlist num' });
    list.forEach(function (f) {
      function add(kind) {
        return h('button', { 'class': 'btn ghost small', type: 'button', text: kind === 'bill' ? 'Add as bill' : 'Add as subscription',
          'aria-label': 'Add ' + f.name + ' as a ' + kind, onclick: function () { addFound(f, kind); } });
      }
      ul.appendChild(h('li', { 'class': 'bill found' }, [
        h('div', { 'class': 'bill-main' }, [h('span', { 'class': 'bill-name', text: f.name }),
          h('span', { 'class': 'bill-sub', text: f.count + ' charges, last ' + shortDate(f.last_date) + ' · ' + ((S.acctMap[f.account_id] || {}).name || '') })]),
        h('span', { 'class': 'bill-amt' }, [(f.varies ? 'about ' : '') + money(f.amount), h('span', { 'class': 'per', text: EVERY_SHORT[f.every] })]),
        h('div', { 'class': 'found-acts' }, [add('subscription'), f.every === 'month' ? add('bill') : null,
          h('button', { 'class': 'btn ghost small', type: 'button', text: 'No thanks', 'aria-label': 'Don\u2019t suggest ' + f.name + ' again', onclick: function () { dismissFound(f); } })])
      ]));
    });
    box.appendChild(ul);
  }
  function foundDone(text, action, sub) {
    return load().then(function () {
      toast(text, action ? 'Undo' : null, action, sub);
      var next = document.querySelector('#foundBills button') || $('edit-bills'); if (next) next.focus();
    });
  }
  function addFound(f, kind) {
    api('POST', '/api/found-bills/add', { key: f.key, kind: kind }).then(function (r) {
      return foundDone('Added ' + f.name + ' as a ' + kind + '.', null, kind === 'subscription' ? 'Next charge ' + shortDate(f.next_date) + '.'
        : r.moved ? 'This month\u2019s purchase moved to Not spending, so it counts once. Do the same with later ones.' : 'If it also shows up in Purchases, give it Not spending.');
    }).catch(refused);
  }
  function dismissFound(f) {
    api('POST', '/api/found-bills/dismiss', { key: f.key }).then(function () {
      return foundDone('Won\u2019t suggest ' + f.name + ' again.', function () { save('POST', '/api/found-bills/restore', { key: f.key }); });
    }).catch(refused);
  }

