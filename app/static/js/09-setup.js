  /* ---------- setup ---------- */
  /* A card shows a plain read-only view. The pencil opens the editors; Done goes back. Which
     cards are open is kept across re-renders, so saving a field doesn't close the editor. */
  var EDITING = {};
  function editButton(key, label) {
    var on = !!EDITING[key];
    var b = h('button', { 'class': 'btn ghost small editbtn', type: 'button', id: 'edit-' + key, 'aria-pressed': on ? 'true' : 'false',
      'aria-label': (on ? 'Done editing ' : 'Edit ') + label }, on ? ['Done'] : [pencilIcon(), 'Edit']);
    b.addEventListener('click', function () { EDITING[key] = !on; POP = 'card-' + key; render(); if ($('edit-' + key)) $('edit-' + key).focus(); });
    return b;
  }
  // An empty list says what goes there and has its own Add button, which opens the card's Edit.
  function emptyNote(tag, text, label, key) {
    return h(tag, { 'class': 'empty empty-note' }, [h('span', { text: text }),
      h('button', { 'class': 'btn small', type: 'button', text: label, onclick: function () { var e = $('edit-' + key); if (e) e.click(); } })]);
  }
  function pencilIcon() {
    var svg = s('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
    svg.appendChild(s('path', { d: 'M12 20h9' })); svg.appendChild(s('path', { d: 'M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z' }));
    return svg;
  }
  function viewList(rows, total) {
    var dl = h('dl', { 'class': 'ledger num' });
    rows.forEach(function (r) { dl.appendChild(h('div', { 'class': r[2] || '' }, [h('dt', {}, [r[0]]), h('dd', { text: r[1] })])); });
    if (total) dl.appendChild(h('div', { 'class': 'strong' }, [h('dt', { text: total[0] }), h('dd', { text: total[1] })]));
    return dl;
  }
  /* Pay this month: one line per payday from the pay schedule, each with a Got paid button that
     logs the real amount. By-the-job pay gets a Log a payment button. Pay typed into the old
     two paycheck boxes still counts and shows as entered by hand. */
  /* Income: one line per pay source, and a short form that only asks what fits the pay type. */
  var INCOME_FORM = null;   // null, 'new', or the id being edited
  function incomeCard() {
    var box = h('div', { 'class': 'incomes' });
    if (S.incomes.length) {
      var ul = h('ul', { 'class': 'paydays num' });
      S.incomes.forEach(function (i) {
        if (INCOME_FORM === i.id) { ul.appendChild(h('li', { 'class': 'payday form-row' }, [payForm(i)])); return; }
        ul.appendChild(h('li', { 'class': 'payday' }, [
          h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: i.name }), h('span', { 'class': 'hint', text: scheduleText(i) })]),
          h('span', { 'class': 'pd-log' }, [h('span', { 'class': 'money', text: money(i.amount) }),
            h('button', { 'class': 'btn ghost small', type: 'button', text: 'Edit', onclick: function () { INCOME_FORM = i.id; renderView('view-setup'); } }),
            rmButton(i.name, '/api/incomes/' + i.id)])
        ]));
        ul.appendChild(payPieces(i));
      });
      box.appendChild(ul);
      box.appendChild(h('p', { 'class': 'hint money', text: 'About ' + money(S.incomes.reduce(function (a, i) { return a + Math.round(i.amount * PER_MONTH[i.schedule]); }, 0)) + ' a month.' }));
    }
    if (INCOME_FORM === 'new') box.appendChild(payForm(null));
    else box.appendChild(h('button', { 'class': S.incomes.length ? 'btn ghost' : 'btn', type: 'button', id: 'addPayBtn', text: S.incomes.length ? '+ Add another' : '+ Add pay',
      onclick: function () { INCOME_FORM = 'new'; renderView('view-setup'); var f = $('pf-name'); if (f) f.focus(); } }));
    if (SESSION.user.role !== 'viewer' && INCOME_FORM !== 'new') box.appendChild(h('button', { 'class': 'btn ghost', type: 'button', id: 'lesBtn', text: 'Read my LES', onclick: openLes }));
    return box;
  }
  /* What a paycheck is made of: base pay, BAH, BAS, by the month and before taxes. Only to look at. */
  var PIECES = null;   // the pay whose pieces are being edited
  function payPieces(i) {
    var parts = S.pay_parts.filter(function (p) { return p.income_id === i.id; }), li = h('li', { 'class': 'pay-pieces' });
    function show(on) { PIECES = on ? i.id : null; renderView('view-setup'); }
    if (PIECES === i.id) {
      li.appendChild(h('p', { 'class': 'hint', text: 'A month, before taxes, as on your LES. Your budget still goes by the ' + money(i.amount) + ' that lands.' }));
      li.appendChild(planTable('pay_parts', parts, [['name', 'Piece', 'text'], ['amount', 'A month', 'money']], { amount: 0, income_id: i.id }, 'Add'));
      li.appendChild(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Done', onclick: function () { show(false); } }));
      return li;
    }
    if (!parts.length) {
      li.appendChild(h('button', { 'class': 'linkbtn small', type: 'button', text: 'Show base pay, BAH and BAS on their own lines', 'aria-label': 'Show base pay, BAH and BAS for ' + i.name, onclick: function () {
        api('PUT', '/api/incomes/' + i.id + '/parts', { parts: [['Base pay', 0], ['BAH', 0], ['BAS', 0]] }).then(load).then(function () { show(true); }).catch(showError); } }));
      return li;
    }
    var gross = parts.reduce(function (n, p) { return n + p.amount; }, 0), net = Math.round(i.amount * PER_MONTH[i.schedule]);
    var rows = parts.map(function (p) { return [p.name, money(p.amount)]; });
    if (gross) rows.push(['Before taxes', money(gross)]);
    if (gross > net && net) rows.push(['Taxes, TSP and the rest', '\u2212' + money(gross - net)]);
    li.appendChild(viewList(rows, net ? ['Lands in a month', money(net)] : null));
    li.appendChild(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Edit pieces', 'aria-label': 'Edit the pieces of ' + i.name, onclick: function () { show(true); } }));
    return li;
  }
  function payForm(inc) {
    var v = inc ? { name: inc.name, amount: inc.amount, schedule: inc.schedule, day1: inc.day1, day2: inc.day2 || 15, anchor: inc.anchor, varies: !!inc.varies,
        hourly: !!inc.hourly_rate, rate: inc.hourly_rate, shift: inc.shift_hours, keep: inc.keep_pct }
      : { name: 'Pay', amount: 0, schedule: 'semimonthly', day1: 1, day2: 15, anchor: null, varies: false, hourly: false, rate: 0, shift: 0, keep: 0 };
    var hourlyBox = h('div', { 'class': 'hourly' });
    // Paid by the hour: rate, usual shift, and what share is left after taxes
    function drawHourly() {
      clear(hourlyBox);
      if (v.schedule === 'irregular') return;
      hourlyBox.appendChild(h('label', { 'class': 'check' }, [checkInput('pf-hourly', v.hourly, function (x) { v.hourly = x; if (x) v.varies = true; drawHourly(); drawExtra(); }, 'Paid by the hour'), ' Paid by the hour']));
      if (!v.hourly) return;
      var rate = h('input', { 'class': 'cell', type: 'text', id: 'pf-rate', inputmode: 'decimal', value: v.rate ? toInput(v.rate) : '', placeholder: '0.00' });
      rate.addEventListener('input', function () { v.rate = toCents(rate.value.replace(/[$,]/g, '')); });
      var shift = h('input', { 'class': 'cell', type: 'text', id: 'pf-shift', inputmode: 'decimal', 'data-plain': true, value: v.shift ? String(v.shift / 100) : '', placeholder: '6' });
      shift.addEventListener('input', function () { v.shift = Math.round(parseFloat(shift.value) * 100); });
      var gross = h('input', { 'class': 'cell', type: 'text', id: 'pf-gross', inputmode: 'decimal', placeholder: 'Gross pay' , 'aria-label': 'Gross pay on a paystub' });
      var net = h('input', { 'class': 'cell', type: 'text', id: 'pf-net', inputmode: 'decimal', placeholder: 'Take-home', 'aria-label': 'Take-home pay on a paystub' });
      var keepNote = h('p', { 'class': 'hint' });
      function showKeep() {
        var g = toCents(gross.value.replace(/[$,]/g, '')), n2 = toCents(net.value.replace(/[$,]/g, ''));
        if (g > 0 && n2 > 0 && n2 <= g) v.keep = Math.round(n2 * 10000 / g);
        keepNote.textContent = v.keep ? 'You keep about ' + Math.round(v.keep / 100) + '% of your pay after taxes.'
          : 'Until you add a paystub, the app guesses you keep about 92%. That\u2019s what\u2019s left after Social Security and Medicare.';
      }
      gross.addEventListener('input', showKeep); net.addEventListener('input', showKeep); showKeep();
      hourlyBox.appendChild(h('div', { 'class': 'fields' }, [labeled('pf-rate', 'Pay an hour, before taxes', rate), labeled('pf-shift', 'Usual hours a shift', shift)]));
      hourlyBox.appendChild(h('div', { 'class': 'paystub' }, [h('p', { 'class': 'paystub-head', text: 'From one real paystub (optional)' }),
        h('div', { 'class': 'fields' }, [labeled('pf-gross', 'Gross pay', gross), labeled('pf-net', 'Take-home pay', net)]), keepNote,
        h('p', { 'class': 'hint', text: 'Each paycheck you log after typing its hours makes this more accurate.' })]));
    }
    var form = h('div', { 'class': 'payform' }), extra = h('div', { 'class': 'fields' });
    var name = h('input', { type: 'text', id: 'pf-name', maxlength: '60', value: v.name });
    var freq = selectInput('pf-freq', SCHEDULES, v.schedule, function (x) { v.schedule = x; drawExtra(); drawHourly(); }, 'How often');
    var amt = h('input', { 'class': 'cell', type: 'text', id: 'pf-amt', inputmode: 'decimal', value: v.amount ? toInput(v.amount) : '' });
    var amtLabel = h('label', { 'for': 'pf-amt' });
    function drawExtra() {
      clear(extra);
      amtLabel.textContent = v.schedule === 'irregular' ? 'A slow month, after taxes' : v.hourly ? 'A typical paycheck, after taxes' : v.schedule === 'monthly' ? 'The paycheck, after taxes' : 'Each paycheck, after taxes';
      if (v.schedule === 'semimonthly') { extra.appendChild(labeled('pf-d1', 'First payday', dayInput('pf-d1', v.day1, function (n) { v.day1 = n; }, 'First payday')));
        extra.appendChild(labeled('pf-d2', 'Second payday', dayInput('pf-d2', v.day2, function (n) { v.day2 = n; }, 'Second payday'))); }
      if (v.schedule === 'monthly') extra.appendChild(labeled('pf-d1', 'Payday', dayInput('pf-d1', v.day1, function (n) { v.day1 = n; }, 'Payday')));
      if (v.schedule === 'weekly' || v.schedule === 'biweekly') {
        var dow = v.anchor ? new Date(v.anchor + 'T12:00:00').getDay() : 5;
        if (!v.anchor) v.anchor = nextDow(dow, 0);
        var wk = selectInput('pf-week', weekChoices(dow), anchorChoice(v.anchor, dow), function (x) { v.anchor = x; }, 'Next payday');
        extra.appendChild(h('div', {}, [h('label', { 'for': 'pf-dow', text: 'Payday' }), selectInput('pf-dow', [1, 2, 3, 4, 5, 6, 0].map(function (d) { return [d, DOW[d]]; }), dow, function (x) {
          clear(wk); weekChoices(+x).forEach(function (c) { wk.appendChild(opt(c[0], c[1])); }); v.anchor = wk.value; }, 'Payday')]));
        if (v.schedule === 'biweekly') extra.appendChild(h('div', {}, [h('label', { 'for': 'pf-week', text: 'Next payday' }), wk]));
      }
      if (v.schedule !== 'irregular' && !v.hourly) extra.appendChild(h('div', { 'class': 'q-next' }, [h('label', { 'class': 'check' }, [checkInput('pf-varies', v.varies, function (x) { v.varies = x; }, 'Amount changes'), ' The amount changes from check to check'])]));
      else if (v.schedule === 'irregular') extra.appendChild(h('p', { 'class': 'hint', text: 'When you get paid, add it with + and pick Income.' }));
    }
    drawExtra(); drawHourly();
    form.appendChild(h('div', { 'class': 'fields' }, [labeled('pf-name', 'Name', name), h('div', {}, [h('label', { 'for': 'pf-freq', text: 'How often' }), freq]), h('div', {}, [amtLabel, amt])]));
    form.appendChild(extra);
    form.appendChild(hourlyBox);
    form.appendChild(h('div', { 'class': 'form-actions' }, [
      h('button', { 'class': 'btn', type: 'button', text: inc ? 'Save' : 'Add pay', onclick: function () {
        var n = toCents(amt.value.replace(/[$,]/g, ''));
        if (!name.value.trim() || !isFinite(n) || n < 0) return showError(new Error('Give it a name and an amount.'));
        var hourly = v.hourly && v.schedule !== 'irregular';
        if (hourly && !(v.rate > 0)) return showError(new Error('Type your pay an hour.'));
        if (hourly && !(v.shift > 0 && v.shift <= 2400)) return showError(new Error('Type your usual hours a shift, like 6 or 7.5.'));
        var body = { name: name.value.trim(), amount: n, schedule: v.schedule, day1: v.day1 || 1, day2: v.schedule === 'semimonthly' ? v.day2 : null,
          anchor: (v.schedule === 'weekly' || v.schedule === 'biweekly') ? v.anchor : null, varies: v.schedule !== 'irregular' && (!!v.varies || hourly),
          hourly_rate: hourly ? v.rate : 0, shift_hours: hourly ? v.shift : 0, keep_pct: v.keep || 0 };
        INCOME_FORM = null;
        save(inc ? 'PUT' : 'POST', '/api/incomes' + (inc ? '/' + inc.id : ''), body);
      } }),
      h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { INCOME_FORM = null; renderView('view-setup'); } })
    ]));
    return form;
  }

  /* Work out an hourly paycheck: days worked x hours a day, give or take, less taxes. */
  var WORK_OPEN = null;
  function hoursText(hundredths) { var x = hundredths / 100; return (Math.round(x * 100) / 100) + (x === 1 ? ' hour' : ' hours'); }
  function workItOut(inc, p, byDay) {
    // the total for the pay period, the way a paystub shows it. "Each day" is there for anyone who
    // keeps track shift by shift: one box per day, each starting at the usual shift.
    var had = p.estimate ? p.estimate.shifts : [];
    if (byDay === undefined) byDay = had.length > 1;
    var start = byDay ? (had.length ? had : [inc.shift_hours]) : [had.reduce(function (a, x) { return a + x; }, 0)];
    var max = byDay ? 2400 : 20000;
    var list = h('div', { 'class': 'wk-days' }), out = h('div', { 'class': 'wk-out', 'aria-live': 'polite' }), n = 0;
    function boxes() { return [].slice.call(list.querySelectorAll('input')); }
    function read() { return boxes().map(function (b) { return Math.max(0, Math.min(max, Math.round((parseFloat(b.value) || 0) * 100))); }).filter(function (x) { return x > 0; }); }
    function show() {   // same math as the server: hours past 40 a week are time and a half
      var sh = read(), weeks = { weekly: 1, biweekly: 2, semimonthly: 52 / 24, monthly: 52 / 12 }[inc.schedule] || 1;
      var hrs = sh.reduce(function (a, x) { return a + x; }, 0), over = Math.max(0, hrs - Math.round(4000 * weeks));
      var gross = Math.round(inc.hourly_rate * (hrs + over / 2) / 100), net = Math.round(gross * inc.keep / 10000);
      clear(out);
      if (!hrs) return;
      out.appendChild(h('p', { 'class': 'wk-net money' }, ['About ', h('strong', { text: money(net) }), ' take-home']));
      out.appendChild(h('p', { 'class': 'hint money', text: (byDay ? sh.length + (sh.length === 1 ? ' day, ' : ' days, ') : '') + hoursText(hrs) + ' \u00d7 ' + money(inc.hourly_rate) +
        (over ? ' (' + hoursText(over) + ' at time and a half)' : '') + ' = ' + money(gross) + ' before taxes. You keep about ' + Math.round(inc.keep / 100) + '%.' }));
    }
    function addDay(hundredths, focus) {
      var k = ++n, id = 'wk-day-' + k;
      var inp = h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', 'data-plain': true, value: hundredths ? String(hundredths / 100) : '',
        'aria-label': byDay ? 'Hours on day ' + (boxes().length + 1) : 'Hours this pay period' });
      inp.addEventListener('input', show);
      var row = h('div', { 'class': 'wk-day' }, [inp, h('span', { 'class': 'wk-unit', text: 'hrs' }),
        byDay ? h('button', { 'class': 'split-x', type: 'button', 'aria-label': 'Remove this day', text: '\u00d7', onclick: function () { row.remove(); show(); } }) : null]);
      list.appendChild(row);
      if (focus) { inp.focus(); inp.select(); }
      show();
    }
    start.forEach(function (x) { addDay(x); });
    var box = h('div', { 'class': 'pd-calc' });
    function swap() { box.replaceWith(workItOut(inc, p, !byDay)); }
    [h('p', { 'class': 'wk-head', text: byDay ? 'Hours each day you worked' : 'Hours this pay period' }),
      list,
      byDay ? h('button', { 'class': 'linkbtn small', type: 'button', id: 'wk-add', text: '+ Add a day', onclick: function () { addDay(inc.shift_hours, true); } }) : null,
      h('button', { 'class': 'linkbtn small', type: 'button', text: byDay ? 'Type the total instead' : 'Enter each day instead', onclick: swap }),
      out,
      h('div', { 'class': 'form-actions' }, [
        h('button', { 'class': 'btn', type: 'button', text: 'Save', onclick: function () {
          var sh = read();
          if (!sh.length) return showError(new Error(byDay ? 'Add the hours for each day you worked.' : 'Type the hours you worked this pay period.'));
          WORK_OPEN = null; delete PAY.mode[payKey(p)];
          api('PUT', '/api/paychecks', { income_id: inc.id, payday: p.date, shifts: sh }).then(function (r) {
            return load().then(function () { toast('About ' + money(r.net) + ' take-home on ' + shortDate(p.date) + '.'); });
          }).catch(showError);
        } }),
        p.estimate ? h('button', { 'class': 'btn ghost', type: 'button', text: 'Clear hours', onclick: function () {
          WORK_OPEN = null; save('DELETE', '/api/paychecks/' + inc.id + '/' + p.date); } }) : null
      ])].forEach(function (x) { if (x) box.appendChild(x); });
    return box;
  }

  function payCard(mv, putMonth, mField) {
    var box = h('div', { 'class': 'paycard' }), got = S.overview.logged || S.overview.received || [], used = {};
    function logged(name, date) {
      var r = got.filter(function (x) { return !used[x.id] && (x.payday || x.date) === date && x.source === name; })[0];
      if (r) used[r.id] = true;
      return r;
    }
    if (!S.incomes.length) {
      box.appendChild(h('div', { 'class': 'inline-form' }, [h('button', { 'class': 'btn', type: 'button', text: 'Set up how I get paid', onclick: function () {
        INCOME_FORM = 'new'; renderView('view-setup'); var c = $('card-income'); if (c) c.scrollIntoView({ block: 'start' }); var f = $('pf-name'); if (f) f.focus(); } })]));
      box.appendChild(h('p', { 'class': 'hint', text: 'Set your pay schedule and your paydays show up on their own. Or skip it and type this month’s total below.' }));
      box.appendChild(h('div', { 'class': 'fields' }, [mField('m-p1', 'Pay this month', mv.paycheck1 !== null || mv.paycheck2 !== null ? (mv.paycheck1 || 0) + (mv.paycheck2 || 0) : null, function (n) {
        api('PUT', '/api/months/' + month, { paycheck1: n, paycheck2: null, checking_start: mv.checking_start }).then(load).catch(showError); }, { nullable: true })]));
    } else {
      var ul = h('ul', { 'class': 'paydays num' }), expected = 0;
      S.paydays.forEach(function (p) {
        var inc = S.incomes.filter(function (i) { return i.name === p.name; })[0] || {}, r = logged(p.name, p.date), id = 'pd-' + p.date + '-' + p.name.replace(/\W/g, '');
        expected += p.amount;
        var right;
        if (r) right = h('span', { 'class': 'pd-got money' }, ['Got ' + money(r.amount) + ' ', h('button', { 'class': 'linkbtn small', type: 'button', text: 'Undo', onclick: function () {
          api('DELETE', '/api/income_log/' + r.id).then(load).catch(showError); } })]);
        else {
          // the same check-in as on payday, so logging pay works one way everywhere
          right = h('span', { 'class': 'pd-log money' }, [h('span', { 'class': 'pd-exp', text: money(p.amount) }),
            h('button', { 'class': 'btn small', type: 'button', id: id, text: 'Got paid', onclick: function () { openPaySheet([p]); } })]);
        }
        var future = p.date > S.today && !r, key = p.income_id + '|' + p.date, hourly = inc.hourly_rate > 0 && !r;
        var note = p.name + (hourly ? (p.estimate ? ', ' + p.estimate.shifts.length + (p.estimate.shifts.length === 1 ? ' day, ' : ' days, ') + hoursText(p.estimate.hours) + ', about ' + money(p.amount) : ', hours not added yet')
          : inc.varies && !r ? ', about ' + money(p.amount) : '') + (future ? ' · coming up' : '');
        var li = h('li', { 'class': 'payday' + (r ? ' got' : '') + (future ? ' future' : '') }, [
          h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: dayLabel(p.date) }), h('span', { 'class': 'hint', text: note }),
            hourly ? h('button', { 'class': 'linkbtn small', type: 'button', id: 'work-' + p.date, 'aria-expanded': WORK_OPEN === key ? 'true' : 'false',
              text: WORK_OPEN === key ? 'Close' : p.estimate ? 'Change hours' : 'Work it out', onclick: function () { WORK_OPEN = WORK_OPEN === key ? null : key; renderView('view-setup'); var f = document.querySelector('.wk-day input'); if (f) f.focus(); } }) : null]),
          right
        ]);
        if (hourly && WORK_OPEN === key) li.appendChild(workItOut(inc, p));
        ul.appendChild(li);
      });
      S.incomes.filter(function (i) { return i.schedule === 'irregular'; }).forEach(function (i) {
        ul.appendChild(h('li', { 'class': 'payday' }, [h('span', { 'class': 'pd-main' }, [h('span', { 'class': 'pd-date', text: i.name }), h('span', { 'class': 'hint', text: 'Paid by the job' })]),
          h('button', { 'class': 'btn small', type: 'button', text: 'Log a payment', onclick: function () { openAdd(); setMode('income'); } })]));
      });
      if (!S.paydays.length && !S.incomes.some(function (i) { return i.schedule === 'irregular'; })) ul.appendChild(h('li', { 'class': 'hint', text: 'No paydays this month from your schedule.' }));
      box.appendChild(ul);
      // logged income that isn't one of the paydays: a bonus, a job, side money
      var extra = got.filter(function (x) { return !used[x.id]; });
      if (extra.length) box.appendChild(h('p', { 'class': 'hint money', text: 'Other income logged: ' + extra.map(function (x) { return (x.source || 'Income') + ' ' + money(x.amount); }).join(', ') + '.' }));
      var hand = (mv.paycheck1 || 0) + (mv.paycheck2 || 0);
      if (hand) box.appendChild(h('p', { 'class': 'hint money' }, ['Also entered by hand for ' + monthName(month) + ': ' + money(hand) + '. ', h('button', { 'class': 'linkbtn small', type: 'button', text: 'Clear it',
        onclick: function () {
          ask({ title: 'Clear the ' + money(hand) + ' typed in by hand?', text: monthName(month) + '\u2019s pay will come from your schedule and the paychecks you log.', yes: 'Clear it', no: 'Keep it' }).then(function (ok) {
            if (ok) api('PUT', '/api/months/' + month, { paycheck1: null, paycheck2: null, checking_start: mv.checking_start }).then(load).catch(showError);
          }); } })]));
      box.appendChild(viewList([['Expected from your schedule', money(expected)]], ['Take-home so far', money(S.overview.take_home)]));
    }
    // This month with no number for the 1st yet (you started mid-month): ask what checking has today.
    var dt = new Date(), now = dt.getFullYear() + "-" + String(dt.getMonth() + 1).padStart(2, '0');
    var chkField = month === now && (mv.checking_start === null || mv.checking_start === undefined)
      ? mField('m-chk', 'Checking balance today', S.settings.checking_now, function (n) { if (n !== null) api('POST', '/api/checkin/' + month, { checking: n }).then(load).catch(showError); },
          { nullable: true, min: -1e9, hint: 'What your bank shows now. Purchases you add from here on come off it.' })
      : mField('m-chk', 'Checking on the 1st', mv.checking_start, function (n) { putMonth('checking_start', n); }, { nullable: true, min: -1e9, hint: 'After you pay off your cards.' });
    box.appendChild(h('div', { 'class': 'fields mt' }, [chkField]));
    return box;
  }

  /* A savings type: the two built in, any you've named before, or Custom to type your own.
     They all work the same; a type of your own is a savings account with your name for it. */
  function savingsTypes() {
    var seen = {}, out = [['hysa', 'Savings account'], ['emergency', 'Emergency fund']];
    savingsAccounts().forEach(function (a) {
      var l = a.kind_label;
      if (l && !seen[l.toLowerCase()]) { seen[l.toLowerCase()] = 1; out.push(['l:' + l, l]); }
    });
    out.push(['custom', 'Custom\u2026']);
    return out;
  }
  function savingsTypePicker(id, value, onPick, aria) {
    var own = h('input', { type: 'text', id: id + '-own', maxlength: '40', placeholder: 'Name it, like Vacation fund', 'aria-label': 'Your own savings type' });
    own.hidden = true;
    var sel = selectInput(id, savingsTypes(), value, function (v) {
      if (v === 'custom') { own.hidden = false; own.focus(); return; }
      own.hidden = true;
      onPick(v.indexOf('l:') === 0 ? 'hysa' : v, v.indexOf('l:') === 0 ? v.slice(2) : null);
    }, aria);
    own.addEventListener('change', function () { var t = own.value.trim(); if (t) onPick('hysa', t); });
    return h('div', { 'class': 'type-pick' }, [sel, own]);
  }
  function readSavingsType(id) {   // [kind, label], or null when Custom was picked but left blank
    var v = $(id).value;
    if (v === 'custom') { var t = $(id + '-own').value.trim(); return t ? ['hysa', t] : null; }
    return v.indexOf('l:') === 0 ? ['hysa', v.slice(2)] : [v, null];
  }

  /* Setup and Settings rows: a colored icon, the name, a one-line summary and a chevron. */
  var ROW_ICONS = {
    pay: [['rect', { x: 2.5, y: 6, width: 19, height: 12, rx: 2 }], ['circle', { cx: 12, cy: 12, r: 2.5 }], ['path', { d: 'M6 9.5v.01M18 14.5v.01' }]],
    categories: [['rect', { x: 3.5, y: 3.5, width: 7, height: 7, rx: 1.5 }], ['rect', { x: 13.5, y: 3.5, width: 7, height: 7, rx: 1.5 }], ['rect', { x: 3.5, y: 13.5, width: 7, height: 7, rx: 1.5 }], ['rect', { x: 13.5, y: 13.5, width: 7, height: 7, rx: 1.5 }]],
    accounts: [['rect', { x: 2.5, y: 5, width: 19, height: 14, rx: 2 }], ['path', { d: 'M2.5 10h19M6.5 15h4' }]],
    savings: [['path', { d: 'm3 17 6-6 4 4 8-8M14 7h7v7' }]],
    rules: [['path', { d: 'M4 20 15 9M17 3v3M15.5 4.5h3M20 9v2M19 10h2M9 3v2M8 4h2' }]],
    lookRoot: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', { d: 'M12 3a9 9 0 0 0 0 18z', fill: 'currentColor' }]],
    prefsRoot: [['path', { d: 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1' }], ['circle', { cx: 15, cy: 6, r: 2 }], ['circle', { cx: 9, cy: 12, r: 2 }], ['circle', { cx: 17, cy: 18, r: 2 }]],
    budgetRoot: [['path', { d: 'M12 2.5v19M16.5 6.5c0-1.7-2-3-4.5-3s-4.5 1.3-4.5 3S9.5 9.6 12 10s4.5 1.5 4.5 3.5-2 3.5-4.5 3.5-4.5-1.5-4.5-3.3' }]],
    accountRoot: [['circle', { cx: 12, cy: 8, r: 4 }], ['path', { d: 'M4 21c0-4 3.6-7 8-7s8 3 8 7' }]],
    alertsRoot: [['path', { d: 'M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 21h4' }]],
    peopleRoot: [['circle', { cx: 9, cy: 8, r: 3.5 }], ['path', { d: 'M2.5 20c0-3.5 2.9-6 6.5-6s6.5 2.5 6.5 6M16 4.5a3.5 3.5 0 0 1 0 7M18 14.2c2.1.7 3.5 2.9 3.5 5.8' }]],
    dataRoot: [['path', { d: 'M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5M4.5 19.5h15' }]]
  };
  function setupRow(id, key, title, sum, onclick) {
    var ic = s('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' });
    (ROW_ICONS[key] || []).forEach(function (p) { ic.appendChild(s(p[0], p[1])); });
    var b = h('button', { type: 'button', 'class': 'setup-row', id: id, 'data-part': key, onclick: onclick }, [
      h('span', { 'class': 'setup-ic' }, [ic]),
      h('span', { 'class': 'setup-main' }, [h('span', { 'class': 'setup-title', text: title }), h('span', { 'class': 'setup-sum money', text: sum })]),
      s('svg', { viewBox: '0 0 24 24', 'class': 'tx-chev', 'aria-hidden': 'true' })]);
    b.lastChild.appendChild(s('path', { d: 'm9 6 6 6-6 6' }));
    return h('li', {}, [b]);
  }

  /* Setup is a short list. Tap a row to open just that part, ready to change. */
  var SETUP_OPEN = null;
  var SETUP_PARTS = [
    ['pay', 'Pay', ['paycard', 'income']], ['categories', 'Categories and limits', ['categories']],
    ['accounts', 'Cards and accounts', ['accounts']], ['savings', 'Savings', ['savings']], ['rules', 'Auto-categorize', ['rules']]];
  function setupSummary(part) {
    var n = function (k, one, many) { return k + ' ' + (k === 1 ? one : many); };
    if (part === 'pay') {
      var inc = S.incomes[0];
      if (!inc) return 'Not set up yet';
      var how = (SCHEDULES.filter(function (x) { return x[0] === inc.schedule; })[0] || [0, ''])[1].replace(' (bi-weekly)', '').replace(' (irregular)', '');
      return how + (inc.schedule === 'irregular' ? '' : ', ' + (inc.varies ? 'about ' : '') + money(inc.amount)) + (S.incomes.length > 1 ? ' + ' + (S.incomes.length - 1) + ' more' : '');
    }
    if (part === 'categories') {
      var cs = S.categories.filter(function (c) { return c.counts; });
      return n(cs.length, 'category', 'categories') + ', ' + money(cs.reduce(function (a, c) { return a + c.monthly_limit; }, 0)) + ' a month';
    }
    if (part === 'accounts') {
      var cards = S.accounts.filter(function (a) { return a.kind === 'credit'; }).length, other = S.accounts.filter(function (a) { return a.kind === 'checking' || a.kind === 'cash'; }).length;
      return n(cards, 'card', 'cards') + ', ' + n(other, 'other account', 'other accounts');
    }
    if (part === 'savings') {
      var pots = savingsAccounts();
      return pots.length ? n(pots.length, 'account', 'accounts') + ', ' + money(pots.reduce(function (a, p) { return a + p.balance; }, 0)) : 'None yet';
    }
    return S.rules.length ? n(S.rules.length, 'rule', 'rules') + ' that sort purchases for you' : 'No rules yet';
  }
  function openSetupPart(key) { SETUP_OPEN = key; renderView('view-setup'); window.scrollTo(0, 0); var b = $('setupBack'); if (b) b.focus(); }
  function renderSetup(t) {
    var root = $('setupRoot'); clear(root);
    $('h-setup').textContent = SETUP_OPEN ? SETUP_PARTS.filter(function (p) { return p[0] === SETUP_OPEN; })[0][1] : 'Setup';
    if (!SETUP_OPEN) {
      var list = h('ul', { 'class': 'setup-list' });
      SETUP_PARTS.forEach(function (p) { list.appendChild(setupRow('setup-' + p[0], p[0], p[1], setupSummary(p[0]), function () { openSetupPart(p[0]); })); });
      root.appendChild(h('section', { 'class': 'panel setup-panel', 'aria-label': 'Setup' }, [list]));
      if (S.settings.onboarded === 2) {   // paused with Finish later: pick up at the same step
        var at = GUIDE_ALL.indexOf(S.settings.guide_step), stepNo = at > 0 ? at + 1 : 1;
        root.insertBefore(h('section', { 'class': 'panel setup-resume', 'aria-label': 'Finish setting up' }, [h('div', { 'class': 'setup-guide' }, [
          h('span', {}, [h('strong', { text: 'Finish setting up' }), h('span', { 'class': 'hint', text: 'You stopped at step ' + stepNo + ' of ' + (GUIDE_ALL.length - 1) + '. Pick up where you left off.' })]),
          h('button', { 'class': 'btn', type: 'button', id: 'guideResume', text: 'Continue', onclick: showGuide })])]), root.firstChild);
      }
      var acts = h('div', { 'class': 'setup-actions' });
      root.appendChild(acts);
      acts.appendChild(h('section', { 'class': 'panel' }, [h('div', { 'class': 'setup-guide' }, [
        h('span', {}, [h('strong', { text: 'Update balances' }), h('span', { 'class': 'hint', text: 'Checking, savings and cards in one go. Handy on the 1st or after a statement.' })]),
        h('button', { 'class': 'btn ghost', type: 'button', id: 'checkin-open', text: 'Update', onclick: openCheckin })])]));
      if (S.settings.onboarded !== 2) acts.appendChild(h('section', { 'class': 'panel' }, [h('div', { 'class': 'setup-guide' }, [
        h('span', {}, [h('strong', { text: 'Setup guide' }), h('span', { 'class': 'hint', text: 'Rebuild your limits from your pay and a starting style. Nothing changes until you press Finish.' })]),
        h('button', { 'class': 'btn ghost', type: 'button', id: 'guideAgain', text: 'Run it', onclick: showGuide })])]));
      return;
    }
    root.appendChild(h('button', { 'class': 'plan-back', type: 'button', id: 'setupBack', text: '\u2039 Setup', onclick: function () { var k = SETUP_OPEN; SETUP_OPEN = null; renderView('view-setup'); var r = $('setup-' + k); if (r) r.focus(); } }));
    var want = SETUP_PARTS.filter(function (p) { return p[0] === SETUP_OPEN; })[0][2];
    function section(title, lede, content, view, key) {
      if (want.indexOf(key) < 0) return;
      view = null;   // an open part is always ready to change
      var editing = !view || EDITING[key];
      var head = want.length > 1 ? h('div', { 'class': 'card-head' }, [h('h2', { text: title })]) : null;   // one card: the page title says it
      var sec = h('section', { 'class': 'panel', id: key ? 'card-' + key : null, 'aria-label': title }, [head]);
      if (editing && lede) sec.appendChild(h('p', { 'class': 'lede', text: lede }));
      sec.appendChild(editing ? content : view);
      root.appendChild(sec);
    }
    var mv = S.month_values, st = S.settings, name = monthName(month);
    function putMonth(k, v) { var b = { paycheck1: mv.paycheck1, paycheck2: mv.paycheck2, checking_start: mv.checking_start }; b[k] = v; save('PUT', '/api/months/' + month, b); }
    function putSettings(k, v) { var b = {}; Object.keys(st).forEach(function (x) { b[x] = st[x]; }); b[k] = v; save('PUT', '/api/settings', b); }
    function mField(id, label, cents, onSet, o) { o = o || {}; return labeled(id, label, moneyInput(id, cents, onSet, o), o.hint); }

    section('Pay in ' + name, S.incomes.length ? 'Your paydays this month, from your pay schedule below. Tap Got paid when a check lands, and fix the amount if it was different.'
      : 'Tell the app how you get paid and your paydays show up here.', payCard(mv, putMonth, mField), null, 'paycard');
    // One row per account: what's in it now, then the goal. Planned savings sits on its own row.
    section('Income', null, incomeCard(), null, 'income');
    var pots = savingsAccounts();
    var potBody = h('tbody');
    pots.forEach(function (a) {
      potBody.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Name' }, [textInput('pot-name-' + a.id, a.name, function (v) { put('accounts', a, { name: v }); }, { aria: 'Savings name' })]),
        h('td', { 'data-label': 'Type' }, [savingsTypePicker('pot-kind-' + a.id, a.kind_label ? 'l:' + a.kind_label : a.kind, function (k, l) { put('accounts', a, { kind: k, kind_label: l }); }, a.name + ' type')]),
        h('td', { 'data-label': 'In it now' }, [moneyInput('pot-bal-' + a.id, a.balance, function (n) { put('accounts', a, { balance: n }); }, { aria: a.name + ' balance', cls: 'w-amt' })]),
        h('td', { 'data-label': 'Goal' }, [moneyInput('pot-goal-' + a.id, a.goal, function (n) { put('accounts', a, { goal: n }); }, { aria: a.name + ' goal', cls: 'w-amt' })]),
        h('td', {}, [rmButton(a.name, '/api/accounts/' + a.id)])
      ]));
    });
    var pn = h('input', { type: 'text', id: 'pot-new-name', maxlength: '60', placeholder: 'e.g. High-yield savings', 'aria-label': 'New savings name' });
    var pk = savingsTypePicker('pot-new-kind', 'hysa', function () {}, 'New savings type');
    var pb = h('input', { 'class': 'cell w-amt', type: 'text', id: 'pot-new-bal', inputmode: 'decimal', 'aria-label': 'In it now' });
    var pg = h('input', { 'class': 'cell w-amt', type: 'text', id: 'pot-new-goal', inputmode: 'decimal', 'aria-label': 'Goal' });
    potBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}, [pn]), h('td', {}, [pk]), h('td', {}, [pb]), h('td', {}, [pg]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', text: 'Add', onclick: function () {
        var b = pb.value.trim() ? toCents(pb.value.replace(/[$,]/g, '')) : 0, gl = pg.value.trim() ? toCents(pg.value.replace(/[$,]/g, '')) : 0;
        var ty = readSavingsType('pot-new-kind');
        if (!pn.value.trim() || !isFinite(b) || !isFinite(gl)) return showError(new Error('A savings account needs a name. Balance and goal are optional.'));
        if (!ty) return showError(new Error('Type a name for your own savings type, or pick one from the list.'));
        save('POST', '/api/accounts', { name: pn.value.trim(), kind: ty[0], kind_label: ty[1], csv_negative_is_spend: true, balance: b, goal: gl });
      } })])]));
    section('Savings', 'What\u2019s in each savings account, with an optional goal. If you buy something with savings, it comes out of that account and doesn\u2019t count against your monthly budget.',
      h('div', {}, [h('table', { 'class': 'tbl num' }, [h('thead', {}, [h('tr', {}, [h('th', { text: 'Name' }), h('th', { text: 'Type' }), h('th', { text: 'In it now' }), h('th', { text: 'Goal' }),
        h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), potBody]),
        h('div', { 'class': 'fields mt' }, [mField('s-plan', 'Planned savings each month', st.plan, function (n) { putSettings('plan', n); })])]),
      h('div', {}, [pots.length ? viewList(pots.map(function (a) { return [a.name, money(a.balance) + (a.goal ? ' of ' + money(a.goal) : '')]; })) : h('p', { 'class': 'hint', text: 'No savings accounts yet. Press Edit to add one, like a high-yield account or an emergency fund.' }),
        viewList([['Planned savings each month', money(st.plan)]])]), 'savings');

    // categories: one card each. Name, the limit with - and + buttons, and two switches.
    var catBody = h('div', { 'class': 'cat-cards' }), STEP = 1000;   // the buttons move the limit $10 at a time
    S.categories.forEach(function (c) {
      var dot = h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' }); if (c.counts) dot.style.background = 'var(' + catVar(c.id) + ')';
      var lim = moneyInput('cat-lim-' + c.id, c.monthly_limit, function (n) { put('categories', c, { monthly_limit: n }); }, { aria: c.name + ' monthly limit', cls: 'cat-lim' });
      function nudge(d) { return function () { var n = Math.max(0, (toCents(lim.value) || 0) + d); put('categories', c, { monthly_limit: n }); }; }
      function pill(id, on, label, info, change) {
        return h('span', { 'class': 'cat-pill-wrap' }, [h('button', { 'class': 'cat-pill', type: 'button', id: id, 'aria-pressed': on ? 'true' : 'false',
          onclick: function () { change(!on); } }, [on ? '✓ ' : '', label]), info ? infoBtn(info) : null]);
      }
      catBody.appendChild(h('div', { 'class': 'cat-card', 'data-id': c.id }, [
        h('div', { 'class': 'cat-top' }, [dot,
          textInput('cat-name-' + c.id, c.name, function (v) { put('categories', c, { name: v }); }, { aria: 'Category name' }),
          rmButton(c.name, '/api/categories/' + c.id),
          h('button', { 'class': 'grip', type: 'button', id: 'grip-categories-' + c.id, 'data-id': c.id, 'aria-label': 'Move ' + c.name + '. Drag, or use the up and down arrow keys.' }, [gripIcon()])]),
        !c.counts ? null : h('div', { 'class': 'cat-limit' }, [h('label', { 'for': 'cat-lim-' + c.id, text: 'Monthly limit' }),
          h('div', { 'class': 'stepper' }, [
            h('button', { 'class': 'step-btn', type: 'button', text: '−', 'aria-label': 'Lower the ' + c.name + ' limit by ' + money(STEP), onclick: nudge(-STEP) }), lim,
            h('button', { 'class': 'step-btn', type: 'button', text: '+', 'aria-label': 'Raise the ' + c.name + ' limit by ' + money(STEP), onclick: nudge(STEP) })])]),
        h('div', { 'class': 'cat-pills' }, [
          pill('cat-cnt-' + c.id, !!c.counts, 'Counts as spending', null, function (v) { put('categories', c, { counts: v }); }),
          c.counts ? pill('cat-roll-' + c.id, !!c.rollover, 'Rolls over', 'Rolls over', function (v) { put('categories', c, { rollover: v }); }) : null])
      ]));
    });
    var cn = h('input', { type: 'text', id: 'cat-new-name', maxlength: '60', placeholder: 'Category name', 'aria-label': 'New category name' });
    var cl = h('input', { 'class': 'cell cat-lim', type: 'text', id: 'cat-new-lim', inputmode: 'decimal', placeholder: '0.00', 'aria-label': 'New category limit' });
    var addCard = h('div', { 'class': 'cat-card cat-new' }, [
      h('div', { 'class': 'cat-top' }, [h('span', { 'class': 'cat-dot', 'aria-hidden': 'true' }), cn]),
      h('div', { 'class': 'cat-limit' }, [h('label', { 'for': 'cat-new-lim', text: 'Monthly limit' }), cl]),
      h('div', { 'class': 'cat-pills' }, [h('button', { 'class': 'btn', type: 'button', id: 'cat-new-add', text: 'Add', onclick: function () {
        var lim = cl.value.trim() ? toCents(cl.value) : 0;
        if (!cn.value.trim() || !isFinite(lim) || lim < 0) return showError(new Error('A new category needs a name and a limit of zero or more.'));
        save('POST', '/api/categories', { name: cn.value.trim(), monthly_limit: lim, counts: true });
      } })])]);
    var more = h('button', { 'class': 'cat-more', type: 'button', text: '+ Add another', onclick: function () { addCard.hidden = false; more.hidden = true; cn.focus(); } });
    addCard.hidden = S.categories.length > 0; more.hidden = !addCard.hidden;
    section('Categories and monthly limits', 'Drag to reorder.',
      h('div', {}, [sortable(catBody, 'categories'), addCard, more]),
      viewList(S.categories.map(function (c) {
        return c.counts ? [c.rollover ? h('span', {}, [c.name, ' ', h('span', { 'class': 'badge', text: 'Rolls over' })]) : c.name, money(c.monthly_limit)]
          : [h('span', {}, [c.name, ' ', h('span', { 'class': 'badge', text: 'Not counted' })]), '—', 'muted'];
      }), ['Total each month', money(t.budget)]), 'categories');

    // rules
    var ruleBody = h('tbody');
    S.rules.forEach(function (r) {
      ruleBody.appendChild(h('tr', {}, [
        h('td', { 'data-label': 'Store name contains' }, [textInput('rule-pat-' + r.id, r.pattern, function (v) { put('rules', r, { pattern: v }); }, { aria: 'Rule text' })]),
        h('td', { 'data-label': 'Category' }, [selectInput('rule-cat-' + r.id, catItems(), r.category_id, function (v) { put('rules', r, { category_id: +v }); }, 'Category for ' + r.pattern)]),
        h('td', {}, [rmButton('rule ' + r.pattern, '/api/rules/' + r.id)])
      ]));
    });
    var rp = h('input', { type: 'text', id: 'rule-new-pat', maxlength: '60', placeholder: 'e.g. costco gas', 'aria-label': 'New rule text' });
    var rc = selectInput('rule-new-cat', catItems(), '', function () {}, 'New rule category');
    ruleBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}, [rp]), h('td', {}, [rc]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'rule-new-add', text: 'Add', onclick: function () {
        if (!rp.value.trim()) return showError(new Error('Type the text a store name should contain.'));
        save('POST', '/api/rules', { pattern: rp.value.trim(), category_id: +rc.value });
      } })])]));
    var ruleView = h('div', {}, [h('p', { 'class': 'lede', text: 'When a store name has one of these words, the purchase gets that category. One you pick yourself always wins.' })]);
    S.categories.forEach(function (c) {
      var pats = S.rules.filter(function (r) { return r.category_id === c.id; }).map(function (r) { return r.pattern; });
      if (pats.length) ruleView.appendChild(h('p', { 'class': 'rulegroup' }, [h('strong', { text: c.name }), h('span', { text: pats.join(', ') })]));
    });
    if (!S.rules.length) ruleView.appendChild(h('p', { 'class': 'hint', text: 'No rules yet.' }));
    section('Category rules', 'When a store name contains this text, the purchase gets that category on its own. If two rules match, the lower one wins. A category you pick yourself always wins.',
      h('table', { 'class': 'tbl' }, [h('thead', {}, [h('tr', {}, [h('th', { text: 'Store name contains' }), h('th', { text: 'Category' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), ruleBody]),
      ruleView, 'rules');

    // accounts
    var acBody = h('tbody');
    var kinds = [['credit', 'Credit card'], ['checking', 'Checking'], ['cash', 'Cash']];
    S.accounts.filter(function (a) { return a.kind !== 'emergency' && a.kind !== 'hysa'; }).forEach(function (a) {
      acBody.appendChild(h('tr', { 'data-id': a.id }, [
        grip('accounts', a.id, a.name),
        h('td', { 'data-label': 'Account' }, [textInput('acct-name-' + a.id, a.name, function (v) { put('accounts', a, { name: v }); }, { aria: 'Account name' })]),
        h('td', { 'data-label': 'Type' }, [selectInput('acct-kind-' + a.id, kinds, a.kind, function (v) { put('accounts', a, { kind: v }); }, a.name + ' type')]),
        h('td', { 'data-label': 'Color' }, [colorSelect('acct-color-' + a.id, a.color, function (v) { put('accounts', a, { color: v || null }); }, a.name + ' color')]),
        h('td', { 'data-label': 'Credit limit' }, [a.kind === 'credit'
          ? moneyInput('acct-limit-' + a.id, a.credit_limit, function (n) { put('accounts', a, { credit_limit: n > 0 ? n : 0 }); }, { aria: a.name + ' credit limit', cls: 'w-amt' })
          : h('span', { 'class': 'muted', text: '\u2014' })]),
        h('td', {}, [rmButton(a.name, '/api/accounts/' + a.id)])
      ]));
    });
    var an = h('input', { type: 'text', id: 'acct-new-name', maxlength: '60', placeholder: 'New account', 'aria-label': 'New account name' });
    var ak = selectInput('acct-new-kind', kinds, 'credit', function () {}, 'New account type');
    var al = h('input', { 'class': 'cell w-amt', type: 'text', id: 'acct-new-limit', inputmode: 'decimal', placeholder: 'Limit', 'aria-label': 'New card credit limit (optional)' });
    acBody.appendChild(h('tr', { 'class': 'addrow' }, [h('td', {}), h('td', {}, [an]), h('td', {}, [ak]), h('td', {}), h('td', {}, [al]),
      h('td', {}, [h('button', { 'class': 'btn ghost', type: 'button', id: 'acct-new-add', text: 'Add', onclick: function () {
        if (!an.value.trim()) return showError(new Error('A new account needs a name.'));
        var lim = al.value.trim() ? toCents(al.value.replace(/[$,]/g, '')) : 0;
        if (!isFinite(lim) || lim < 0) return showError(new Error('The credit limit needs to be a number.'));
        save('POST', '/api/accounts', { name: an.value.trim(), kind: ak.value, csv_negative_is_spend: true, credit_limit: ak.value === 'credit' ? lim : 0 });
      } })])]));
    var kindName = { credit: 'Credit card', checking: 'Checking', cash: 'Cash', emergency: 'Emergency fund', hysa: 'Savings account' };
    section('Cards and accounts', 'Drag to reorder. This is the order they show in "Paid with".',
      h('table', { 'class': 'tbl' }, [h('thead', {}, [h('tr', {}, [h('th', {}, [h('span', { 'class': 'sr-only', text: 'Order' })]), h('th', { text: 'Account' }), h('th', { text: 'Type' }), h('th', { text: 'Color' }), h('th', { text: 'Credit limit' }), h('th', {}, [h('span', { 'class': 'sr-only', text: 'Remove' })])])]), sortable(acBody, 'accounts')]),
      viewList((function () { var cc = cardColors(S.accounts); return S.accounts.filter(function (a) { return a.kind !== 'emergency' && a.kind !== 'hysa'; }).map(function (a) {
        var dot = h('span', { 'class': 'sw-dot', 'aria-hidden': 'true' }); dot.style.background = cc[a.id];
        return [h('span', { 'class': 'acct-name' }, [dot, a.name]), kindName[a.kind] + (a.kind === 'credit' && a.credit_limit ? ', ' + money(a.credit_limit) + ' limit' : '')]; }); })()), 'accounts');
  }

