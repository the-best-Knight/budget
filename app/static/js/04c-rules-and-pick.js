  /* ---------- ask once: a rule for the store ---------- */
  /* Pick a category for a purchase by hand and the app asks, once per store on this device,
     whether that store should always go there. The rule uses the store's name up to its first
     number or symbol ("ALDI 72041" becomes "aldi"), and the question shows exactly that, so
     nobody gets a rule broader than they meant. */
  var RULE_ASKED = 'budget.ruleAsked';
  function askedStores() { try { return JSON.parse(localStorage.getItem(RULE_ASKED) || '[]'); } catch (e) { return []; } }
  function storeKey(desc) {
    var low = String(desc || '').toLowerCase(), cut = low.match(/^[^#*\d]*/)[0].replace(/[\s\-.,:;\/&']+$/, '');
    if (cut.length < 3) cut = low.replace(/\s+$/, '');
    return cut.slice(0, 60);
  }
  function ruleCat(desc) {   // same matching as the server: substring, later rule wins
    var name = String(desc || '').toLowerCase(), found = null;
    S.rules.forEach(function (r) { if (r.pattern && name.indexOf(r.pattern) > -1) found = r.category_id; });
    return found;
  }
  function askRule(desc, catId) {
    if (catId === null || catId === undefined || !S.catMap[catId]) return;
    var key = storeKey(desc);
    if (!key || ruleCat(desc) === catId) return;
    var asked = askedStores();
    if (asked.indexOf(key) > -1) return;
    asked.push(key);
    try { localStorage.setItem(RULE_ASKED, JSON.stringify(asked.slice(-300))); } catch (e) { /* storage blocked: may ask again */ }
    var cname = catName(catId);
    var others = S.transactions.filter(function (t) {
      return t.category_id === null && t.description.toLowerCase().indexOf(key) > -1 && t.auto_category_id !== catId;
    }).length;
    toast('Always put “' + key + '” in ' + cname + '?', 'Always', function () {
      api('POST', '/api/rules', { pattern: key, category_id: catId }).then(load).then(function () {
        toast('“' + key + '” goes in ' + cname + ' from now on.');
      }).catch(showError);
    }, others ? others + (others === 1 ? ' more purchase this month moves too.' : ' more purchases this month move too.') : 'Purchases you sorted by hand stay where they are.');
  }

  /* ---------- pick several, then one category ---------- */
  var PICK = null;    // { ids: {id: true} } while picking
  var SHOWN = [];     // ids of the purchases in the list right now (not split ones), for Pick all
  function togglePick() {
    PICK = PICK ? null : { ids: {} };
    $('pickBtn').setAttribute('aria-pressed', PICK ? 'true' : 'false');
    $('pickBtn').textContent = PICK ? 'Done' : 'Select';
    renderPurchases();
  }
  function pickRow(tx, byDate) {
    var split = !!tx._parts, on = !!PICK.ids[tx.id], cid = txCat(tx);
    var cb = h('input', { type: 'checkbox', id: 'pk-' + tx.id, checked: on, disabled: split });
    cb.addEventListener('change', function () {
      if (cb.checked) PICK.ids[tx.id] = true; else delete PICK.ids[tx.id];
      cb.closest('li').classList.toggle('on', cb.checked);
      drawPickBar();
    });
    var sub = [];
    if (!byDate) sub.push(dayLabel(tx.date), ' · ');
    if (split) sub.push('Split, so change it on its own');
    else sub.push(cid === null ? h('span', { 'class': 'tx-pick', text: 'Pick a category' }) : catLabel(cid));
    return h('li', { 'class': 'tx pick-row' + (on ? ' on' : '') }, [h('label', { 'class': 'pick-lbl', 'for': 'pk-' + tx.id }, [cb,
      h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: tx.description }), h('span', { 'class': 'tx-sub' }, sub)]),
      h('span', { 'class': 'tx-amt money' + (tx.amount < 0 ? ' pos' : ''), text: txAmount(tx.amount) })])]);
  }
  function drawPickBar() {
    var bar = $('pickBar'); clear(bar);
    bar.hidden = !PICK;
    if (!PICK) return;
    var ids = Object.keys(PICK.ids).map(Number), n = ids.length;
    var sel = selectInput('pk-cat', [['', 'Choose a category']].concat(catItems()).concat([['auto', 'Automatic (by store rules)']]), '', function () { go.disabled = !n || !sel.value; }, 'Category for the picked purchases');
    var go = h('button', { 'class': 'btn small', type: 'button', text: 'Move', disabled: true, onclick: function () { moveMany(ids, sel.value === 'auto' ? null : +sel.value); } });
    var all = SHOWN.length && SHOWN.every(function (id) { return PICK.ids[id]; });
    bar.appendChild(h('span', { 'class': 'pick-n', role: 'status', text: n ? n + ' picked' : 'Tap purchases to pick them' }));
    bar.appendChild(h('button', { 'class': 'linkbtn small', type: 'button', text: all ? 'Pick none' : 'Pick all ' + SHOWN.length, onclick: function () {
      PICK.ids = {}; if (!all) SHOWN.forEach(function (id) { PICK.ids[id] = true; }); renderPurchases(); } }));
    bar.appendChild(h('div', { 'class': 'pick-go' }, [sel, go]));
  }
  function moveMany(ids, catId) {
    var byId = {}; S.transactions.forEach(function (t) { byId[t.id] = t; });
    var before = ids.filter(function (id) { return byId[id]; }).map(function (id) { return { id: id, category_id: byId[id].category_id }; });
    var label = catId === null ? 'automatic' : catName(catId);
    api('POST', '/api/transactions/categorize', { changes: before.map(function (b) { return { id: b.id, category_id: catId }; }) }).then(function () {
      PICK = null; $('pickBtn').setAttribute('aria-pressed', 'false'); $('pickBtn').textContent = 'Select';
      return load();
    }).then(function () {
      toast((catId === null ? 'Set ' : 'Moved ') + before.length + (before.length === 1 ? ' purchase' : ' purchases') + (catId === null ? ' back to automatic.' : ' to ' + label + '.'), 'Undo', function () {
        save('POST', '/api/transactions/categorize', { changes: before });
      });
    }).catch(showError);
  }
