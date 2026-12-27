  /* ---------- settings page: appearance (static markup), your account, people ---------- */
  function renderSettings() {
    ['prefsRoot', 'budgetRoot', 'accountRoot', 'alertsRoot', 'peopleRoot', 'dataRoot'].forEach(function (id) { clear($(id)); });
    renderPrefs($('prefsRoot')); renderBudgetPrefs($('budgetRoot'));
    renderAccount($('accountRoot')); renderAlerts($('alertsRoot')); renderPeople($('peopleRoot')); renderData($('dataRoot'));
    addReveal($('view-settings'));
    layoutSettings();
  }
  /* Settings is a short list, like Setup. Tap a row to open just that part. */
  var SETTINGS_OPEN = null;
  var SETTINGS_PARTS = [['lookRoot', 'App appearance', 'Theme, colors and text size'], ['prefsRoot', 'Preferences', 'Start tab, card and extra tools'],
    ['budgetRoot', 'Budget', 'Currency and limit warnings'], ['accountRoot', 'Account', 'Name, email, password, passkeys and two-step sign-in'],
    ['alertsRoot', 'Alerts', 'Bills due and limits passed, on this device'],
    ['peopleRoot', 'People and sharing', 'Invite someone and manage who can use the budget'], ['dataRoot', 'Your data', 'Download a copy and backups']];
  function layoutSettings() {
    var parts = SETTINGS_PARTS.filter(function (p) { return p[0] !== 'peopleRoot' || $('peopleRoot').firstChild; });
    if (SETTINGS_OPEN && !parts.some(function (p) { return p[0] === SETTINGS_OPEN; })) SETTINGS_OPEN = null;
    var list = $('settingsList'); clear(list);
    var ul = h('ul', { 'class': 'setup-list' });
    parts.forEach(function (p) {
      ul.appendChild(setupRow('settings-' + p[0], p[0], p[1], p[2], function () { openSettingsPart(p[0]); }));
    });
    list.appendChild(ul);
    if (SESSION.version) list.appendChild(h('p', { 'class': 'hint app-version', text: 'Budget ' + SESSION.version }));
    list.hidden = !!SETTINGS_OPEN;
    $('settingsBack').hidden = !SETTINGS_OPEN;
    SETTINGS_PARTS.forEach(function (p) { $(p[0]).hidden = SETTINGS_OPEN !== p[0]; $(p[0]).classList.add('solo'); });
    $('h-settings').textContent = SETTINGS_OPEN ? parts.filter(function (p) { return p[0] === SETTINGS_OPEN; })[0][1] : 'Settings';
  }
  function openSettingsPart(id) {
    SETTINGS_OPEN = id; layoutSettings(); window.scrollTo(0, 0); $('settingsBack').focus();
  }
  function prefSelect(id, label, items, value, onSet, hint) {
    return h('div', {}, [h('label', { 'for': id, text: label }), selectInput(id, items, value, onSet, label),
      hint ? h('p', { 'class': 'hint', text: hint }) : null]);
  }
  function renderPrefs(root) {
    var p = SESSION.user.prefs, msg = h('p', { 'class': 'status', id: 'prefsMsg', role: 'status', 'aria-live': 'polite' });
    function set(k, v) { var c = {}; c[k] = v; savePrefs(c, null).then(function () { render(); setMsg('prefsMsg', 'Saved.', false); }).catch(showError); }
    root.appendChild(cardHead('h-prefs', 'Preferences'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Just for you. Other people in your household keep their own.' }));
    root.appendChild(h('div', { 'class': 'fields' }, [
      prefSelect('pref-start', 'Open on', [['overview', 'Overview'], ['purchases', 'Purchases'], ['bills', 'Bills and subscriptions'], ['reports', 'Reports']], p.start === 'subscriptions' ? 'bills' : p.start,
        function (v) { set('start', v); }, 'The tab you see when the app opens.'),
      prefSelect('pref-card', 'Default \u201cPaid with\u201d', [['0', 'The last one I used']].concat(acctItems()), String(p.card || 0),
        function (v) { set('card', +v); }, 'Picked for you in Add a purchase.'),
      prefSelect('pref-cents', 'Amounts', [['1', 'Show cents'], ['0', 'Round to whole dollars']], p.cents === false ? '0' : '1',
        function (v) { set('cents', v === '1'); }),
      prefSelect('pref-privacy', 'Hide amounts', [['0', 'Off'], ['1', 'Blur until tapped']], p.privacy ? '1' : '0',
        function (v) { set('privacy', v === '1'); }, 'For checking your budget around other people.')
    ]));
    root.appendChild(h('fieldset', { 'class': 'tools-pick' }, [h('legend', { text: 'Extra tools' }),
      h('p', { 'class': 'hint', text: 'Turn on the ones you use.' })].concat(TOOL_NAMES.map(function (x) {
        var cb = h('input', { type: 'checkbox', id: 'tool-' + x[0] });
        cb.checked = toolOn(x[0]);
        cb.addEventListener('change', function () {
          set('tools', TOOL_NAMES.filter(function (y) { return y[0] === x[0] ? cb.checked : toolOn(y[0]); }).map(function (y) { return y[0]; }));
        });
        return h('label', { 'class': 'check' }, [cb, document.createTextNode(x[1])]);
      }))));
    root.appendChild(msg);
  }
  var CURRENCY_NAMES = [['USD', 'US dollar ($)'], ['CAD', 'Canadian dollar'], ['EUR', 'Euro (\u20ac)'], ['GBP', 'British pound (\u00a3)'],
    ['AUD', 'Australian dollar'], ['NZD', 'New Zealand dollar'], ['MXN', 'Mexican peso'], ['JPY', 'Japanese yen (\u00a5)'],
    ['CHF', 'Swiss franc'], ['SEK', 'Swedish krona']];
  function renderBudgetPrefs(root) {
    var st = S.settings, viewer = SESSION.user.role === 'viewer';
    function save(c) {
      var b = { currency: st.currency || 'USD', warn_at: st.warn_at || 85 };
      Object.keys(c).forEach(function (k) { b[k] = c[k]; });
      api('PUT', '/api/budget-prefs', b).then(load).then(function () { setMsg('budgetMsg', 'Saved.', false); }).catch(showError);
    }
    root.appendChild(cardHead('h-budgetprefs', 'Budget'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Shared by everyone in ' + SESSION.user.household + '.' }));
    var cur = prefSelect('bp-currency', 'Currency', CURRENCY_NAMES, st.currency || 'USD', function (v) { save({ currency: v }); },
      'Changes how amounts are shown. It doesn\u2019t convert anything.');
    var warn = prefSelect('bp-warn', 'Warn me at', [75, 80, 85, 90, 95, 100].map(function (n) { return [String(n), n + '% of a limit']; }),
      String(st.warn_at || 85), function (v) { save({ warn_at: +v }); }, 'A category bar turns amber at this point.');
    if (viewer) [cur, warn].forEach(function (d) { d.querySelector('select').disabled = true; });
    root.appendChild(h('div', { 'class': 'fields' }, [cur, warn]));
    root.appendChild(h('p', { 'class': 'status', id: 'budgetMsg', role: 'status', 'aria-live': 'polite' }));
  }
  function renderData(root) {
    root.appendChild(cardHead('h-data', 'Your data'));
    root.appendChild(h('p', { 'class': 'lede', text: 'Everything stays on your own server. Download a full copy any time, to keep or to move somewhere else.' }));
    root.appendChild(h('a', { 'class': 'btn ghost', href: '/api/export', download: '', text: 'Download a copy (JSON)', onclick: function (e) {
      e.preventDefault();   // the whole budget in one file: needs a password typed in the last 15 minutes
      api('GET', '/api/me/recent').then(function (r) { return r.recent ? null : confirmPassword(); })
        .then(function () { location.href = '/api/export'; }).catch(function (err) { if (err.status !== 428) showError(err); });
    } }));
    root.appendChild(deleteBox());
    if (!SESSION.user.server_admin) return;   // backups and encryption are the server's, not a household's
    var line = h('p', { 'class': 'hint mt-s', text: 'Checking backups\u2026' });
    root.appendChild(line);
    var enc = h('p', { 'class': 'enc-line' });
    root.appendChild(enc);
    api('GET', '/api/admin/backups').then(function (b) {
      line.textContent = !b.enabled ? 'Automatic backups are turned off (BACKUP_DIR is empty).'
        : b.latest ? 'Automatic backups: the last one ran ' + b.latest + '. ' + b.count + ' kept.' : 'Automatic backups are on. The first one runs within the hour.';
      clear(enc);
      if (b.encrypted) {
        enc.appendChild(h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }));
        enc.appendChild(document.createTextNode('Encrypted on disk. The database and its backups can\u2019t be read without the key file, so keep a copy of that file somewhere safe.' +
          (b.plain_copies ? ' ' + b.plain_copies + (b.plain_copies === 1 ? ' older unencrypted copy is' : ' older unencrypted copies are') + ' still in the backups folder. Anyone with that folder can read ' + (b.plain_copies === 1 ? 'it.' : 'them.') : '')));
        if (b.plain_copies) enc.appendChild(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Remove unencrypted copies', onclick: function () {
          ask({ title: 'Remove the unencrypted copies?', text: 'They can be read by anyone who gets the backups folder. Your encrypted database and backups stay. This can\u2019t be undone.', yes: 'Remove them', no: 'Keep them', danger: true }).then(function (ok) {
            if (ok) api('DELETE', '/api/admin/backups/plain').then(function (r) { toast('Removed ' + r.removed.length + (r.removed.length === 1 ? ' copy.' : ' copies.')); clear($('dataRoot')); renderData($('dataRoot')); }).catch(showError);
          });
        } }));
      } else enc.appendChild(document.createTextNode('Not encrypted on disk. Set BUDGET_KEY_FILE on the server to turn it on.'));
      enc.className = 'enc-line ' + (b.encrypted ? 'on' : 'off');
    }).catch(function () { line.textContent = ''; });
    // the security log: who changed what about accounts and the server (never what was typed)
    var log = h('details', { 'class': 'sec-log mt-s' }, [h('summary', { text: 'Security log' })]);
    log.addEventListener('toggle', function () {
      if (!log.open || log.getAttribute('data-loaded')) return;
      log.setAttribute('data-loaded', '1');
      api('GET', '/api/admin/security-log').then(function (r) {
        var list = h('ul', { 'class': 'sec-log-list' });
        if (!r.events.length) list.appendChild(h('li', { text: 'Nothing yet.' }));
        r.events.forEach(function (e) {
          var when = new Date(e.at * 1000);
          list.appendChild(h('li', {}, [h('time', { datetime: when.toISOString(), text: when.toLocaleString() }), ' ',
            (e.actor ? e.actor + ': ' : '') + e.event + (e.ip ? ' (' + e.ip + ')' : '')]));
        });
        log.appendChild(h('p', { 'class': 'hint', text: 'Lockouts, password and two-step changes, people and access changes, and server settings. The last year is kept. Each sign-in is under Recent sign-ins.' }));
        log.appendChild(list);
      }).catch(showError);
    });
    root.appendChild(log);
  }

  /* Deleting data. One choice open at a time; the big ones ask for the household name, and
     anything that signs you out asks for your password too. */
  var DEL_OPEN = null;
  function deleteBox() {
    var box = h('div', { 'class': 'del-box', id: 'delBox' }), viewer = SESSION.user.role === 'viewer', house = SESSION.user.household;
    function redraw() { var old = $('delBox'); if (old) old.replaceWith(deleteBox()); }
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var choices = [];
    if (!viewer) choices.push(['month', 'Remove a month', 'That month\u2019s purchases, logged pay, hours and card payments.']);
    if (SESSION.user.is_admin && !SESSION.demo) choices.push(['history', 'Start over', 'Clears every purchase and all history. Your pay, cards, categories and bills stay.']);
    if (SESSION.user.is_admin) choices.push(['house', 'Delete this household', 'Everything in ' + house + ', and everyone\u2019s login in it.']);
    choices.push(['me', 'Delete my login', 'Just your account. The budget stays for the others in ' + house + '.']);
    box.appendChild(h('h3', { 'class': 'del-h', text: 'Delete data' }));
    choices.forEach(function (c) {
      var open = DEL_OPEN === c[0];
      var row = h('div', { 'class': 'del-row' + (open ? ' open' : '') }, [
        h('div', { 'class': 'del-top' }, [h('span', { 'class': 'del-txt' }, [h('strong', { text: c[1] }), h('span', { 'class': 'hint', text: c[2] })]),
          h('button', { 'class': 'btn ghost small', type: 'button', 'aria-expanded': open ? 'true' : 'false', text: open ? 'Cancel' : c[0] === 'month' ? 'Remove' : 'Delete',
            onclick: function () { DEL_OPEN = open ? null : c[0]; redraw(); var f = $('del-first'); if (f) f.focus(); } })])]);
      if (open) row.appendChild(deleteForm(c[0], house, msg, redraw));
      box.appendChild(row);
    });
    box.appendChild(msg);
    return box;
  }
  function deleteForm(kind, house, msg, redraw) {
    var form = h('form', { 'class': 'del-form', novalidate: '' }), parts = [];   // Enter confirms, like the button
    var typed = h('input', { type: 'text', id: kind === 'month' ? 'del-x' : 'del-first', autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' });
    var pass = h('input', { type: 'password', id: kind === 'me' ? 'del-first' : 'del-pass', autocomplete: 'current-password' });
    var pick = h('input', { type: 'month', id: 'del-first', value: month, max: S.today.slice(0, 7) });
    function fail(e) { setMsgEl(msg, plain(e), true); }
    function gone(text) { DEL_OPEN = null; notice(text); start(); }   // signed out: back to the sign-in page
    if (kind === 'month') parts.push(labeled('del-first', 'Which month', pick), labeled('del-x', 'Type the month again to confirm (like ' + month + ')', typed));
    if (kind === 'history' || kind === 'house') parts.push(labeled('del-first', 'Type ' + house + ' to confirm', typed));
    if (kind === 'history' || kind === 'house' || kind === 'me') parts.push(labeled(kind === 'me' ? 'del-first' : 'del-pass', 'Your password', pass));
    parts.push(h('p', { 'class': 'hint', text: 'This can\u2019t be undone. The daily backups keep a copy for up to 14 days, then it\u2019s gone for good.' }));
    var label = { month: 'Remove this month', history: 'Start over', house: 'Delete household', me: 'Delete my login' }[kind];
    parts.push(h('div', { 'class': 'del-actions' }, [
      h('a', { 'class': 'btn ghost small', href: '/api/export', download: '', text: 'Download a copy first' }),
      h('button', { 'class': 'btn danger', type: 'submit', text: label, 'data-busy-label': kind === 'month' ? 'Removing\u2026' : 'Deleting\u2026', onclick: function (e) {
        e.preventDefault();
        if (kind === 'month') {
          if (!/^\d{4}-\d{2}$/.test(pick.value)) return setMsgEl(msg, 'Pick a month.', true);
          if (typed.value.trim() !== pick.value) return setMsgEl(msg, 'Type ' + pick.value + ' to confirm.', true);
          var name = monthName(pick.value);
          return ask({ title: 'Remove everything logged in ' + name + '?', text: 'Purchases, pay and balances for that month. This can\u2019t be undone.', yes: 'Remove ' + name, no: 'Keep it', danger: true }).then(function (ok) {
            if (!ok) return;
            return api('POST', '/api/data/remove-month', { month: pick.value, confirm: typed.value }).then(function (r) {
              DEL_OPEN = null; return load().then(function () { notice('Removed ' + name + (r.purchases ? ', including ' + r.purchases + (r.purchases === 1 ? ' purchase.' : ' purchases.') : '.')); });
            }).catch(fail);
          });
        }
        if (kind === 'history') return api('POST', '/api/data/start-over', { confirm: typed.value, password: pass.value }).then(function () {
          DEL_OPEN = null; return load().then(function () { notice('All purchases and history are cleared. Your setup is still here.'); });
        }).catch(fail);
        if (kind === 'house') return api('POST', '/api/admin/delete-household', { confirm: typed.value, password: pass.value }).then(function () { gone(house + ' is deleted.'); }).catch(fail);
        return api('POST', '/api/me/delete', { password: pass.value }).then(function () { gone('Your login is deleted.'); }).catch(fail);
      } })]));
    parts.forEach(function (p) { form.appendChild(p); });
    if (!msg.id) msg.id = 'del-msg';   // the message sits below the form: tie it to the fields by hand
    [].forEach.call(form.querySelectorAll('input'), function (i) { i.setAttribute('aria-describedby', msg.id); });
    keyHints(form);
    form.addEventListener('submit', function (e) { e.preventDefault(); form.querySelector('.btn.danger').click(); });
    addReveal(form);
    return form;
  }

  /* ---------- your account and people (admin) ---------- */
  function pwInput(id, label, auto) {
    return labeled(id, label, h('input', { type: 'password', id: id, autocomplete: auto || 'new-password', maxlength: '256' }));
  }
  var ROLE_NAMES = [['admin', 'Admin'], ['editor', 'Can edit'], ['viewer', 'View only']];
  var ROLE_HINT = { admin: 'Can change everything, including people.', editor: 'Can add purchases and change the budget.', viewer: 'Can look, but not change anything.' };
  function cardHead(id, title, extra) { return h('div', { 'class': 'card-head' }, [h('h2', { id: id, text: title }), extra || null]); }

  function renderAccount(root) {
    var u = SESSION.user, pw = SESSION.mode === 'password';
    root.appendChild(cardHead('h-account', 'Account info'));
    root.appendChild(h('div', { 'class': 'me' }, [avatar(u, 'big'), h('div', {}, [
      h('div', { 'class': 'me-name', text: displayName(u) }),
      h('div', { 'class': 'hint', text: 'Signed in as ' + u.username + ' · ' + u.household + ' · ' + (ROLE_NAMES.filter(function (r) { return r[0] === u.role; })[0] || ['', ''])[1] })])]));

    // name
    var nameMsg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var nameIn = h('input', { type: 'text', id: 'me-name', maxlength: '40', value: u.prefs.name || '', placeholder: u.username, autocomplete: 'name' });
    var nameBtn = h('button', { 'class': 'btn ghost', type: 'button', text: 'Save name', onclick: function () {
      savePrefs({ name: nameIn.value }, null).then(function () { render(); setMsgEl($('me-name-msg'), 'Saved.', false); }).catch(function (e) { setMsgEl(nameMsg, plain(e), true); });
    } });
    nameMsg.id = 'me-name-msg';
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Display name' }),
      h('div', { 'class': 'inline-form' }, [labeled('me-name', 'Name shown in the app', nameIn), h('div', {}, [nameBtn])]),
      h('p', { 'class': 'hint', text: 'Leave blank to use your username.' }), nameMsg]));

    // icon
    var icons = h('div', { 'class': 'icon-choices', role: 'radiogroup', 'aria-label': 'Profile icon color' });
    Object.keys(ICON_COLORS).forEach(function (k) {
      var on = (u.prefs.icon || 'accent') === k;
      icons.appendChild(h('button', { type: 'button', role: 'radio', 'aria-checked': on ? 'true' : 'false', 'class': 'icon-choice', title: ICON_COLORS[k],
        'aria-label': ICON_COLORS[k], onclick: function () { savePrefs({ icon: k }, null).then(render).catch(showError); } },
        [h('span', { 'class': 'avatar', 'data-icon': k, 'aria-hidden': 'true', text: displayName(u).charAt(0).toUpperCase() })]));
    });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Profile icon' }), icons]));

    // password
    if (!pw) return;
    var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var btn = h('button', { 'class': 'btn ghost', type: 'submit', text: 'Change password', 'data-busy-label': 'Changing\u2026' });
    function changePassword() {
      var cur = $('me-cur').value, nw = $('me-new').value;
      var min = SESSION.user.pw_min || 15;   // 8 with two-step or a passkey; the server checks the rest
      if (nw.length < min) return setMsgEl(msg, 'The new password needs at least ' + min + ' characters.', true);
      if (nw !== $('me-new2').value) return setMsgEl(msg, 'The new passwords don’t match.', true);
      api('POST', '/api/password', { current: cur, new: nw }).then(function () {
        $('me-cur').value = $('me-new').value = $('me-new2').value = '';
        setMsgEl(msg, 'Password changed. Your other devices are signed out.', false);
      }).catch(function (e) { setMsgEl(msg, plain(e), true); });
    }
    var outMsg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var out = h('button', { 'class': 'btn ghost', type: 'button', text: 'Sign out other devices', onclick: function () {
      api('POST', '/api/me/sign-out-others', {}).then(function () { setMsgEl(outMsg, 'Done. Only this device is still signed in.', false); })
        .catch(function (e) { setMsgEl(outMsg, plain(e), true); });
    } });
    // your email: reset links and security alerts
    var em = h('input', { type: 'email', id: 'me-email', autocomplete: 'email', value: u.email || '', placeholder: 'you@example.com', maxlength: '254' });
    var emPass = h('input', { type: 'password', id: 'me-email-pass', autocomplete: 'current-password' });   // so a signed-in device alone can't move your reset links
    var emMsg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var emState = h('div', { 'class': 'mail-state' });
    function drawEm() {   // no address, waiting for the link, or confirmed
      clear(emState);
      var waiting = u.email && !u.email_ok;
      emState.appendChild(h('p', { 'class': waiting ? '' : 'hint', text: !u.email_on ? 'For password reset links and security alerts. This server doesn\u2019t send email yet; an admin can turn it on.'
        : !u.email ? 'Add your email so you can reset your own password if you forget it. Security alerts go there too.'
        : waiting ? 'Not confirmed yet. Open the link we sent to ' + u.email + ' to finish. Until then, reset links can\u2019t go there.'
        : 'Confirmed. Password reset links and security alerts go to ' + u.email + '.' }));
      if (waiting && u.email_on) emState.appendChild(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Send the link again', onclick: function () {
        api('POST', '/api/me/email/resend', {}).then(function () { setMsgEl(emMsg, 'Sent. Check your spam folder too.', false); }).catch(function (e) { setMsgEl(emMsg, plain(e), true); });
      } }));
    }
    drawEm();
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Email' }), emState,
      h('div', { 'class': 'inline-form mt-s' }, [labeled('me-email', 'Email address', em)].concat(pw ? [labeled('me-email-pass', 'Your password', emPass)] : []).concat([h('button', { 'class': 'btn ghost', type: 'button', text: 'Save', onclick: function () {
        api('PUT', '/api/me/email', { email: em.value.trim(), password: emPass.value }).then(function (r) {
          SESSION.user.email = u.email = r.email; SESSION.user.email_ok = u.email_ok = r.email_ok; emPass.value = ''; drawEm();
          setMsgEl(emMsg, !r.email ? 'Removed.' : r.sent ? 'Saved. Now open the link we just sent you.' : 'Saved.', false);
        }).catch(function (e) { setMsgEl(emMsg, plain(e), true); });
      } })])), emMsg]));
    if (pw) root.appendChild(passkeyBox());
    if (pw && SESSION.sso) root.appendChild(ssoBox());
    if (pw) root.appendChild(twoStepBox());
    // recent sign-in tries, so you'd notice someone guessing
    var recent = h('ul', { 'class': 'signins' }, [h('li', { 'class': 'hint', text: 'Loading\u2026' })]);
    api('GET', '/api/me/signins').then(function (r) {
      clear(recent);
      r.signins.forEach(function (x) {
        var when = new Date(x.at * 1000), dev = deviceName(x.agent);
        recent.appendChild(h('li', { 'class': 'signin' + (x.result === 0 ? ' bad' : '') }, [
          h('span', { 'class': 'signin-what', text: x.result === 0 ? 'Wrong password or code' : x.result === 2 ? 'Unlocked by an admin' : 'Signed in' }),
          h('span', { 'class': 'hint', text: when.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + (dev ? ' \u00b7 ' + dev : '') + (x.ip ? ' \u00b7 ' + x.ip : '') })]));
      });
      if (!r.signins.length) recent.appendChild(h('li', { 'class': 'hint', text: 'No sign-ins yet.' }));
    }).catch(function () { clear(recent); });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Recent sign-ins' }),
      h('p', { 'class': 'hint', text: 'Your last 10 tries. Anything you don\u2019t recognize? Change your password.' }), recent]));
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Devices' }),
      h('p', { 'class': 'hint', text: 'Lost a phone or used a shared computer? This signs you out everywhere except here.' }),
      h('div', { 'class': 'mt-s' }, [out]), outMsg]));
    // a real form, so Enter changes it and password managers recognise it
    var pwForm = h('form', { 'class': 'sub', novalidate: '' }, [h('h3', { text: 'Password' }),
      h('div', { 'class': 'fields' }, [pwInput('me-cur', 'Current password', 'current-password'), pwInput('me-new', 'New password'), pwInput('me-new2', 'New password again')]),
      h('div', { 'class': 'mt' }, [btn]), msg]);
    pwForm.addEventListener('submit', function (e) { e.preventDefault(); changePassword(); });
    root.appendChild(pwForm);
  }
  /* Two-step sign-in in Account info: off, setting up (QR code), backup codes, on. */
  var TWO = { stage: null, data: null };
  function qrSvg(rows) {   // drawn from the server's QR matrix, no HTML from the server
    var n = rows.length, q = 4, svgEl = s('svg', { viewBox: (-q) + ' ' + (-q) + ' ' + (n + 2 * q) + ' ' + (n + 2 * q), 'class': 'qr', role: 'img', 'aria-label': 'QR code for your authenticator app' });
    svgEl.appendChild(s('rect', { x: -q, y: -q, width: n + 2 * q, height: n + 2 * q, fill: '#fff' }));
    var d = '';
    rows.forEach(function (row, y) { for (var x = 0; x < row.length; x++) if (row[x] === '1') d += 'M' + x + ' ' + y + 'h1v1h-1z'; });
    svgEl.appendChild(s('path', { d: d, fill: '#000' }));
    return svgEl;
  }
  function twoStepBox() {
    var u = SESSION.user, box = h('div', { 'class': 'sub two-step', id: 'twoStep' }), msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    function redraw() { var old = $('twoStep'); if (old) old.replaceWith(twoStepBox()); }
    function withPassword(label, go) {   // a small inline password check before a sensitive change
      var pin = h('input', { type: 'password', id: 'ts-pass', autocomplete: 'current-password', 'aria-label': 'Your password' });
      var row = h('div', { 'class': 'inline-form' }, [labeled('ts-pass', 'Your password', pin), h('button', { 'class': 'btn', type: 'button', text: label, onclick: function () { go(pin.value); } })]);
      box.appendChild(row); pin.focus();
    }
    box.appendChild(h('h3', { text: 'Two-step sign-in' }));
    if (TWO.stage === 'codes') {
      box.appendChild(h('p', { 'class': 'hint', text: 'Save these backup codes somewhere safe, like your password manager. Each one works once if you can\u2019t use your phone. They won\u2019t be shown again.' }));
      box.appendChild(h('ul', { 'class': 'backup-codes num' }, TWO.data.map(function (c) { return h('li', { text: c }); })));
      box.appendChild(h('div', { 'class': 'inline-form' }, [
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Copy codes', onclick: function () {
          try { navigator.clipboard.writeText(TWO.data.join('\n')).then(function () { setMsgEl(msg, 'Copied.', false); }); } catch (e) { setMsgEl(msg, 'Select the codes and copy them.', true); } } }),
        h('button', { 'class': 'btn', type: 'button', text: 'I saved them', onclick: function () { TWO = { stage: null, data: null }; redraw(); } })]));
    } else if (TWO.stage === 'setup') {
      var d = TWO.data, code = h('input', { 'class': 'code-input', type: 'text', id: 'ts-code', inputmode: 'numeric', autocomplete: 'one-time-code', maxlength: '6' });
      box.appendChild(h('ol', { 'class': 'ts-steps' }, [
        h('li', { text: 'Open an authenticator app (Google Authenticator, 1Password, Apple Passwords or similar) and scan this code.' }),
        h('li', {}, ['On this phone? ', h('a', { href: d.uri, text: 'Add it to your authenticator app' }), '. Or type this key: ', h('code', { 'class': 'ts-key', text: d.secret.replace(/(.{4})/g, '$1 ').trim() })]),
        h('li', { text: 'Type the 6-digit code the app shows.' })]));
      box.appendChild(qrSvg(d.qr));
      box.appendChild(h('div', { 'class': 'inline-form' }, [labeled('ts-code', 'Code', code),
        h('button', { 'class': 'btn', type: 'button', text: 'Turn on', onclick: function () {
          api('POST', '/api/me/two-step/confirm', { code: code.value.trim() }).then(function (r) {
            SESSION.user.two_step = true; TWO = { stage: 'codes', data: r.backup_codes }; redraw(); toast('Two-step sign-in is on.');
          }).catch(function (e) { setMsgEl(msg, plain(e), true); });
        } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { TWO = { stage: null, data: null }; redraw(); } })]));
    } else if (u.two_step) {
      box.appendChild(h('p', { 'class': 'ts-on' }, [h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }), 'On. Signing in asks for a code from your authenticator app.']));
      box.appendChild(h('div', { 'class': 'inline-form' }, [
        h('button', { 'class': 'btn ghost', type: 'button', text: 'New backup codes', onclick: function () {
          withPassword('Make new codes', function (p) {
            api('POST', '/api/me/two-step/codes', { password: p }).then(function (r) { TWO = { stage: 'codes', data: r.backup_codes }; redraw(); })
              .catch(function (e) { setMsgEl(msg, plain(e), true); });
          }); } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Turn off', onclick: function () {
          withPassword('Turn off two-step', function (p) {
            api('POST', '/api/me/two-step/off', { password: p }).then(function () { SESSION.user.two_step = false; redraw(); toast('Two-step sign-in is off.'); })
              .catch(function (e) { setMsgEl(msg, plain(e), true); });
          }); } })]));
    } else {
      box.appendChild(h('p', { 'class': 'hint', text: 'Asks for a 6-digit code from an app on your phone when you sign in, so a stolen password isn\u2019t enough. Strongly worth it if this app can be reached from the internet.' }));
      box.appendChild(h('div', { 'class': 'mt-s' }, [h('button', { 'class': 'btn', type: 'button', text: 'Turn on two-step sign-in', onclick: function () {
        withPassword('Continue', function (p) {
          api('POST', '/api/me/two-step/start', { password: p }).then(function (r) { TWO = { stage: 'setup', data: r }; redraw(); var c = $('ts-code'); if (c) c.focus(); })
            .catch(function (e) { setMsgEl(msg, plain(e), true); });
        }); } })]));
    }
    box.appendChild(msg);
    return box;
  }
  /* Passkeys in Account info: the list, Remove, and Add (after your password). */
  function passkeyBox() {
    var box = h('div', { 'class': 'sub', id: 'passkeys' }), msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    function day(t) { return new Date(t * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }); }
    box.appendChild(h('h3', { text: 'Passkeys' }));
    box.appendChild(h('p', { 'class': 'hint', text: 'Sign in with Face ID, a fingerprint or your phone\u2019s PIN instead of typing your password. A passkey can\u2019t be guessed or phished, and it skips the two-step code. Your password still works as a backup.' }));
    if (!canPasskey()) {
      box.appendChild(h('p', { 'class': 'hint', text: location.protocol === 'http:' ? 'Passkeys only work on the app\u2019s https address. Open it that way to add one.' : 'This browser can\u2019t use passkeys.' }));
      return box;
    }
    var list = h('ul', { 'class': 'signins' }, [h('li', { 'class': 'hint', text: 'Loading\u2026' })]);
    function fill(rows) {
      clear(list);
      rows.forEach(function (p) {
        list.appendChild(h('li', { 'class': 'signin' }, [h('span', { 'class': 'signin-what', text: p.name }),
          h('span', { 'class': 'hint', text: 'Added ' + day(p.created_at) + (p.used_at ? ' \u00b7 last used ' + day(p.used_at) : '') }),
          h('button', { 'class': 'linkbtn small', type: 'button', text: 'Remove', 'aria-label': 'Remove passkey ' + p.name, onclick: function () {
            api('DELETE', '/api/me/passkeys/' + p.id).then(function (r) { fill(r.passkeys); toast('Passkey removed. Also delete it from your phone or password manager.'); })
              .catch(function (e) { setMsgEl(msg, plain(e), true); }); } })]));
      });
      if (!rows.length) list.appendChild(h('li', { 'class': 'hint', text: 'None yet.' }));
    }
    api('GET', '/api/me/passkeys').then(function (r) { fill(r.passkeys); }).catch(function () { clear(list); });
    box.appendChild(list);
    var add = h('button', { 'class': 'btn', type: 'button', text: 'Add a passkey', onclick: function () {
      add.hidden = true;
      var pin = h('input', { type: 'password', id: 'pk-pass', autocomplete: 'current-password' });
      function go() {
        addPasskey(pin.value).then(function (r) { fill(r.passkeys); pin.value = ''; row.remove(); add.hidden = false; toast('Passkey added. Next time, tap \u201cSign in with a passkey\u201d.'); })
          .catch(function (e) { pin.value = ''; setMsgEl(msg, passkeyMsg(e), true); });
      }
      pin.addEventListener('keydown', function (e) { if (e.key === 'Enter') go(); });
      var row = h('div', { 'class': 'inline-form' }, [labeled('pk-pass', 'Your password', pin), h('button', { 'class': 'btn', type: 'button', text: 'Continue', onclick: go }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { row.remove(); add.hidden = false; setMsgEl(msg, '', false); } })]);
      add.after(row); pin.focus();
    } });
    box.appendChild(h('div', { 'class': 'mt-s' }, [add]));
    box.appendChild(msg);
    return box;
  }
  /* Sign in through the server's identity provider (OIDC): link once with your password, or unlink. */
  function ssoBox() {
    var name = SESSION.sso, box = h('div', { 'class': 'sub', id: 'ssoBox' }), msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
    var state = h('p', { 'class': 'hint', text: 'Loading\u2026' }), act = h('div', { 'class': 'mt-s' });
    box.appendChild(h('h3', { text: name }));
    box.appendChild(h('p', { 'class': 'hint', text: 'Sign in with your ' + name + ' account instead of your password. If you turned on two-step sign-in, it still asks for your code. Your password keeps working.' }));
    box.appendChild(state); box.appendChild(act); box.appendChild(msg);
    function day(t) { return new Date(t * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }); }
    function fill(r) {
      clear(act);
      if (r.linked) {
        state.textContent = 'Linked' + (r.linked.label ? ' to ' + r.linked.label : '') + ' on ' + day(r.linked.created_at) + (r.linked.used_at ? ' \u00b7 last used ' + day(r.linked.used_at) : '') + '.';
        act.appendChild(h('button', { 'class': 'btn ghost', type: 'button', text: 'Unlink', onclick: function () {
          api('DELETE', '/api/me/oidc').then(function (x) { fill(x); toast('Unlinked. Sign in with your password from now on.'); }).catch(function (e) { setMsgEl(msg, plain(e), true); });
        } }));
        return;
      }
      state.textContent = 'Not linked.';
      var link = h('button', { 'class': 'btn', type: 'button', text: 'Link ' + name, onclick: function () {
        link.hidden = true;
        var pin = h('input', { type: 'password', id: 'sso-pass', autocomplete: 'current-password' });
        function go() {
          api('POST', '/api/me/oidc/start', { password: pin.value }).then(function (x) { pin.value = ''; location.assign(x.url); })
            .catch(function (e) { pin.value = ''; setMsgEl(msg, plain(e), true); });
        }
        pin.addEventListener('keydown', function (e) { if (e.key === 'Enter') go(); });
        var row = h('div', { 'class': 'inline-form' }, [labeled('sso-pass', 'Your password', pin), h('button', { 'class': 'btn', type: 'button', text: 'Continue', onclick: go }),
          h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { row.remove(); link.hidden = false; setMsgEl(msg, '', false); } })]);
        act.appendChild(row); pin.focus();
      } });
      act.appendChild(link);
    }
    api('GET', '/api/me/oidc').then(fill).catch(function (e) { state.textContent = plain(e); });
    return box;
  }
  function deviceName(agent) {   // a short, friendly name for a browser's user agent
    agent = agent || '';
    var os = /iPhone/.test(agent) ? 'iPhone' : /iPad/.test(agent) ? 'iPad' : /Android/.test(agent) ? 'Android' : /Mac OS X/.test(agent) ? 'Mac' : /Windows/.test(agent) ? 'Windows' : /Linux/.test(agent) ? 'Linux' : '';
    var br = /Edg\//.test(agent) ? 'Edge' : /Firefox\//.test(agent) ? 'Firefox' : /Chrome\//.test(agent) ? 'Chrome' : /Safari\//.test(agent) ? 'Safari' : '';
    return [br, os].filter(Boolean).join(' on ') || (agent && agent.length < 40 ? agent : '');
  }
  /* Invite someone: a one-time link to share your budget or start their own. */
  var INV = { open: false, where: 'mine', role: 'editor', days: 7, link: null, addr: null };
  function inviteBox() {
    var box = h('div', { 'class': 'invite', id: 'inviteBox' });
    function redraw() { var old = $('inviteBox'); if (old) old.replaceWith(inviteBox()); }
    if (INV.link) {
      box.appendChild(h('p', { 'class': 'ts-on' }, [h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }),
        'Invite link ready. It works once, for ' + (INV.days === 1 ? '1 day.' : INV.days + ' days.')]));
      var linkIn = h('input', { type: 'text', id: 'inv-link', readonly: '', value: INV.link, 'aria-label': 'Invite link' });
      linkIn.addEventListener('focus', function () { linkIn.select(); });
      var copy = h('button', { 'class': 'btn', type: 'button', text: 'Copy link', onclick: function () {
        try { navigator.clipboard.writeText(INV.link).then(function () { copy.textContent = 'Copied'; }); } catch (e) { linkIn.select(); } } });
      var row = [copy];
      if (navigator.share) row.push(h('button', { 'class': 'btn ghost', type: 'button', text: 'Share\u2026', onclick: function () {
        navigator.share({ title: 'Budget invite', text: 'Here\u2019s your link to the budget app:', url: INV.link }).catch(function () {}); } }));
      row.push(h('button', { 'class': 'btn ghost', type: 'button', text: 'Done', onclick: function () { INV = { open: false, where: 'mine', role: 'editor', days: 7, link: null, addr: INV.addr }; redraw(); load(); } }));
      box.appendChild(linkIn); box.appendChild(h('div', { 'class': 'inline-form mt-s' }, row));
      box.appendChild(h('p', { 'class': 'hint', text: 'Send it however you like: a text, an email or a chat. They pick their own username and password.' }));
      if (!SESSION.email_reset && !SESSION.user.server_admin) box.appendChild(h('p', { 'class': 'hint', text: 'If they forget their password, an admin can make them a reset link in Settings, under People and sharing.' }));
      return box;
    }
    if (!INV.open) {
      box.appendChild(h('button', { 'class': 'btn', type: 'button', id: 'inv-open', text: 'Invite someone', onclick: function () {
        INV.open = true; redraw();
      } }));
    } else {
      box.appendChild(h('h3', { text: 'Invite someone' }));
      var pick = h('div', { 'class': 'styles inv-pick' });
      if (!SESSION.user.server_admin) INV.where = 'mine';   // only the server's admin starts new households
      [['mine', 'Share my budget', 'They see and add to the same budget as you, like a partner.'],
       ['new', 'Their own budget', 'A separate budget only they see. You won\u2019t see their numbers.']].filter(function (o) {
        return o[0] === 'mine' || SESSION.user.server_admin; }).forEach(function (o) {
        var rb = h('input', { type: 'radio', name: 'inv-where', value: o[0] }); rb.checked = INV.where === o[0];
        rb.addEventListener('change', function () { INV.where = o[0]; redraw(); });
        pick.appendChild(h('label', { 'class': 'style' }, [rb, h('span', {}, [h('strong', { text: o[1] }), o[2]])]));
      });
      box.appendChild(pick);
      var opts = [];
      if (INV.where === 'mine') opts.push(h('div', {}, [h('label', { 'for': 'inv-role', text: 'What they can do' }),
        selectInput('inv-role', ROLE_NAMES, INV.role, function (v) { INV.role = v; }, 'What they can do')]));
      opts.push(h('div', {}, [h('label', { 'for': 'inv-days', text: 'Link works for' }),
        selectInput('inv-days', [[1, '1 day'], [3, '3 days'], [7, '7 days'], [30, '30 days']], INV.days, function (v) { INV.days = +v; }, 'Link works for')]));
      box.appendChild(h('div', { 'class': 'fields' }, opts));
      // where the link opens: your domain for people outside your home, or this server on your network
      var addr = h('input', { type: 'url', id: 'inv-addr', value: INV.addr || location.origin, autocapitalize: 'none', spellcheck: 'false' });
      addr.addEventListener('input', function () { INV.addrTyped = true; });
      if (SESSION.user.server_admin) box.appendChild(h('div', { 'class': 'fields' }, [labeled('inv-addr', 'Link address', addr,
        'Your domain (like https://budget.example.com) if they\u2019re outside your home, or this server\u2019s address on your home network. It\u2019s remembered for next time and for reset emails.')]));
      if (INV.addr === null) api('GET', '/api/admin/app-url').then(function (r) { INV.addr = r.url || location.origin; if (!INV.addrTyped) addr.value = INV.addr; }).catch(function () {});
      var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
      box.appendChild(h('div', { 'class': 'inline-form mt-s' }, [
        h('button', { 'class': 'btn', type: 'button', text: 'Make the link', onclick: function () {
          var base = addr.value.trim().replace(/\/+$/, '');
          if (!/^https?:\/\/[A-Za-z0-9.:\[\]-]+(\/[A-Za-z0-9._~\/-]*)?$/.test(base)) return setMsgEl(msg, 'Type the address like https://budget.example.com or http://192.168.1.20:8000.', true);
          var remember = base !== INV.addr && SESSION.user.server_admin ? api('PUT', '/api/admin/app-url', { url: base }) : Promise.resolve();
          remember.then(function () { return api('POST', '/api/admin/invites', { where: INV.where, role: INV.role, days: INV.days }); }).then(function (r) {
            INV.addr = base; INV.link = base + '/?invite=' + r.token; redraw();
          }).catch(function (e) { setMsgEl(msg, plain(e), true); });
        } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { INV.open = false; redraw(); } })]));
      box.appendChild(msg);
    }
    // links that haven't been used yet
    var pending = h('ul', { 'class': 'signins' });
    box.appendChild(pending);
    api('GET', '/api/admin/invites').then(function (r) {
      r.invites.forEach(function (x) {
        var days = Math.max(1, Math.round((x.expires_at * 1000 - Date.now()) / 864e5));
        pending.appendChild(h('li', { 'class': 'signin inv-row' }, [
          h('span', { 'class': 'signin-what', text: x.household ? 'Invite to share ' + x.household + ' (' + (ROLE_NAMES.filter(function (q) { return q[0] === x.role; })[0] || ['', x.role])[1].toLowerCase() + ')' : 'Invite to start their own budget' }),
          h('span', { 'class': 'hint', text: 'Not used yet \u00b7 works ' + days + ' more day' + (days === 1 ? '' : 's') + ' \u00b7 ' }, [
            h('button', { 'class': 'linkbtn small', type: 'button', text: 'Cancel invite', onclick: function () {
              api('DELETE', '/api/admin/invites/' + x.id).then(redraw).catch(showError); } })])]));
      });
    }).catch(function () {});
    return box;
  }

  /* Email setup (admins): pick the mail service you already use, add an app password, test. */
  var MAIL_EDIT = false, MAIL_PROVIDER = 'gmail', MAIL_HOST = 'mailBox';
  // Each step: [what to do, a link to the right page (or null), the link's label].
  var MAIL_LAST = [['Check the App address below. It’s the address you type to open this app, and it’s filled in for you.'],
    ['Tap Save and send a test, then look for the test email in your inbox.']];
  var MAIL_HELP = {
    gmail: [['Turn on 2-Step Verification for your Google account. Skip this if it’s already on.', 'https://myaccount.google.com/signinoptions/twosv', 'Open Google security'],
      ['Make an app password. Name it Budget and tap Create.', 'https://myaccount.google.com/apppasswords', 'Open app passwords'],
      ['Copy the 16 letters Google shows you and paste them below with your Gmail address. Spaces are fine.']].concat(MAIL_LAST),
    icloud: [['Make an app-specific password. Sign in, choose Sign-In and Security, then App-Specific Passwords, and name it Budget.', 'https://account.apple.com', 'Open Apple Account'],
      ['Copy the password Apple shows you and paste it below with your @icloud.com address.']].concat(MAIL_LAST),
    yahoo: [['Open Account Security in Yahoo and choose Generate app password. Name it Budget.', 'https://login.yahoo.com/account/security', 'Open Yahoo security'],
      ['Copy the password Yahoo shows you and paste it below with your Yahoo address.']].concat(MAIL_LAST),
    other: [['Find your mail provider’s SMTP settings in its help pages: the server name, the port and the security type.'],
      ['Make an app password if your provider offers one. It’s safer than your normal password.'],
      ['Fill in the boxes below. Most providers use port 587 with STARTTLS, or 465 with SSL.']].concat(MAIL_LAST)
  };
  var MAIL_HOW = ['The app signs in to your email account with an app password. That’s a separate password made just for this app. You can delete it any time without changing your real password.',
    'It only sends two kinds of email: password reset links and security alerts, like a locked account. It never reads your mail.',
    'The app password is stored encrypted on your server.',
    'Reset links point to the App address, so it has to be the address people use to open the app.',
    'You can turn email off any time here in Settings.'];
  function mailStep(st) {
    return h('li', {}, [st[0]].concat(st[1] ? [h('br'), h('a', { 'class': 'btn ghost small mail-link', href: st[1], target: '_blank', rel: 'noopener noreferrer', text: st[2] })] : []));
  }
  function drawMailBox(id) {
    if (id) MAIL_HOST = id;
    var box = $(MAIL_HOST); if (!box) return;
    clear(box); box.appendChild(h('h3', { text: 'Email' })); box.appendChild(h('p', { 'class': 'hint', text: 'Checking\u2026' }));
    api('GET', '/api/admin/email').then(function (r) {
      clear(box); box.appendChild(h('h3', { text: 'Email' }));
      var msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' });
      var testBtn = h('button', { 'class': 'btn ghost', type: 'button', text: 'Send me a test email', onclick: function () {
        setMsgEl(msg, 'Sending\u2026', false);
        api('POST', '/api/admin/email/test', {}).then(function () { setMsgEl(msg, 'Sent. Check your inbox.', false); }).catch(function (e) { setMsgEl(msg, plain(e), true); });
      } });
      var names = { gmail: 'Gmail', icloud: 'iCloud Mail', yahoo: 'Yahoo Mail', other: r.host };
      if (r.source === 'env') {
        box.appendChild(h('p', { 'class': 'hint', text: 'Email is set in the server\u2019s .env file and sends from ' + r.address + '. Change it there.' }));
        box.appendChild(h('div', { 'class': 'mt-s' }, [testBtn])); box.appendChild(msg); return;
      }
      if (r.enabled && !MAIL_EDIT) {
        box.appendChild(h('p', { 'class': 'ts-on' }, [h('span', { 'class': 'pay-done-ico', 'aria-hidden': 'true', text: '\u2713 ' }), 'On. Sending from ' + r.address + ' through ' + names[r.provider] + '.']));
        box.appendChild(h('p', { 'class': 'hint', text: r.reset_ready ? 'People can reset their own password, and get alerts about their account.' : 'Add the app address so reset links know where to point.' }));
        box.appendChild(h('div', { 'class': 'inline-form' }, [testBtn,
          h('button', { 'class': 'btn ghost', type: 'button', text: 'Change', onclick: function () { MAIL_EDIT = true; MAIL_PROVIDER = r.provider || 'gmail'; drawMailBox(); } }),
          h('button', { 'class': 'btn ghost', type: 'button', text: 'Turn off', onclick: function () {
            ask({ title: 'Turn off email?', text: 'Password resets will go through an admin again.', yes: 'Turn off email', no: 'Keep it on' }).then(function (ok) {
              if (ok) api('DELETE', '/api/admin/email').then(function () { drawMailBox(); toast('Email is off.'); }).catch(function (e) { setMsgEl(msg, plain(e), true); });
            });
          } })]));
        box.appendChild(msg); return;
      }
      // the setup form
      box.appendChild(h('p', { 'class': 'hint', text: 'Turn this on so people can reset their own password. The app sends those emails from an email account you already have, so there\u2019s nothing to pay for.' }));
      box.appendChild(h('details', { 'class': 'mail-how' }, [h('summary', { text: 'How does this work?' }), h('ul', {}, MAIL_HOW.map(function (t) { return h('li', { text: t }); }))]));
      var seg = h('div', { 'class': 'chips mail-pick', role: 'group', 'aria-label': 'Mail service' });
      [['gmail', 'Gmail'], ['icloud', 'iCloud'], ['yahoo', 'Yahoo'], ['other', 'Other']].forEach(function (p) {
        seg.appendChild(h('button', { 'class': 'chip', type: 'button', 'aria-pressed': MAIL_PROVIDER === p[0] ? 'true' : 'false', text: p[1],
          onclick: function () { MAIL_PROVIDER = p[0]; drawMailBox(); } }));
      });
      box.appendChild(seg);
      box.appendChild(h('ol', { 'class': 'ts-steps' }, MAIL_HELP[MAIL_PROVIDER].map(mailStep)));
      var addr = h('input', { type: 'email', id: 'mail-addr', autocomplete: 'off', value: r.address || '', placeholder: MAIL_PROVIDER === 'icloud' ? 'you@icloud.com' : MAIL_PROVIDER === 'yahoo' ? 'you@yahoo.com' : 'you@gmail.com' });
      var pass = h('input', { type: 'password', id: 'mail-pass', autocomplete: 'new-password', placeholder: r.enabled ? 'Saved (leave blank to keep it)' : '' });
      var fields = [labeled('mail-addr', 'Email address', addr, 'The account the emails come from.'),
        labeled('mail-pass', 'App password', pass, MAIL_PROVIDER === 'gmail' ? 'The 16 letters from Google, not your Gmail password.' : 'The app password you just made, not your normal password.')];
      var host, port, sec, user;
      if (MAIL_PROVIDER === 'other') {
        user = h('input', { type: 'text', id: 'mail-user', autocomplete: 'off', value: r.provider === 'other' ? r.username : '', autocapitalize: 'none', spellcheck: 'false' });
        fields.splice(1, 0, labeled('mail-user', 'Username (optional)', user, 'Only if your provider gives you one to sign in with. Blank uses the email address.'));
        host = h('input', { type: 'text', id: 'mail-host', value: r.provider === 'other' ? r.host : '', placeholder: 'smtp.example.com', autocapitalize: 'none', spellcheck: 'false' });
        port = h('input', { type: 'text', id: 'mail-port', inputmode: 'numeric', value: String(r.provider === 'other' ? r.port : 587) });
        sec = selectInput('mail-sec', [['starttls', 'STARTTLS (usually port 587)'], ['ssl', 'SSL (usually port 465)'], ['none', 'None (only for a mail server on your home network)']], r.provider === 'other' ? r.security : 'starttls', function () {}, 'Security');
        fields.push(labeled('mail-host', 'Mail server', host), labeled('mail-port', 'Port', port), h('div', {}, [h('label', { 'for': 'mail-sec', text: 'Security' }), sec]));
      }
      var url = h('input', { type: 'url', id: 'mail-url', value: r.app_url || location.origin, autocapitalize: 'none', spellcheck: 'false' });
      fields.push(labeled('mail-url', 'App address', url, 'Where people open this app. Reset links point here.'));
      box.appendChild(h('div', { 'class': 'fields' }, fields));
      if (!r.encrypted) box.appendChild(h('p', { 'class': 'hint warn-text', text: 'This server\u2019s database isn\u2019t encrypted yet, so the app password would be stored without encryption.' }));
      var go = h('button', { 'class': 'btn', type: 'button', text: 'Save and send a test', onclick: function () {
        setMsgEl(msg, 'Sending a test email\u2026', false); go.disabled = true;
        api('PUT', '/api/admin/email', { provider: MAIL_PROVIDER, address: addr.value.trim(), password: pass.value.replace(/\s+/g, MAIL_PROVIDER === 'gmail' ? '' : ' ').trim(),
          username: user ? user.value.trim() : '', host: host ? host.value.trim() : '', port: port ? +port.value || 587 : 587, security: sec ? sec.value : 'starttls', app_url: url.value.trim() })
          .then(function (res) { MAIL_EDIT = false; drawMailBox(); toast('Email is on. A test went to ' + res.sent_to + '.'); })
          .catch(function (e) { go.disabled = false; setMsgEl(msg, plain(e), true); });
      } });
      box.appendChild(h('div', { 'class': 'inline-form mt-s' }, [go, MAIL_EDIT ? h('button', { 'class': 'btn ghost', type: 'button', text: 'Cancel', onclick: function () { MAIL_EDIT = false; drawMailBox(); } }) : null]));
      box.appendChild(msg);
    }).catch(function () { clear(box); });
  }
  /* Security alerts (a locked sign-in, a password change...) wait in the app until seen, so they
     reach people with or without email. */
  function showNotices() {
    var d = $('noticeSheet');
    if (d.open || document.querySelector('dialog[open]')) return;
    var list = $('noticeList'); clear(list);
    SESSION.user.notices.forEach(function (n) {
      list.appendChild(h('li', {}, [h('h3', { text: n.title }),
        h('p', { 'class': 'hint', text: new Date(n.at * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) }),
        h('p', { text: n.body })]));
    });
    d.showModal();
  }
  function noticesSeen() {
    var ids = (SESSION.user.notices || []).map(function (n) { return n.id; });
    SESSION.user.notices = [];
    if (ids.length) api('POST', '/api/me/notices/seen', { ids: ids }).catch(function () {});
  }
  /* A one-time reset link the admin sends however they like, so nobody needs email to get back in. */
  function resetLinkBox(u) {
    var box = h('div', { 'class': 'reset-link' });
    var go = h('button', { 'class': 'btn ghost small', type: 'button', text: 'Reset link', onclick: function () {
      api('POST', '/api/admin/users/' + u.id + '/reset-link', {}).then(function (r) {
        var url = location.origin + '/?reset=' + r.token, who = u.name || u.username;
        var row0 = box.closest('li.user'), home = box.parentNode;
        clear(box); box.classList.add('open');
        if (row0) row0.appendChild(box);   // the link gets its own full-width row under the person
        var linkIn = h('input', { type: 'text', readonly: '', value: url, 'aria-label': 'Reset link for ' + u.username });
        linkIn.addEventListener('focus', function () { linkIn.select(); });
        var copy = h('button', { 'class': 'btn small', type: 'button', text: 'Copy link', onclick: function () {
          try { navigator.clipboard.writeText(url).then(function () { copy.textContent = 'Copied'; }); } catch (e) { linkIn.select(); } } });
        var row = [copy];
        if (navigator.share) row.push(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Share\u2026', onclick: function () {
          navigator.share({ title: 'Reset your budget password', text: 'Open this to choose a new password for the budget app. It works once, for ' + r.hours + ' hours.', url: url }).catch(function () {}); } }));
        row.push(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Done', onclick: function () { clear(box); box.classList.remove('open'); box.appendChild(go); if (home) home.insertBefore(box, home.firstChild); go.focus(); } }));
        box.appendChild(linkIn); box.appendChild(h('div', { 'class': 'inline-form mt-s' }, row));
        box.appendChild(h('p', { 'class': 'hint', text: 'Send it to ' + who + ' however you like, like a text. They open it and pick a new password. It works once, for ' + r.hours + ' hours, and making a new one cancels this one.' }));
        linkIn.focus();
      }).catch(showError);
    } });
    box.appendChild(go);
    return box;
  }
  function setMsgEl(m, text, isErr) { m.textContent = text; m.className = 'status' + (isErr ? ' err' : ''); }

  function renderPeople(root) {
    if (!S.admin) return;
    var pw = SESSION.mode === 'password';
    root.appendChild(cardHead('h-people', 'Manage users'));
    root.appendChild(h('p', { 'class': 'lede', text: (SESSION.user.server_admin ? 'Everyone in the same household shares one budget. Pick New household to give someone their own.'
      : 'The people who share ' + SESSION.user.household + '.') + (pw ? '' : ' Usernames are email addresses, and Cloudflare Access must let them in too.') }));
    if (pw) root.appendChild(inviteBox());
    var list = h('ul', { 'class': 'userlist' });
    S.admin.users.forEach(function (u) {
      var me = u.username === SESSION.user.username;
      var role = selectInput('user-role-' + u.id, ROLE_NAMES, u.role, function (v) {
        api('PUT', '/api/admin/users/' + u.id + '/role', { role: v }).then(load)
          .then(function () { notice((u.name || u.username) + ' is now ' + ROLE_NAMES.filter(function (r) { return r[0] === v; })[0][1].toLowerCase() + '.'); })
          .catch(refused);
      }, 'Access for ' + u.username);
      if (me) { role.disabled = true; role.title = 'Another admin can change your access.'; }
      var actions = h('div', { 'class': 'user-actions' });
      if (u.locked_for) actions.appendChild(h('button', { 'class': 'btn small', type: 'button', text: 'Unlock', onclick: function () {
        api('POST', '/api/admin/users/' + u.id + '/unlock', {}).then(load).then(function () { notice(u.username + ' can sign in again.'); }).catch(showError); } }));
      if (!me && pw) {
        actions.appendChild(resetLinkBox(u));
        var inp = h('input', { type: 'password', id: 'user-pw-' + u.id, autocomplete: 'new-password', placeholder: 'New password', 'aria-label': 'New password for ' + u.username });
        actions.appendChild(h('details', { 'class': 'reset' }, [h('summary', { text: 'Set a password' }), h('div', { 'class': 'inline-form' }, [inp,
          h('button', { 'class': 'btn ghost small', type: 'button', text: 'Set', onclick: function () {
            if (inp.value.length < 8) return showError(new Error('Passwords need at least 15 characters, or 8 if they use two-step sign-in or a passkey.'));
            api('PUT', '/api/admin/users/' + u.id + '/password', { password: inp.value })
              .then(function () { inp.value = ''; notice('Password set for ' + u.username + '. They’ve been signed out.'); }).catch(showError);
          } })])]));
      }
      if (!me && u.two_step) actions.appendChild(h('button', { 'class': 'btn ghost small', type: 'button', text: 'Turn off two-step', onclick: function () {
        ask({ title: 'Turn off two-step sign-in for ' + u.username + '?', text: 'Only do this if they lost their phone and their backup codes.', yes: 'Turn it off', no: 'Keep it on', danger: true }).then(function (ok) {
          if (ok) api('POST', '/api/admin/users/' + u.id + '/two-step-off', {}).then(load).then(function () { notice('Two-step sign-in is off for ' + u.username + '.'); }).catch(showError);
        }); } }));
      if (!me) actions.appendChild(rmButton(u.username, '/api/admin/users/' + u.id));
      list.appendChild(h('li', { 'class': 'user' }, [
        avatar({ name: u.name || u.username, icon: u.icon }),
        h('div', { 'class': 'user-main' }, [h('span', { 'class': 'user-name', text: (u.name || u.username) + (me ? ' (you)' : '') }),
          h('span', { 'class': 'hint', text: u.username + ' · ' + u.household }),
          u.locked_for ? h('span', { 'class': 'user-locked', text: 'Locked for ' + u.locked_for + ' after too many wrong tries' }) : null,
          u.two_step ? h('span', { 'class': 'hint', text: 'Two-step sign-in on' }) : null]),
        h('div', { 'class': 'user-role' }, [role]),
        actions
      ]));
    });
    root.appendChild(list);
    // email for the whole server, with the admin's own mail account
    if (pw && SESSION.user.server_admin) { var mailBox = h('div', { 'class': 'sub', id: 'mailBox' }); root.appendChild(mailBox); if (MAIL_HOST === 'mailBox') drawMailBox('mailBox'); }

    // add someone
    var nu = h('input', { type: 'text', id: 'nu-name', autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' });
    var np = h('input', { type: 'password', id: 'nu-pass', autocomplete: 'new-password' });
    var houses = S.admin.households.map(function (n) { return [n, n]; }).concat(SESSION.user.server_admin ? [['__new', 'New household\u2026']] : []);
    var nh = selectInput('nu-house', houses, SESSION.user.household, function (v) {
      $('nu-house-new-box').hidden = v !== '__new';
      if (v === '__new') $('nu-house-new').focus();
    }, 'Household');
    var nhNew = h('input', { type: 'text', id: 'nu-house-new', maxlength: '60', placeholder: 'Name of the new household', 'aria-label': 'New household name' });
    var nr = selectInput('nu-role', ROLE_NAMES, 'editor', function (v) { $('nu-role-hint').textContent = ROLE_HINT[v]; }, 'Access');
    var add = h('button', { 'class': 'btn', type: 'button', text: 'Add user', onclick: function () {
      api('POST', '/api/admin/users', { username: nu.value.trim(), password: pw ? np.value : null, household: nh.value === '__new' ? nhNew.value.trim() : nh.value, role: nr.value })
        .then(load).then(function () { notice('Added ' + nu.value.trim() + '.'); }).catch(showError);
    } });
    root.appendChild(h('div', { 'class': 'sub' }, [h('h3', { text: 'Add a user' }),
      h('div', { 'class': 'fields' }, [
        labeled('nu-name', pw ? 'Username' : 'Email', nu),
        pw ? labeled('nu-pass', 'Password', np, 'At least 15 characters. A few random words work well.') : null,
        h('div', {}, [h('label', { 'for': 'nu-house', text: 'Household' }), nh,
          h('div', { id: 'nu-house-new-box', 'class': 'mt-s', hidden: true }, [nhNew]),
          h('p', { 'class': 'hint', text: 'People in the same household share one budget.' })]),
        h('div', {}, [h('label', { 'for': 'nu-role', text: 'Access' }), nr, h('p', { 'class': 'hint', id: 'nu-role-hint', text: ROLE_HINT.editor })])
      ]), h('div', { 'class': 'mt' }, [add])]));
  }

