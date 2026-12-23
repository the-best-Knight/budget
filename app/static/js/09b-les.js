  /* ---------- read pay and TSP from a myPay LES ---------- */
  /* The PDF goes to this server only, is read in memory and dropped; name, SSN and address come out
     before anything else reads it. What comes back is numbers, shown here to check and fix. Nothing
     is saved until Save, which sets pay (the 15th and the 1st) and the TSP line the usual way. */
  var LES = null, LES_MAX = 2 * 1024 * 1024, LES_NEW = 'new';
  function openLes() {
    LES = { read: null, income: null, msg: '' };
    drawLes();
    var d = $('lesSheet'); if (!d.open) d.showModal();
  }
  function closeLes() { LES = null; var d = $('lesSheet'); if (d.open) d.close(); clear($('lesRoot')); }
  function lesMsg(text, isErr) { var m = $('les-msg'); if (m) setMsgEl(m, text, isErr); }
  function readLes(body) {
    lesMsg('Reading it…', false);
    return api('POST', '/api/les/read', body).then(function (r) {
      var pay = S.incomes.filter(function (i) { return /military|les|base pay|army|navy|air force|marine|guard|coast/i.test(i.name); })[0]
        || (S.incomes.length === 1 ? S.incomes[0] : null);
      LES.read = r;
      LES.income = pay ? pay.id : LES_NEW;
      LES.mid = r.mid_month !== null ? r.mid_month : (r.take_home !== null ? Math.round(r.take_home / 2) : 0);
      LES.eom = r.eom !== null ? r.eom : (r.take_home !== null ? r.take_home - LES.mid : 0);
      LES.tsp = r.tsp_pct || 0; LES.roth = r.roth_pct || 0; LES.base = r.base_pay || 0;
      drawLes();
    }).catch(function (e) { lesMsg(plain(e), true); });
  }
  function pickLes(input) {
    var f = input.files && input.files[0];
    input.value = '';   // the browser lets go of the file once it's sent
    if (!f) return;
    if (f.size > LES_MAX) return lesMsg('That file is too big for an LES. Download it from myPay again as a PDF.', true);
    var rd = new FileReader();
    rd.onload = function () { var b64 = String(rd.result).split(',')[1] || ''; readLes({ pdf: b64 }); };
    rd.onerror = function () { lesMsg('Couldn’t open that file. Download it from myPay again.', true); };
    rd.readAsDataURL(f);
  }
  function pctInput(id, hundredths, onSet) {
    var input = h('input', { 'class': 'cell', id: id, type: 'text', inputmode: 'decimal', autocomplete: 'off', value: String(hundredths / 100) });
    input.addEventListener('change', function () {
      var n = Math.round(parseFloat(input.value) * 100);
      if (!(n >= 0 && n <= 10000)) { input.value = String(hundredths / 100); return; }
      onSet(n);
    });
    return input;
  }
  function lesFacts(r) {
    var rows = [['Pay period', r.period ? monthName(r.period) + ' ' + r.period.slice(0, 4) : 'Not found']];
    [['Base pay', r.base_pay], ['BAH', r.bah], ['BAS', r.bas], ['Other pay', r.other_entitlements],
     ['Federal tax', r.taxes.federal], ['Social Security', r.taxes.social_security], ['Medicare', r.taxes.medicare],
     ['State tax', r.taxes.state], ['TSP taken out', r.tsp_amount], ['Allotments', r.allotments],
     ['Take-home for the month', r.take_home]].forEach(function (x) { if (x[1] !== null && x[1] !== undefined) rows.push([x[0], money(x[1])]); });
    return viewList(rows);
  }
  function lesChange() {
    var inc = S.incomes.filter(function (i) { return i.id === LES.income; })[0];
    var each = Math.round((LES.mid + LES.eom) / 2);
    if (!inc) return 'Adds Military pay on the 1st and 15th, about ' + money(each) + ' a check.';
    if (inc.amount === each) return inc.name + ' stays at ' + money(each) + ' a check.';
    return 'Pay changed: ' + inc.name + ' goes from ' + money(inc.amount) + ' to ' + money(each) + ' a check (' + (each > inc.amount ? 'up ' : 'down ') + money(Math.abs(each - inc.amount)) + ').';
  }
  function drawLes() {
    var root = $('lesRoot'); clear(root);
    var msg = h('p', { 'class': 'status', id: 'les-msg', role: 'status', 'aria-live': 'polite' });
    if (!LES.read) {
      root.appendChild(h('p', { 'class': 'hint', text: 'Download your LES from myPay as a PDF and pick it here. It’s read on this server, never kept, and your name and SSN are taken out before anything else reads it. You check the numbers before anything is saved.' }));
      if (SESSION.demo) root.appendChild(h('p', { 'class': 'hint', text: 'The demo reads a sample LES with made-up numbers.' }));
      else {
        var file = h('input', { type: 'file', id: 'les-file', accept: 'application/pdf,.pdf' });
        file.addEventListener('change', function () { pickLes(file); });
        root.appendChild(labeled('les-file', 'Your LES (PDF)', file));
      }
      root.appendChild(h('div', { 'class': 'form-actions' }, [
        h('button', { 'class': SESSION.demo ? 'btn' : 'btn ghost', type: 'button', text: 'Try the sample', onclick: function () { readLes({ sample: true }); } })]));
      root.appendChild(msg);
      return;
    }
    var r = LES.read;
    if (r.sample) root.appendChild(h('p', { 'class': 'hint', text: 'This is the sample LES. The numbers are made up.' }));
    root.appendChild(lesFacts(r));
    if (r.missing.length) root.appendChild(h('p', { 'class': 'hint', text: 'Some numbers weren’t found on this LES. Type them in below.' }));
    var change = h('p', { 'class': 'les-change', text: lesChange() });
    function redo() { change.textContent = lesChange(); }
    var items = S.incomes.map(function (i) { return [i.id, i.name]; }).concat([[LES_NEW, 'New: Military pay']]);
    root.appendChild(h('div', { 'class': 'fields' }, [
      labeled('les-inc', 'Update which pay', selectInput('les-inc', items, LES.income, function (v) { LES.income = v === LES_NEW ? v : +v; redo(); }, 'Update which pay')),
      labeled('les-mid', 'Mid-month check (15th)', moneyInput('les-mid', LES.mid, function (n) { LES.mid = n; redo(); })),
      labeled('les-eom', 'End-of-month check (1st)', moneyInput('les-eom', LES.eom, function (n) { LES.eom = n; redo(); })),
      labeled('les-base', 'Monthly base pay', moneyInput('les-base', LES.base, function (n) { LES.base = n; })),
      labeled('les-tsp', 'TSP traditional %', pctInput('les-tsp', LES.tsp, function (n) { LES.tsp = n; })),
      labeled('les-roth', 'TSP Roth %', pctInput('les-roth', LES.roth, function (n) { LES.roth = n; }))]));
    root.appendChild(change);
    if (r.bah || r.bas) root.appendChild(h('p', { 'class': 'hint', text: 'Base pay, BAH and BAS get their own lines under this pay, in place of any pieces already there.' }));
    root.appendChild(h('div', { 'class': 'form-actions' }, [
      h('button', { 'class': 'btn', type: 'button', text: 'Save pay and TSP', 'data-busy-label': 'Saving…', onclick: saveLes }),
      h('button', { 'class': 'btn ghost', type: 'button', text: 'Pick another file', onclick: function () { LES.read = null; drawLes(); } })]));
    root.appendChild(msg);
  }
  function saveLes() {
    var inc = S.incomes.filter(function (i) { return i.id === LES.income; })[0];
    var each = Math.round((LES.mid + LES.eom) / 2);
    var pay = { name: inc ? inc.name : 'Military pay', amount: each, schedule: 'semimonthly', day1: 1, day2: 15, anchor: null,
      varies: LES.mid !== LES.eom, hourly_rate: 0, shift_hours: 0, keep_pct: inc ? inc.keep_pct : 0 };
    var tspRow = S.retirement.filter(function (a) { return /\btsp\b/i.test(a.name); })[0];
    var tsp = { name: tspRow ? tspRow.name : 'TSP', balance: tspRow ? tspRow.balance : 0, base_pay: LES.base, pct: LES.tsp + LES.roth,
      monthly: 0, match: tspRow ? tspRow.match : 'none', match_pct: tspRow ? tspRow.match_pct : 0 };
    var said = lesChange(), r = LES.read;
    var parts = [['Base pay', LES.base], ['BAH', r.bah], ['BAS', r.bas], ['Other pay', r.other_entitlements]].filter(function (x) { return x[1]; });
    api(inc ? 'PUT' : 'POST', '/api/incomes' + (inc ? '/' + inc.id : ''), pay)
      .then(function (made) { return parts.length ? api('PUT', '/api/incomes/' + (inc ? inc.id : made.id) + '/parts', { parts: parts }) : null; })
      .then(function () { return api(tspRow ? 'PUT' : 'POST', '/api/retirement' + (tspRow ? '/' + tspRow.id : ''), tsp); })
      .then(function () { closeLes(); return load(); })
      .then(function () { notice(said.replace(/^Adds /, 'Added ').replace(/ goes from /, ' went from ').replace(/ stays at /, ' is still ') + ' TSP is set to ' + ((LES.tsp + LES.roth) / 100) + '% of base pay.'); })
      .catch(function (e) { lesMsg(plain(e), true); });
  }
