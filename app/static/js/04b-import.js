  /* ---------- import a bank file ---------- */
  /* Pick the account and the CSV file your bank gave you. The server reads it and shows what an
     import would add, with rows already here marked, and nothing saved yet. If it can't tell which
     column is which, you pick them; each account remembers that for its next file. */
  var IMP = { text: null, name: '', acct: null, cols: null, neg: null, two: false, preview: null };
  var IMP_MAX = 5 * 1024 * 1024;
  function importAccounts() { return S.accounts.filter(function (a) { return a.kind !== 'emergency' && a.kind !== 'hysa'; }); }
  function openImport() {
    var list = importAccounts();
    IMP = { text: null, name: '', acct: null, cols: null, neg: null, two: false, preview: null };
    var last = +recall(LAST_CARD);
    IMP.acct = list.some(function (a) { return a.id === last; }) ? last : (list[0] || {}).id || null;
    drawImport();
    var d = $('importSheet'); if (!d.open) d.showModal();
  }
  function closeImport() { var d = $('importSheet'); if (d.open) d.close(); }
  function importBody(withCols) {
    var b = { account_id: IMP.acct, csv: IMP.text, file_name: IMP.name.slice(0, 120) || null };
    if (withCols && IMP.cols) b.columns = IMP.cols;
    if (IMP.neg !== null) b.negative_is_spend = IMP.neg;
    return b;
  }
  function previewImport(withCols) {
    var msg = $('imp-msg');
    if (msg) setMsgEl(msg, 'Reading the file…', false);
    return api('POST', '/api/import/preview', importBody(withCols)).then(function (p) {
      IMP.preview = p;
      if (p.columns) { IMP.cols = p.columns; IMP.two = !p.columns.amount; }
      IMP.neg = p.negative_is_spend;
      drawImport();
    }).catch(function (e) {
      IMP.preview = null; drawImport();
      setMsgEl($('imp-msg'), plain(e), true);
    });
  }
  function pickFile(input) {
    var f = input.files && input.files[0];
    if (!f) return;
    if (f.size > IMP_MAX) { setMsgEl($('imp-msg'), 'That file is over 5 MB. Download a shorter date range and try again.', true); return; }
    f.text().then(function (t) {
      IMP.text = t; IMP.name = f.name; IMP.cols = null; IMP.neg = null;
      previewImport(false);
    }, function () { setMsgEl($('imp-msg'), 'Couldn’t read that file. Try downloading it again.', true); });
  }
  function colSelect(id, field, label, optional) {
    var p = IMP.preview, items = [['', optional ? 'None' : 'Pick a column']];
    p.headers.forEach(function (hd) { items.push([hd.name, hd.label + (hd.example ? ' (' + hd.example + ')' : '')]); });
    var sel = selectInput(id, items, (IMP.cols || {})[field] || '', function (v) {
      IMP.cols = Object.assign({}, IMP.cols || {}); IMP.cols[field] = v || null;
      var c = IMP.cols;
      if (c.date && c.description && (IMP.two ? c.debit : c.amount)) previewImport(true);
    }, label);
    return labeled(id, label, sel);
  }
  function columnsBox() {
    var p = IMP.preview, c = IMP.cols || {};
    var two = h('input', { type: 'checkbox', id: 'imp-two', checked: IMP.two });
    two.addEventListener('change', function () {
      IMP.two = two.checked;
      IMP.cols = Object.assign({}, IMP.cols || {});
      if (IMP.two) IMP.cols.amount = null; else { IMP.cols.debit = null; IMP.cols.credit = null; }
      drawImport();
    });
    var fields = [colSelect('imp-date', 'date', 'Date'), colSelect('imp-desc', 'description', 'Store or note')];
    if (IMP.two) fields.push(colSelect('imp-debit', 'debit', 'Money out'), colSelect('imp-credit', 'credit', 'Money in', true));
    else fields.push(colSelect('imp-amt', 'amount', 'Amount'));
    var label = p.needs_columns ? 'Pick the columns' : 'Columns: ' + [c.date, c.description, c.amount || c.debit].map(function (n) {
      var hd = p.headers.filter(function (x) { return x.name === n; })[0]; return hd ? hd.label : n;
    }).join(', ');
    var box = h('details', { 'class': 'imp-cols', open: !!p.needs_columns }, [h('summary', { text: label }),
      p.needs_columns ? h('p', { 'class': 'hint', text: 'This file’s columns have names we don’t know. Pick the ones that hold the date, the store and the amount.' }) : null,
      h('div', { 'class': 'fields' }, fields),
      h('label', { 'class': 'check' }, [two, ' Money out and money in are in two columns'])]);
    if (!IMP.two) {
      var neg = h('input', { type: 'checkbox', id: 'imp-neg', checked: IMP.neg !== false });
      neg.addEventListener('change', function () { IMP.neg = neg.checked; previewImport(!!IMP.cols); });
      box.appendChild(h('label', { 'class': 'check' }, [neg, ' Purchases are negative numbers in this file']));
    }
    return box;
  }
  function drawImport() {
    var root = $('importRoot'); clear(root);
    var list = importAccounts(), p = IMP.preview;
    if (!list.length) {
      root.appendChild(h('p', { 'class': 'hint', text: 'Add a card or bank account in Settings first. Purchases are imported into one of them.' }));
      return;
    }
    var acct = selectInput('imp-acct', list.map(function (a) { return [a.id, a.name]; }), IMP.acct, function (v) {
      IMP.acct = +v; IMP.cols = null; IMP.neg = null;   // each account remembers its own bank's columns
      if (IMP.text) previewImport(false);
    }, 'Import into');
    var file = h('input', { type: 'file', id: 'imp-file', accept: '.csv,text/csv,text/comma-separated-values,application/vnd.ms-excel' });
    file.addEventListener('change', function () { pickFile(file); });
    root.appendChild(h('div', { 'class': 'imp-pick' }, [
      labeled('imp-acct', 'Import into', acct),
      labeled('imp-file', IMP.name ? 'Bank file (' + IMP.name + ')' : 'Bank file', file,
        'Download it from your bank’s website as CSV. Nothing is saved until you press Import.')
    ]));
    root.appendChild(h('p', { 'class': 'status', id: 'imp-msg', role: 'status', 'aria-live': 'polite' }));
    if (!p) { if (!IMP.text) recentImports(root); return; }
    if (p.how === 'saved') root.appendChild(h('p', { 'class': 'hint', text: 'Using the columns from your last ' + ((S.acctMap[IMP.acct] || {}).name || '') + ' import.' }));
    root.appendChild(columnsBox());
    if (p.needs_columns) return;

    var bits = [p.new + (p.new === 1 ? ' new purchase' : ' new purchases')];
    if (p.duplicates) bits.push(p.duplicates + ' already here will be skipped');
    root.appendChild(h('p', { 'class': 'imp-sum', role: 'status', text: bits.join('. ') + '.' }));
    if (p.new) root.appendChild(h('p', { 'class': 'hint money', text: money(p.spent) + ' spent' + (p.back ? ' · ' + money(p.back) + ' back or paid in' : '') +
      (p.months.length ? ' · ' + p.months.map(function (m) { return monthName(m) + ' ' + m.slice(0, 4); }).join(', ') : '') }));
    if (p.back_count > p.spent_count && IMP.neg !== null && !IMP.two)
      root.appendChild(h('p', { 'class': 'hint', text: 'Most rows look like money coming in. If they’re really purchases, change the box about negative numbers.' }));
    if (p.error_count) root.appendChild(h('details', { 'class': 'imp-errs' }, [
      h('summary', { text: p.error_count + (p.error_count === 1 ? ' line couldn’t be read and will be left out' : ' lines couldn’t be read and will be left out') }),
      h('ul', {}, p.errors.map(function (e) { return h('li', { text: e }); }))]));
    var ul = h('ul', { 'class': 'imp-rows txlist num', 'aria-label': 'What the file holds' });
    p.rows.forEach(function (r) {
      ul.appendChild(h('li', { 'class': 'imp-row' + (r.have ? ' have' : '') }, [
        h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: r.description }),
          h('span', { 'class': 'tx-sub' }, [dayLabel(r.date)].concat(r.have ? [' · ', h('span', { 'class': 'imp-have', text: 'Already here' })] : []))]),
        h('span', { 'class': 'tx-amt money' + (r.amount < 0 ? ' pos' : ''), text: txAmount(r.amount) })]));
    });
    root.appendChild(ul);
    if (p.count > p.rows.length) root.appendChild(h('p', { 'class': 'hint', text: 'Showing the first ' + p.rows.length + ' of ' + p.count + ' rows.' }));
    root.appendChild(h('div', { 'class': 'imp-go' }, [
      h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: closeImport }),
      h('button', { 'class': 'btn', type: 'button', id: 'imp-go', 'data-busy-label': 'Importing…', disabled: !p.new,
        text: p.new ? 'Import ' + p.new + (p.new === 1 ? ' purchase' : ' purchases') : 'Nothing new to import', onclick: runImport })]));
  }
  function runImport() {
    var name = (S.acctMap[IMP.acct] || {}).name || 'your account';
    api('POST', '/api/import', importBody(!!IMP.cols)).then(function (r) {
      closeImport();
      remember(LAST_CARD, String(IMP.acct));
      // Show the purchases that came in: stay on this month if any landed here, else go to the newest month they're in
      var go = r.months.length && r.months.indexOf(month) < 0 ? r.months[r.months.length - 1] : null;
      return load().then(function () {
        if (go) setMonth(go);
        var sub = (go ? 'Showing ' + monthName(go) + '. ' : '') + (r.skipped ? r.skipped + ' already here, skipped.' : '');
        toast('Added ' + r.added + (r.added === 1 ? ' purchase' : ' purchases') + ' to ' + name + '.', r.import_id ? 'Undo' : null,
          r.import_id ? function () { undoImport(r.import_id); } : null, sub.trim());
      });
    }).catch(function (e) { setMsgEl($('imp-msg'), plain(e), true); });
  }
  /* ---------- undo an import ---------- */
  /* An import can be taken back as a whole: every purchase it added goes, even ones changed or
     split since. Importing the same file again brings them back. The last few are listed in the
     sheet until a file is picked. */
  function undoImport(id) {
    api('DELETE', '/api/imports/' + id).then(function (r) {
      return load().then(function () { toast('Removed ' + r.removed + (r.removed === 1 ? ' purchase.' : ' purchases.'), null, null, 'Import the file again to bring them back.'); });
    }).catch(showError);
  }
  function importDay(stamp) {   // created_at is UTC "YYYY-MM-DD HH:MM:SS"
    var d = new Date(String(stamp).replace(' ', 'T') + 'Z');
    return isNaN(d) ? '' : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }
  function recentImports(root) {
    var box = root.appendChild(h('div', { 'class': 'imp-recent' }));
    api('GET', '/api/imports').then(function (res) {
      var list = res.imports || [];
      if (!list.length || !box.isConnected) return;
      box.appendChild(h('h3', { 'class': 'imp-recent-h', text: 'Recent imports' }));
      var ul = box.appendChild(h('ul', { 'class': 'imp-recent-list' }));
      list.forEach(function (it) {
        var acct = (S.acctMap[it.account_id] || {}).name || 'An account';
        var what = it.still_here + (it.still_here === 1 ? ' purchase' : ' purchases');
        ul.appendChild(h('li', { 'class': 'imp-recent-row' }, [
          h('span', { 'class': 'tx-main' }, [h('span', { 'class': 'tx-name', text: it.file_name || acct }),
            h('span', { 'class': 'tx-sub', text: [importDay(it.created_at), acct, what].filter(Boolean).join(' \u00b7 ') })]),
          h('button', { 'class': 'btn ghost small', type: 'button', text: 'Undo', 'aria-label': 'Undo the import of ' + (it.file_name || acct), onclick: function () {
            ask({ title: 'Undo this import?', text: 'This removes the ' + what + ' it added to ' + acct + ', including any you changed or split since. Importing the file again brings them back.',
              yes: 'Remove ' + what, no: 'Keep them', danger: true }).then(function (yes) {
              if (!yes) return;
              api('DELETE', '/api/imports/' + it.id).then(function (r) {
                return load().then(function () { drawImport(); toast('Removed ' + r.removed + (r.removed === 1 ? ' purchase.' : ' purchases.')); });
              }).catch(showError);
            });
          } })]));
      });
    }).catch(function () { /* the list is a nice-to-have; the import still works without it */ });
  }
