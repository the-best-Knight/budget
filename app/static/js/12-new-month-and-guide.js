  /* ---------- new month: starting numbers carried over from last month ---------- */
  function renderNewMonth() {
    // On a new month, or any time from Setup: every balance as the bank shows it, in one go.
    var box = $('newMonth'), c = S.carry, manual = CHECKIN === month;
    clear(box); box.hidden = !c && !manual;
    if (box.hidden) return;
    var name = monthName(month), mv = S.month_values, st = S.settings;
    var chk = c ? c.checking_start : (st.checking_now !== null && st.checking_now !== undefined ? st.checking_now : mv.checking_start);
    function field(id, label, cents, hint) {
      return h('div', {}, [h('label', { 'for': id, text: label }),
        h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', autocomplete: 'off', value: cents === null || cents === undefined ? '' : toInput(cents) }),
        hint ? h('p', { 'class': 'hint', text: hint }) : null]);
    }
    function read(id, min) {
      var raw = $(id).value.trim().replace(/[$,]/g, '');
      if (raw === '') return null;
      var n = toCents(raw);
      return isFinite(n) && n >= min && n <= 1e9 ? n : undefined;
    }
    function group(title, kids) { return kids.length ? h('div', { 'class': 'nm-group' }, [h('h3', { text: title }), h('div', { 'class': 'fields' }, kids)]) : null; }
    var pots = savingsAccounts(), cards = S.overview.cards || [];
    var sched = S.incomes.length > 0;   // with a pay schedule, paychecks are logged on their paydays instead
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    box.appendChild(h('h2', { id: 'h-newmonth', text: manual ? 'Update balances' : 'New month: ' + name }));
    box.appendChild(h('p', { 'class': 'lede', text: 'Match these to your bank. Include pending charges, since the app already counts what you\u2019ve added.' }));
    // a real form: Enter in any box saves, the same as the Save button
    var form = h('form', { 'class': 'nm-form', novalidate: '' });
    function add(g) { if (g) form.appendChild(g); }   // a group with nothing in it is left out
    form.addEventListener('submit', function (e) { e.preventDefault(); saveBalances(); });
    box.appendChild(form);
    add(group('Checking', [field('nm-chk', 'Checking balance', chk, chk === null || chk === undefined ? 'What your bank shows.' : null)]
      .concat(c && !sched ? [field('nm-p1', '1st paycheck', c.paycheck1, null), field('nm-p2', '2nd paycheck', c.paycheck2, null)] : [])));
    add(group('Savings', pots.map(function (a) { return field('nm-sv-' + a.id, a.name + ' balance', a.balance, null); })));
    add(group('Credit cards', cards.map(function (o) { return field('nm-cd-' + o.account_id, o.name + ' balance', o.owed, null); })));
    form.appendChild(msg);
    form.appendChild(h('div', { 'class': 'actions' }, [
      h('button', { 'class': 'btn', type: 'submit', text: 'Save', 'data-busy-label': 'Saving\u2026' }),
      h('button', { 'class': 'btn ghost', type: 'button', text: manual ? 'Cancel' : 'Dismiss', onclick: dismiss })
    ]));
    keyHints(form);
    function saveBalances() {
        var b = { new_month: !!c && !manual, checking: read('nm-chk', -1e9), paycheck1: c && !sched && !manual ? read('nm-p1', 0) : null,
          paycheck2: c && !sched && !manual ? read('nm-p2', 0) : null, savings: [], cards: [] }, bad = b.checking === undefined || b.paycheck1 === undefined || b.paycheck2 === undefined;
        if (!b.new_month) { b.paycheck1 = mv.paycheck1; b.paycheck2 = mv.paycheck2; }
        pots.forEach(function (a) { var n = read('nm-sv-' + a.id, 0); if (n === undefined) bad = true; else if (n !== null) b.savings.push({ id: a.id, amount: n }); });
        cards.forEach(function (o) { var n = read('nm-cd-' + o.account_id, -1e9); if (n === undefined) bad = true; else if (n !== null) b.cards.push({ id: o.account_id, amount: n }); });
        if (bad) return setMsgEl(msg, 'Each amount needs to be a number, or left blank. Savings can’t be below zero.', true);
        api('POST', '/api/checkin/' + month, b).then(function () { CHECKIN = null; return load(); })
          .then(function () { notice('Balances updated.'); }).catch(showError);
    }
    function dismiss() {
        if (manual) { CHECKIN = null; renderNewMonth(); return; }
        api('PUT', '/api/months/' + month, { checking_start: null, paycheck1: null, paycheck2: null }).then(function () { return load(); })
          .then(function () { notice('Dismissed. You can update balances from Setup any time.'); }).catch(showError);
    }
  }

  /* ---------- first-run guide: one question per screen ----------
     Each step saves when you press Next (your pay, cards, savings, categories, bills and
     subscriptions), and the guide remembers the step, so closing the app picks up there. Lists
     start with one example you can change or remove; an example you never touch isn't saved. */
  var G = { step: 'pay', steps: [], pay: 0, cats: [] };
  var GUIDE_ALL = ['pay', 'accounts', 'savings', 'spending', 'bills', 'subs', 'style', 'limits', 'done'];   // extra tools are picked later, in Settings
  var GUIDE_EL = { pay: 'g1', accounts: 'gAcc', savings: 'gSave', spending: 'gSpend', bills: 'gBills', subs: 'g4', tools: 'gTools', style: 'g2', limits: 'g3', done: 'gDone' };
  var PICK_CATS = ['Groceries & Food', 'Shopping & Household', 'Fuel', 'Dining Out', 'Pets', 'Health', 'Kids',
    'Entertainment', 'Personal care', 'Car', 'Gifts', 'Other'];
  var PICK_ON = { 'Groceries & Food': 1, 'Shopping & Household': 1, 'Fuel': 1, 'Dining Out': 1, 'Other': 1 };
  function guideMoney(id) { var el = $(id); var raw = el ? el.value.trim() : ''; return raw === '' ? 0 : toCents(raw.replace(/[$,]/g, '')); }

  // A list that starts with one example row, plus "+ Add another". Touching a row makes it yours.
  var gRowN = 0;
  function exampleRows(box, build, example) {
    clear(box);
    addRow(box, build, example, true);
  }
  function addRow(box, build, values, isExample) {
    var k = ++gRowN, row = h('div', { 'class': 'g-row' + (isExample ? ' is-example' : ''), 'data-k': k });
    if (isExample) row.setAttribute('data-example', '1');
    var tag = isExample ? h('span', { 'class': 'g-example', text: 'Example' }) : null;
    row.appendChild(h('div', { 'class': 'g-row-head' }, [tag, h('button', { 'class': 'split-x', type: 'button', 'aria-label': 'Remove', text: '×',
      onclick: function () { row.remove(); box.dispatchEvent(new Event('rows')); } })]));
    row.appendChild(h('div', { 'class': 'fields g-row-fields' }, build(k, values || {})));
    function mine() { if (row.hasAttribute('data-example')) { row.removeAttribute('data-example'); row.classList.remove('is-example'); if (tag) tag.remove(); } }
    row.addEventListener('input', mine); row.addEventListener('change', mine);
    // the first tap into the example clears its sample text, so typing doesn't add onto it
    row.addEventListener('focusin', function (e) {
      if (!row.hasAttribute('data-example') || !e.target.matches('input[type=text]')) return;
      [].forEach.call(row.querySelectorAll('input[type=text]'), function (i) { i.value = ''; });
      mine();
    });
    box.appendChild(row);
    box.dispatchEvent(new Event('rows'));
    return row;
  }
  function realRows(box) { return [].slice.call(box.querySelectorAll('.g-row')).filter(function (r) { return !r.hasAttribute('data-example'); }); }
  function val(k, f) { var el = $('gr-' + f + '-' + k); return el ? el.value.trim() : ''; }
  function cents(k, f) { var v = val(k, f); return v === '' ? 0 : toCents(v); }

  function cardRow(k, v) {
    return [labeled('gr-name-' + k, 'Card name', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      labeled('gr-owed-' + k, 'Owed now', h('input', { 'class': 'cell', type: 'text', id: 'gr-owed-' + k, inputmode: 'decimal', value: v.owed ? toInput(v.owed) : '', placeholder: '0.00' })),
      labeled('gr-lim-' + k, 'Credit limit (optional)', h('input', { 'class': 'cell', type: 'text', id: 'gr-lim-' + k, inputmode: 'decimal', value: v.limit ? toInput(v.limit) : '', placeholder: '0.00' }))];
  }
  function saveRow(k, v) {
    return [labeled('gr-name-' + k, 'Name', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      h('div', {}, [h('label', { 'for': 'gr-kind-' + k, text: 'Type' }), savingsTypePicker('gr-kind-' + k, v.kind || 'hysa', function () {}, 'Type')]),
      labeled('gr-bal-' + k, 'In it now', h('input', { 'class': 'cell', type: 'text', id: 'gr-bal-' + k, inputmode: 'decimal', value: v.balance ? toInput(v.balance) : '', placeholder: '0.00' })),
      labeled('gr-goal-' + k, 'Goal (optional)', h('input', { 'class': 'cell', type: 'text', id: 'gr-goal-' + k, inputmode: 'decimal', value: v.goal ? toInput(v.goal) : '', placeholder: '0.00' }))];
  }
  function billRow(k, v) {
    var checking = (S.accounts.filter(function (a) { return a.kind === 'checking'; })[0] || S.accounts[0] || {}).id;
    return [labeled('gr-name-' + k, 'Bill', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      labeled('gr-amt-' + k, 'Amount', h('input', { 'class': 'cell', type: 'text', id: 'gr-amt-' + k, inputmode: 'decimal', value: v.amount ? toInput(v.amount) : '', placeholder: '0.00' })),
      labeled('gr-day-' + k, 'Due day', h('input', { 'class': 'cell', type: 'text', id: 'gr-day-' + k, inputmode: 'numeric', value: v.day || '', placeholder: '1' })),
      h('div', {}, [h('label', { 'for': 'gr-acct-' + k, text: 'Paid from' }), selectInput('gr-acct-' + k, acctItems(), checking, function () {}, 'Paid from')])];
  }
  function subRow(k, v) {
    var card = (S.accounts.filter(function (a) { return a.kind === 'credit'; })[0] || S.accounts[0] || {}).id;
    var cat = S.categories.filter(function (c) { return c.name === 'Entertainment'; })[0] || S.categories.filter(function (c) { return c.name === 'Other'; })[0];
    return [labeled('gr-name-' + k, 'Name', h('input', { type: 'text', id: 'gr-name-' + k, maxlength: '60', value: v.name || '' })),
      labeled('gr-amt-' + k, 'Amount', h('input', { 'class': 'cell', type: 'text', id: 'gr-amt-' + k, inputmode: 'decimal', value: v.amount ? toInput(v.amount) : '', placeholder: '0.00' })),
      h('div', {}, [h('label', { 'for': 'gr-every-' + k, text: 'How often' }), selectInput('gr-every-' + k, EVERY_NAMES, 'month', function () {}, 'How often')]),
      labeled('gr-date-' + k, 'Next charge', h('input', { type: 'date', id: 'gr-date-' + k, value: v.date || S.today })),
      h('div', {}, [h('label', { 'for': 'gr-acct-' + k, text: 'Paid with' }), selectInput('gr-acct-' + k, acctItems(), card, function () {}, 'Paid with')]),
      h('div', {}, [h('label', { 'for': 'gr-cat-' + k, text: 'Category' }), selectInput('gr-cat-' + k, [['', 'No category']].concat(catItems()), cat ? cat.id : '', function () {}, 'Category')])];
  }
  function billsTotal() {
    var t = 0; realRows($('g-bills-list')).forEach(function (r) { var c = cents(r.getAttribute('data-k'), 'amt'); if (c > 0) t += c; });
    $('g-bill-total').textContent = t ? 'About ' + money(t) + ' a month in bills.' : '';
  }
  function subsTotal() {
    var per = { week: 52 / 12, month: 1, quarter: 1 / 3, year: 1 / 12 }, t = 0, n = 0;
    realRows($('g-subs')).forEach(function (r) { var k = r.getAttribute('data-k'), c = cents(k, 'amt'); if (val(k, 'name') && c > 0) { t += c * per[val(k, 'every') || 'month']; n++; } });
    $('g-sub-total').textContent = n ? n + (n === 1 ? ' subscription, about ' : ' subscriptions, about ') + money(Math.round(t)) + ' a month.' : '';
    return Math.round(t);
  }
  function guideCats() {
    var box = $('g-catpick'); clear(box);
    var have = {}; S.categories.forEach(function (c) { have[c.name] = 1; });
    PICK_CATS.forEach(function (n, i) {
      var cb = h('input', { type: 'checkbox', id: 'gc-' + i, value: n });
      cb.checked = !!(PICK_ON[n] || have[n]);
      box.appendChild(h('label', { 'class': 'check' }, [cb, document.createTextNode(n)]));
    });
    $('g-cat-own').value = '';
  }
  function showGuide() {
    var fresh = S.settings.onboarded !== 1;   // 0 new, 2 paused with Finish later: the whole guide
    G.steps = fresh ? GUIDE_ALL.slice() : ['pay', 'style', 'limits', 'done'];
    $('appView').hidden = true; $('guideView').hidden = false;
    fillPay(0);
    exampleRows($('g-cards'), cardRow, { name: 'Visa card', owed: 45000, limit: 300000 });
    exampleRows($('g-saves'), saveRow, { name: 'Emergency fund', kind: 'emergency', balance: 100000, goal: 500000 });
    exampleRows($('g-bills-list'), billRow, { name: 'Rent', amount: 120000, day: 1 });
    exampleRows($('g-subs'), subRow, { name: 'Netflix', amount: 1549 });
    $('g-cash').checked = false;
    $('g-chk').value = S.settings.checking_now !== null && S.settings.checking_now !== undefined ? toInput(S.settings.checking_now) : '';
    TOOL_NAMES.forEach(function (x) { $('gt-' + x[0]).checked = toolOn(x[0]); });
    guideCats(); billsTotal(); subsTotal();
    G.fresh = fresh;
    $('banner').hidden = true;
    var resume = fresh && S.settings.guide_step && G.steps.indexOf(S.settings.guide_step) > -1 ? S.settings.guide_step : G.steps[0];
    // a new person sees the welcome receipt first, once
    var hello = SESSION.user.prefs.welcomed === false;
    HELLO_SOLO = false;
    $('gHello').hidden = !hello; $('guideForm').hidden = hello;
    if (hello) fillHello();
    guideStep(resume);
    if (hello) $('g-hello-go').focus();
  }
  // someone joining a budget that's already set up: just the receipt, then the app
  var HELLO_SOLO = false;
  function showHello() {
    HELLO_SOLO = true; fillHello();
    $('appView').hidden = true; $('guideView').hidden = false;
    $('gHello').hidden = false; $('guideForm').hidden = true;
    window.scrollTo(0, 0); $('g-hello-go').focus();
  }
  function fillHello() {
    $('r-note-msg').textContent = SESSION.demo ? DEMO_NOTE : HELLO_NOTES[Math.floor(Math.random() * HELLO_NOTES.length)];
    $('g-hello-go').textContent = SESSION.demo ? 'Show me around' : 'Let\u2019s get started';
    $('r-date').textContent = new Date().toLocaleDateString('en-US', { month: 'numeric', day: 'numeric', year: '2-digit' });
  }
  var HELLO_NOTES = [
    'First one\u2019s on me. Thanks for picking my app, I really hope it makes money feel a little easier. :)',
    'Hi! I\u2019m really glad you found your way here. Thanks for trusting my app with your budget, I hope it helps.',
    'Thanks for stopping in! I hope this app makes payday a little calmer for you.'];
  var DEMO_NOTE = 'Thanks for checking out my app! This is a sample budget with made-up numbers, so click around and change anything. Here\u2019s a quick tour.';
  function helloDone() {
    savePrefs({ welcomed: true }).catch(function () {});
    $('gHello').hidden = true;
    if (HELLO_SOLO) { HELLO_SOLO = false; hideGuide(); window.scrollTo(0, 0); if (SESSION.demo) tourStart(); }
    else { $('guideForm').hidden = false; guideStep(G.step); }
  }
  function hideGuide() { $('guideView').hidden = true; $('appView').hidden = false; }
  function guideStep(key) {
    G.step = key;
    Object.keys(GUIDE_EL).forEach(function (k) { $(GUIDE_EL[k]).hidden = k !== key; });
    var at = G.steps.indexOf(key), n = G.steps.length;
    $('g-step').textContent = key === 'done' ? 'Done' : 'Step ' + (at + 1) + ' of ' + (n - 1);
    $('g-bar').style.width = Math.round((at + 1) / n * 100) + '%';
    $('g-back').hidden = at === 0 || key === 'done';
    $('g-later').hidden = !G.fresh || key === 'done';
    $('g-skip').hidden = key === 'done' || key === 'limits' || key === 'style';
    $('g-skip').textContent = 'Skip this step';
    $('g-next').textContent = key === 'limits' ? 'Save my budget' : key === 'done' ? 'Go to my budget' : 'Next';
    $('g-2step-tip').hidden = !(key === 'done' && SESSION.mode === 'password' && !SESSION.user.two_step);
    if (key === 'done' && SESSION.user.server_admin)   // whoever runs the server keeps the key
      api('GET', '/api/admin/backups').then(function (b) { $('g-key-tip').hidden = !b.encrypted; }).catch(function () {});
    setMsg('guideMsg', '', false);
    // lists made before your cards and categories existed: draw the example again with them
    if (key === 'bills' && !realRows($('g-bills-list')).length) exampleRows($('g-bills-list'), billRow, { name: 'Rent', amount: 120000, day: 1 });
    if (key === 'subs' && !realRows($('g-subs')).length) exampleRows($('g-subs'), subRow, { name: 'Netflix', amount: 1549 });
    if (S.settings.onboarded !== 1) api('PUT', '/api/guide/step', { step: key }).catch(function () {});
    keyHints($('guideForm'));   // Next on this step's last field goes on to the next step
    var first = { pay: $('g-pay'), spending: $('gc-0'), style: document.querySelector('input[name=g-style]:checked'), limits: $('g-cats').querySelector('input') }[key];
    if (first) first.focus(); else window.scrollTo(0, 0);
  }
  function nextStep() { guideStep(G.steps[G.steps.indexOf(G.step) + 1]); }
  function guideTotals() {
    var sum = $('g-sum'); clear(sum);
    var limits = 0, bad = false;
    G.cats.forEach(function (c) { var v = guideMoney('g-cat-' + c.id); if (!(v >= 0)) bad = true; else limits += v; });
    var plan = guideMoney('g-plan'); if (!(plan >= 0)) bad = true;
    function row(label, value, cls, strong) {
      sum.appendChild(h('div', { 'class': strong ? 'strong' : '' }, [h('dt', { text: label }), h('dd', { 'class': cls || '', text: value })]));
    }
    row('Take-home pay', money(G.pay));
    row('Bills and subscriptions', money(G.bills));
    row('Savings', money(plan || 0));
    row('Spending limits', money(limits));
    var left = G.pay - G.bills - (plan || 0) - limits;
    row(left < 0 ? 'Over your pay by' : 'Left over', money(Math.abs(left)), left < 0 ? 'neg' : '', true);
    return bad ? null : { plan: plan, limits: G.cats.map(function (c) { return { id: c.id, monthly_limit: guideMoney('g-cat-' + c.id) }; }) };
  }
  function guideLimits(r, style) {
    G.cats = r.categories;
    $('g-lede').textContent = style === 'scratch'
      ? 'Type a monthly limit for each kind of spending. Leave any at $0 to skip it.'
      : r.tight ? 'Your bills take more than half your pay, so these split what\u2019s left after bills and savings. Change any of them to fit how you really spend.'
      : 'These are a starting point from your pay. Change any of them to fit how you really spend.';
    var box = $('g-cats'); clear(box);
    function field(id, label, c) {
      var inp = h('input', { 'class': 'cell', type: 'text', id: id, inputmode: 'decimal', value: toInput(c) });
      inp.addEventListener('input', guideTotals);
      box.appendChild(h('div', { 'class': 'limit' }, [h('label', { 'for': id, text: label }), inp]));
    }
    r.categories.forEach(function (c) { field('g-cat-' + c.id, c.name, c.monthly_limit); });
    field('g-plan', 'Savings each month', r.plan);
    if (!S.accounts.some(function (a) { return a.kind === 'emergency' || a.kind === 'hysa'; }))
      box.appendChild(h('p', { 'class': 'hint', text: 'Money you set aside each month. Add a savings account in Setup \u2192 Savings to see it grow.' }));
    guideTotals();
  }
  // How you're paid decides what the amount means and what a month comes to.
  var FREQ_TEXT = {
    semimonthly: ['Each paycheck, after taxes', 'The amount that reaches your bank each payday.'],
    biweekly: ['Each paycheck, after taxes', 'The amount that reaches your bank each payday.'],
    weekly: ['Each paycheck, after taxes', 'The amount that reaches your bank each payday.'],
    monthly: ['Your monthly paycheck, after taxes', 'The amount that reaches your bank.'],
    irregular: ['A slow month, after taxes', 'For contract, gig or commission pay. Budget on a slow month, and put the extra from good months toward savings or goals. When you get paid, add it with + and pick Income.']
  };
  // Paid by the hour: the rate and a usual week make a first guess at the paycheck when none is typed.
  // After that, each payday's hours make that check's estimate.
  function hourlyGuess(f) {
    var rate = guideMoney('g-rate'), hrs = parseFloat($('g-hours').value) || 0;
    var weeks = { weekly: 1, biweekly: 2, semimonthly: 52 / 24, monthly: 52 / 12 }[f] || 1;
    return rate > 0 && hrs > 0 ? Math.round(rate * hrs * weeks * 0.9235) : 0;
  }
  /* The pay step edits one income at a time: the first, or the next one after "+ Add someone else's pay". */
  function fillPay(at) {
    var inc = S.incomes[at];
    G.payAt = at;
    $('g-name-box').hidden = !at;
    $('g-pay-name').value = at && inc ? inc.name : '';
    $('g-title').textContent = at ? 'And the other pay?' : 'How often do you get paid?';
    $('g-skip').textContent = at && !inc ? 'No more pay, go on' : 'Skip this step';
    $('g-freq').value = inc && inc.schedule ? inc.schedule : 'semimonthly';
    $('g-pay').value = inc ? toInput(inc.amount) : '';
    $('g-varies').checked = !!(inc && inc.varies);
    $('g-hourly').checked = !!(inc && inc.hourly_rate);
    $('g-rate').value = inc && inc.hourly_rate ? toInput(inc.hourly_rate) : '';
    $('g-hours').value = '';
    guidePay();
  }
  function guidePay() {
    var f = $('g-freq').value, hourly = $('g-hourly').checked && f !== 'irregular';
    $('g-hourly-row').hidden = f === 'irregular';
    $('g-hourly-box').hidden = !hourly;
    $('g-pay').placeholder = hourly && hourlyGuess(f) ? toInput(hourlyGuess(f)) : '0.00';
    var per = guideMoney('g-pay') || (hourly ? hourlyGuess(f) : 0);
    $('g-pay-label').textContent = FREQ_TEXT[f][0]; $('g-pay-hint').textContent = FREQ_TEXT[f][1];
    $('g-anchor-box').hidden = !(f === 'biweekly' || f === 'weekly');
    $('g-week-box').hidden = f !== 'biweekly';
    var wk = $('g-week'), keep = wk.value; clear(wk);
    weekChoices(+$('g-dow').value).forEach(function (c) { wk.appendChild(opt(c[0], c[1])); });
    if (keep && [].some.call(wk.options, function (o) { return o.value === keep; })) wk.value = keep;
    $('g-varies').closest('.q-next').hidden = f === 'irregular' || hourly;
    if ($('g-varies').checked && f !== 'irregular') $('g-pay-hint').textContent = 'Pick a typical check, or a slow one to be safe. The app asks what came in on each payday.';
    if (hourly) { $('g-pay-label').textContent = 'A typical paycheck, after taxes'; $('g-pay-hint').textContent = 'Leave it empty to use your rate and hours. On each payday you add the hours you worked and the app works out about what lands.'; }
    var monthly = per > 0 ? Math.round(per * PER_MONTH[f]) : 0, line = $('g-pay-month');
    // anyone else's pay (a partner's salary, a second job) counts too: this step edits only the first
    var others = S.incomes.filter(function (i, n) { return n !== G.payAt; }), more = others.reduce(function (a, i) { return a + Math.round(i.amount * PER_MONTH[i.schedule]); }, 0);
    line.hidden = !(monthly && (more || (f !== 'monthly' && f !== 'irregular')));
    if (!line.hidden) line.textContent = 'That’s about ' + money(monthly) + ' a month' + (f === 'biweekly' ? ' (some months have three paychecks)' : f === 'weekly' ? ' (some months have five paychecks)' : '') +
      (more ? '. With ' + others.map(function (i) { return i.name; }).join(' and ') + ', ' + money(monthly + more) + ' a month in all.' : '.');
    return monthly + more;
  }
  function allPay() { return S.incomes.reduce(function (a, i) { return a + Math.round(i.amount * PER_MONTH[i.schedule]); }, 0); }
  function seq(list, fn) { return list.reduce(function (p, x) { return p.then(function () { return fn(x); }); }, Promise.resolve()); }
  function fail(err) { setMsg('guideMsg', plain(err), true); }
  function guideNext(e) {
    e.preventDefault();
    var k = G.step;
    if (k === 'pay') {
      var f = $('g-freq').value, hourly = $('g-hourly').checked && f !== 'irregular', rate = guideMoney('g-rate');
      if (hourly && !(rate > 0)) return setMsg('guideMsg', 'Type what you make an hour.', true);
      var per = guideMoney('g-pay') || (hourly ? hourlyGuess(f) : 0);
      if (!(per > 0)) return setMsg('guideMsg', f === 'irregular' ? 'Type what a slow month brings in, or skip this step.' : hourly ? 'Type the hours in a usual week.' : 'Type what one paycheck brings in, or skip this step.', true);
      G.pay = guidePay();
      var who = (SESSION.user.prefs.name || '').trim();   // 'Dana’s pay' reads better next to a partner's
      if (G.payAt && !$('g-pay-name').value.trim()) return setMsg('guideMsg', 'Type whose pay this is, like Chris\u2019s pay.', true);
      var body = { name: G.payAt ? $('g-pay-name').value.trim() : f === 'irregular' ? 'Work' : who ? who + '\u2019s pay' : 'Pay', amount: per, schedule: f, day1: 1, day2: f === 'semimonthly' ? 15 : null,
        anchor: f === 'biweekly' ? $('g-week').value : f === 'weekly' ? nextDow(+$('g-dow').value, 0) : null, varies: f !== 'irregular' && ($('g-varies').checked || hourly),
        hourly_rate: hourly ? rate : 0 };
      var inc = S.incomes[G.payAt], more = G.more;
      G.more = false;
      return (inc ? api('PUT', '/api/incomes/' + inc.id, Object.assign({}, body, { name: G.payAt ? body.name : inc.name, shift_hours: inc.shift_hours, keep_pct: inc.keep_pct }))
        : api('POST', '/api/incomes', body)).then(load).then(function () {
          if (!more) return nextStep();
          setMsg('guideMsg', (G.payAt || !inc ? body.name : inc.name) + ' is saved.'); fillPay(S.incomes.length); $('g-pay-name').focus();
        }).catch(fail);
    }
    if (k === 'accounts') {
      var cards = [], bad = false;
      realRows($('g-cards')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), lim = cents(q, 'lim'), owed = cents(q, 'owed');
        if (!name && !lim && !owed) return;
        if (!name || !(lim >= 0) || !(owed >= 0)) bad = true; else cards.push({ name: name, kind: 'credit', credit_limit: lim, owed: owed });
      });
      var chkRaw = $('g-chk').value.trim(), chk = chkRaw === '' ? null : toCents(chkRaw);
      if (chk !== null && !isFinite(chk)) bad = true;
      if (bad) return setMsg('guideMsg', 'Each card needs a name, and amounts need to be numbers.', true);
      if ($('g-cash').checked) cards.push({ name: 'Cash', kind: 'cash' });
      var thisMonth = S.today.slice(0, 7);   // the server's day, so a phone in another time zone agrees
      return (cards.length ? api('POST', '/api/guide/setup', { accounts: cards, categories: [] }) : Promise.resolve())
        .then(function () { return chk === null ? null : api('POST', '/api/checkin/' + thisMonth, { checking: chk }); })
        .then(load).then(nextStep).catch(fail);
    }
    if (k === 'savings') {
      var pots = [], badS = false;
      realRows($('g-saves')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), b = cents(q, 'bal'), g = cents(q, 'goal');
        if (!name && !b && !g) return;
        var ty = readSavingsType('gr-kind-' + q);
        if (!name || !(b >= 0) || !(g >= 0) || !ty) badS = true; else pots.push({ name: name, kind: ty[0], kind_label: ty[1], balance: b, goal: g });
      });
      if (badS) return setMsg('guideMsg', 'Each account needs a name and a type, and amounts need to be numbers.', true);
      return (pots.length ? api('POST', '/api/guide/setup', { accounts: pots, categories: [] }).then(load) : Promise.resolve()).then(nextStep).catch(fail);
    }
    if (k === 'spending') {
      var cats = [].slice.call($('g-catpick').querySelectorAll('input:checked')).map(function (c) { return c.value; })
        .concat($('g-cat-own').value.split(',').map(function (x) { return x.trim().slice(0, 60); }).filter(Boolean));
      if (!cats.length) return setMsg('guideMsg', 'Pick at least one thing you spend on.', true);
      return api('POST', '/api/guide/setup', { accounts: [], categories: cats }).then(load).then(nextStep).catch(fail);
    }
    if (k === 'bills') {
      var bills = [], badB = false;
      realRows($('g-bills-list')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), a = cents(q, 'amt'), d = parseInt(val(q, 'day') || '1', 10);
        if (!name && !a) return;
        if (!name || !(a > 0) || !(d >= 1 && d <= 31)) badB = true; else bills.push({ name: name, amount: a, due_day: d, account_id: +val(q, 'acct') });
      });
      if (badB) return setMsg('guideMsg', 'Each bill needs a name, an amount and a due day from 1 to 31.', true);
      return seq(bills, function (b) { return api('POST', '/api/bills', b); }).then(load).then(nextStep).catch(fail);
    }
    if (k === 'subs') {
      var subs = [], badU = false;
      realRows($('g-subs')).forEach(function (r) {
        var q = r.getAttribute('data-k'), name = val(q, 'name'), a = cents(q, 'amt'), d = val(q, 'date'), cat = val(q, 'cat');
        if (!name && !a) return;
        if (!name || !(a > 0) || !d) badU = true;
        else subs.push({ name: name, amount: a, every: val(q, 'every') || 'month', start_date: d, account_id: +val(q, 'acct'), category_id: cat ? +cat : null, active: true });
      });
      if (badU) return setMsg('guideMsg', 'Each subscription needs a name, an amount and its next charge date.', true);
      return seq(subs, function (x) { return api('POST', '/api/subscriptions', x); }).then(load).then(nextStep).catch(fail);
    }
    if (k === 'tools') {
      var picked = TOOL_NAMES.map(function (x) { return x[0]; }).filter(function (x) { return $('gt-' + x).checked; });
      return savePrefs({ tools: picked }, null).then(function () { applyTools(); nextStep(); }).catch(fail);
    }
    if (k === 'style') {
      if (!G.pay) G.pay = allPay();
      var perMonth = { week: 52 / 12, month: 1, quarter: 1 / 3, year: 1 / 12 };
      G.bills = S.bills.reduce(function (a, b) { return a + b.amount; }, 0) +
        S.subscriptions.reduce(function (a, x) { return a + (x.active ? Math.round(x.amount * perMonth[x.every]) : 0); }, 0);
      var style = document.querySelector('input[name=g-style]:checked').value;
      return api('POST', '/api/guide/suggest', { style: style, pay: G.pay, bills: G.bills })
        .then(function (r) { guideLimits(r, style); nextStep(); }).catch(fail);
    }
    if (k === 'limits') {
      var lim = guideTotals();
      if (!lim) return setMsg('guideMsg', 'Every amount needs to be a number, $0 or more.', true);
      lim.month = month; lim.pay = null;
      return api('POST', '/api/guide/done', lim).then(load).then(nextStep).catch(fail);
    }
    hideGuide(); selectTab(0, false); window.scrollTo(0, 0);   // done: to Overview
  }
  function guideSkip() {   // skip this one step
    if (G.step === 'done') return;
    nextStep();
  }
  function guideLater() {   // stop for now: Setup shows "Finish setting up" to come back to this step
    api('POST', '/api/guide/later', {}).then(function () { hideGuide(); return load(); }).catch(fail);
  }


  /* ---------- the demo tour: a few steps over the main parts. Demo only; replay it from the account menu. ---------- */
  var TOUR = [
    { tab: 'tab-overview', el: 'hero', title: 'Safe to spend',
      text: 'The big number is what you can spend until your next payday. The ring is how much of the month\u2019s budget is spent. Tap the card to see how the number is worked out.' },
    { tab: 'tab-overview', pane: 'spending', el: 'ov-spending', title: 'Categories',
      text: 'Each category shows what you\u2019ve spent against its plan. Tap one to see its purchases.' },
    { tab: 'tab-overview', pane: 'coming', el: 'ov-coming', title: 'Coming up',
      text: 'Bills, subscriptions and paychecks for the next 30 days. Pay is green with a +. Earlier this month is right under it.' },
    { tab: 'tab-overview', el: 'addBtn', wide: 'addTop', title: 'Log a purchase',
      text: 'The + button (Add purchase) takes a store and an amount. Pick for me guesses the category from the store name.' },
    { tab: 'tab-purchases', el: 'view-purchases', title: 'Purchases',
      text: 'Every purchase and paycheck, newest first. Tap one to change it, split it across categories, or set the day a paycheck came in.' },
    { title: 'That\u2019s the tour',
      text: 'This copy is yours. Change anything you like; it resets within a day. Take the tour again from the menu behind the round S button.' }];
  var TOUR_AT = 0, TOUR_FROM = null;
  function tourStart() {
    if (!SESSION || !SESSION.demo) return;
    TOUR_FROM = document.activeElement; TOUR_AT = 0; $('tour').hidden = false; tourShow();
  }
  function tourMark(el) {
    [].forEach.call(document.querySelectorAll('.tour-on'), function (x) { x.classList.remove('tour-on'); });
    if (el) el.classList.add('tour-on');
  }
  function tourShow() {
    var s = TOUR[TOUR_AT], last = TOUR_AT === TOUR.length - 1;
    if (s.tab) $(s.tab).click();
    if (s.pane) showPane(s.pane, false);
    var el = s.el ? $(s.wide && $(s.wide).offsetParent ? s.wide : s.el) : null;
    tourMark(el);
    if (el) el.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    $('tour-step').textContent = (TOUR_AT + 1) + ' of ' + TOUR.length;
    $('tour-title').textContent = s.title; $('tour-text').textContent = s.text;
    $('tour-back').hidden = TOUR_AT === 0; $('tour-skip').hidden = last;
    $('tour-next').textContent = last ? 'Done' : 'Next';
    $('tour-next').focus();
  }
  function tourEnd() {
    $('tour').hidden = true; tourMark(null);
    $('tab-overview').click(); window.scrollTo(0, 0);
    if (TOUR_FROM && TOUR_FROM.focus && document.contains(TOUR_FROM)) TOUR_FROM.focus();
    demoNotice(false);
  }
  // "Demo with sample data", once per sign-in, as a note that goes away on its own instead of a bar on every page
  function demoNotice(withTour) {
    var key = 'budget.demoNote.' + SESSION.user.username, seen = null;
    try { seen = sessionStorage.getItem(key); sessionStorage.setItem(key, '1'); } catch (e) { /* storage blocked */ }
    if (seen) return;
    if (withTour) toast('Demo with sample data. Changes reset.', 'Take the tour', tourStart);
    else toast('Demo with sample data. Changes reset.');
  }
  function tourInit() {
    $('tour-next').addEventListener('click', function () { if (TOUR_AT < TOUR.length - 1) { TOUR_AT++; tourShow(); } else tourEnd(); });
    $('tour-back').addEventListener('click', function () { if (TOUR_AT > 0) { TOUR_AT--; tourShow(); } });
    $('tour-skip').addEventListener('click', tourEnd);
    $('tour').addEventListener('keydown', function (e) { if (e.key === 'Escape') tourEnd(); });
    $('demoTour').addEventListener('click', tourStart);
  }
