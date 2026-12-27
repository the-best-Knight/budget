  /* ---------- login, first-run setup ---------- */
  var SESSION = null;
  function start() {
    return api('GET', '/api/session').then(function (sess) {
      SESSION = sess; PF_READ = false;   // whoever signed in gets their own saved Purchases view
      $('demoNote').hidden = !(sess.demo && !sess.user);   // the demo's sign-in page says so; inside, a note shows once
      $('demoTour').hidden = !(sess.demo && sess.user);
      if (sess.build && BUILD && sess.build !== BUILD) {   // this page is an old copy: get the new one, once
        var tried = null; try { tried = sessionStorage.getItem('budget.reloadedFor'); sessionStorage.setItem('budget.reloadedFor', sess.build); } catch (e) { /* storage blocked */ }
        if (tried !== sess.build) { location.reload(); return; }
        newVersion();
      }
      // a password reset link: take the token out of the address bar, then ask for the new password
      var m = /[?&]reset=([A-Za-z0-9_-]{20,100})/.exec(location.search);
      if (m) { RESET_TOKEN = m[1]; history.replaceState(null, '', location.pathname); }
      if (RESET_TOKEN && !sess.setup_needed) return showAuth('reset');
      var inv = /[?&]invite=([A-Za-z0-9_-]{20,100})/.exec(location.search);
      if (inv) { INVITE = inv[1]; history.replaceState(null, '', location.pathname); }
      if (INVITE && !sess.setup_needed) return openInvite();   // even when this browser is signed in as someone else
      // the link that proves an email address is yours: it only counts signed in to that account
      var conf = /[?&]confirm=([A-Za-z0-9_-]{20,100})/.exec(location.search);
      if (conf) { CONFIRM = conf[1]; history.replaceState(null, '', location.pathname); }
      // back from the identity provider: a fixed word after the #, or a two-step ticket
      var sso = /^#(two-step|signin-error)=([A-Za-z0-9_-]{1,100})$/.exec(location.hash), linked = location.hash === '#signin-linked';
      if (sso || linked) history.replaceState(null, '', location.pathname);
      if (sso && sso[1] === 'two-step' && !sess.user && !sess.setup_needed) { TICKET = sso[2]; $('c-code').value = ''; setMsg('codeMsg', '', false); return showAuth('code'); }
      if (sess.setup_needed) showAuth('setup');
      else if (!sess.user) { showAuth(sess.mode === 'cloudflare' ? 'denied' : 'login', sess.error); if (sso && sso[1] === 'signin-error') setMsg('loginMsg', ssoError(sso[2]), true); else if (CONFIRM) setMsg('loginMsg', 'Log in to confirm your email.', false); }
      else {
        if (CONFIRM) return confirmEmail();
        if (needsEmail()) return askEmail();
        showApp();
        setTimeout(nudgeEmail, 1500);
        if (linked) toast('Linked. Next time you can tap \u201cSign in with ' + sess.sso + '\u201d.');
        else if (sso && sso[1] === 'signin-error') toast(ssoError(sso[2]));
      }
    }).catch(function (e) { showError(e, start); });   // never a blank page with nothing to do
  }
  /* Sign-in motion. Moving between sign-in screens, a liquid wave rises over the card, the next screen
     swaps in under it, and the wave runs off the top. A wrong password shakes the card. Both stay still
     when the device asks for less motion or Settings has motion turned down: screens fade instead. */
  var AUTH_IDS = { login: 'loginForm', forgot: 'forgotForm', code: 'codeForm', join: 'joinForm', reset: 'resetForm', setup: 'setupForm', email: 'emailForm', denied: 'deniedBox' };
  function stillMotion() { return !!(calm && calm.matches) || document.documentElement.getAttribute('data-motion') === 'reduce'; }
  function authShowing() {
    for (var k in AUTH_IDS) { if (!$(AUTH_IDS[k]).hidden) return AUTH_IDS[k]; }
    return null;
  }
  function wavePath(w, h, a) {   // a band with a sine-wave top and bottom edge: two waves across, so half its width is one whole wave
    var n = 120, d = '', i, x, k = Math.PI * 4 / w;
    for (i = 0; i <= n; i++) { x = w * i / n; d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + (a - a * Math.sin(x * k)).toFixed(1); }
    for (i = n; i >= 0; i--) { x = w * i / n; d += 'L' + x.toFixed(1) + ' ' + (h - a + a * Math.sin(x * k)).toFixed(1); }
    return d + 'Z';
  }
  var WAVE = { run: 0, anims: [] };
  function waveStop() {
    WAVE.anims.forEach(function (an) { try { an.cancel(); } catch (e) { /* already gone */ } });
    WAVE.anims = [];
    $('authWave').setAttribute('hidden', ''); $('authMain').classList.remove('waving'); $('authMain').style.height = '';
  }
  function showAuth(which, msg) {
    var main = $('authMain'), from = authShowing(), to = AUTH_IDS[which];
    var run = ++WAVE.run;
    if (WAVE.anims.length) waveStop();
    var moving = !$('authView').hidden && from && to && from !== to && typeof main.animate === 'function' && !document.hidden;
    if (!moving) return applyAuth(which, msg);
    if (stillMotion()) {
      applyAuth(which, msg);
      $(to).animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150, easing: 'ease-out' });
      return;
    }
    var svg = $('authWave'), path = $('authWavePath'), a = 18;
    var cw = Math.ceil(main.getBoundingClientRect().width), h0 = main.offsetHeight, h1 = h0 + a * 4;
    function size(h) { svg.setAttribute('viewBox', '0 0 ' + cw * 2 + ' ' + h); svg.style.height = h + 'px'; svg.style.width = cw * 2 + 'px'; path.setAttribute('d', wavePath(cw * 2, h, a)); }
    size(h1);
    main.style.height = h0 + 'px'; main.classList.add('waving'); svg.removeAttribute('hidden');
    var rise = svg.animate([{ transform: 'translate(0,' + h0 + 'px)' }, { transform: 'translate(' + (-cw / 2) + 'px,' + (-2 * a) + 'px)' }],
      { duration: 300, easing: 'cubic-bezier(.55,.06,.68,.19)', fill: 'forwards' });
    WAVE.anims = [rise];
    rise.onfinish = function () {
      if (run !== WAVE.run) return;
      applyAuth(which, msg);   // swapped while the wave covers the card
      main.style.height = ''; var hn = main.offsetHeight; main.style.height = h0 + 'px';
      var h2 = Math.max(h0, hn) + a * 4; size(h2);
      var fall = svg.animate([{ transform: 'translate(' + (-cw / 2) + 'px,' + (-2 * a) + 'px)' }, { transform: 'translate(' + (-cw) + 'px,' + (-h2) + 'px)' }],
        { duration: 360, easing: 'cubic-bezier(.22,.61,.36,1)', fill: 'forwards' });
      var grow = main.animate([{ height: h0 + 'px' }, { height: hn + 'px' }], { duration: 360, easing: 'cubic-bezier(.22,.61,.36,1)', fill: 'forwards' });
      WAVE.anims = [rise, fall, grow];
      fall.onfinish = function () { if (run === WAVE.run) waveStop(); };
    };
  }
  function shake(el) {   // a wrong password: a quick side-to-side shake that settles, like a head shaking no
    if (!el || stillMotion() || typeof el.animate !== 'function') return;
    el.animate([{ transform: 'translateX(0)' }, { transform: 'translateX(-10px)' }, { transform: 'translateX(9px)' }, { transform: 'translateX(-7px)' },
      { transform: 'translateX(5px)' }, { transform: 'translateX(-2px)' }, { transform: 'translateX(0)' }], { duration: 460, easing: 'cubic-bezier(.36,.07,.19,.97)' });
  }
  function authFail(msgId, text, field) {   // the message, the field marked wrong, and the shake, all together
    setMsg(msgId, text, true);
    if (field) field.setAttribute('aria-invalid', 'true');
    shake($(msgId).closest('form'));
  }
  function applyAuth(which, msg) {
    S = null;
    $('appView').hidden = true; $('guideView').hidden = true; $('who').textContent = '';
    $('profile').hidden = true; $('monthNav').hidden = true; $('hideBtn').hidden = true; $('addTop').hidden = true; $('brand').hidden = false;
    $('authView').hidden = false;
    $('loginForm').hidden = which !== 'login';
    $('forgotForm').hidden = which !== 'forgot';
    $('codeForm').hidden = which !== 'code';
    $('joinForm').hidden = which !== 'join';
    $('resetForm').hidden = which !== 'reset';
    $('emailForm').hidden = which !== 'email';
    // Forgot password always shows with passwords: with email, a link is sent; without it, the admin makes one
    $('forgotLink').hidden = SESSION.mode !== 'password';
    $('forgotFields').hidden = !SESSION.email_reset;
    $('forgotLede').textContent = SESSION.email_reset
      ? 'Type your username. If your account has a confirmed email, we\u2019ll send a link there to choose a new password. Or ask your admin for a reset link.'
      : 'Ask your admin for a reset link. They make one in Settings, under People and sharing, and send it to you, like in a text. It works once, for 24 hours.';
    $('passkeyBtn').hidden = SESSION.mode !== 'password' || !canPasskey();
    $('ssoBtn').hidden = !SESSION.sso; $('ssoBtn').textContent = 'Sign in with ' + (SESSION.sso || '');
    $('setupForm').hidden = which !== 'setup';
    $('deniedBox').hidden = which !== 'denied';
    $('deniedMsg').textContent = msg || 'Sign in through Cloudflare Access, then reload this page.';
    [].forEach.call(document.querySelectorAll('.pw-only'), function (el) { el.hidden = SESSION.mode !== 'password'; });
    var first = { login: $('l-user'), setup: $('s-name'), forgot: $('f-who'), reset: $('r-pass'), code: $('c-code'), join: $('j-name'), email: $('em-fields').hidden ? $('em-check') : $('em-addr') }[which] || null;
    keyHints($('authView')); if (first) first.focus();
  }
  function ssoError(code) {
    var name = SESSION.sso || 'single sign-on';
    return { expired: 'That sign-in took too long, or was started in another browser or at another address. Try again from this page.',
      provider: 'The app couldn\u2019t check your sign-in with ' + name + '. Try again, or log in with your password.',
      denied: 'Sign-in with ' + name + ' was canceled.',
      unlinked: 'That ' + name + ' account isn\u2019t linked to anyone here yet. Log in with your password, then link it in Settings, Account.',
      taken: 'That ' + name + ' account is already linked to someone else here.',
      locked: 'Too many tries from this device. Wait 15 minutes and try again.' }[code] || 'That sign-in didn\u2019t work. Try again.';
  }
  function showApp() {
    $('authView').hidden = true; $('appView').hidden = false;
    $('profile').hidden = false; $('monthNav').hidden = false; $('hideBtn').hidden = false; $('addTop').hidden = false; $('brand').hidden = true;
    $('logoutBtn').hidden = !(SESSION.mode === 'password' || SESSION.demo_login);   // the demo signs out to its sign-in page
    if (SESSION.demo && SESSION.user.prefs.welcomed !== false) demoNotice(true);   // a new copy gets the welcome and tour instead

    showWho();
    // View-only people see the budget without the controls that would change it.
    document.body.classList.toggle('readonly', SESSION.user.role === 'viewer');
    applyLook(SESSION.user.prefs);
    var startId = { purchases: 'tab-purchases', bills: 'tab-bills', subscriptions: 'tab-bills', reports: 'tab-reports' }[SESSION.user.prefs.start];
    selectTab(startId ? tabs.indexOf($(startId)) : 0, false);
    if (location.hash) history.replaceState(null, '', location.pathname);   // drop an old #2026-12 from the address
    var kept = null, now = new Date();
    try { kept = sessionStorage.getItem(MONTH_KEY); } catch (e) { kept = null; }
    setMonth(/^\d{4}-(0[1-9]|1[0-2])$/.test(kept || '') ? kept : now.getFullYear() + '-' + pad(now.getMonth() + 1));
    if (SESSION.user.pw_upgrade && SESSION.mode === 'password') setTimeout(askLongerPassword, 800);
  }
  /* Once, after signing in with a password that's shorter or more common than the rules now allow. */
  function askLongerPassword() {
    if (document.querySelector('dialog[open]')) return;   // something else is showing; ask at the next sign-in
    var min = SESSION.user.pw_min || 15;
    SESSION.user.pw_upgrade = false;
    api('POST', '/api/me/pw-upgrade/later', {}).catch(function () {});
    ask({ title: 'Pick a longer password?', text: 'Passwords now need at least ' + min + ' characters' +
      (min >= 15 ? ' (8 if you turn on two-step sign-in or add a passkey)' : '') + ' and can\u2019t be a common one. Yours doesn\u2019t meet that yet. A few random words work well.',
      yes: 'Change it now', no: 'Later' }).then(function (ok) {
      if (ok) { openSettings(); setTimeout(function () { var f = $('me-cur'); if (f) f.focus(); }, 0); }
    });
  }
  var RESET_TOKEN = null, TICKET = null, INVITE = null, CONFIRM = null;
  var CHECKIN = null;
  function openCheckin() {
    CHECKIN = month; selectTab(0, false); renderNewMonth(); window.scrollTo(0, 0); $('h-newmonth').setAttribute('tabindex', '-1'); $('h-newmonth').focus();
  }
  var APP_HOME = 'https://github.com/the-best-Knight/budget';   // where people get their own copy   // the month whose balance check was opened from Setup
  function openInvite() {
    api('GET', '/api/invite?token=' + encodeURIComponent(INVITE)).then(function (r) {
      $('j-title').textContent = r.own ? 'Start your own budget' : 'Join ' + r.household;
      $('j-lede').textContent = r.own ? r.from + ' invited you to keep your own budget here. Nobody else sees it.'
        : r.from + ' invited you to share their budget' + (r.role === 'viewer' ? ' (you can look but not change things).' : '.');
      if (SESSION.user) $('j-lede').textContent += ' This browser is signed in as ' + SESSION.user.username + '. Making a new account signs that one out here.';
      $('j-house-box').hidden = !r.own;
      $('j-back-box').hidden = !SESSION.user;
      showAuth('join');
    }).catch(function (err) { INVITE = null; if (SESSION.user) { showApp(); showError(err); } else { showAuth('login'); setMsg('loginMsg', plain(err), true); } });
  }
  function doJoin(e) {
    e.preventDefault();
    var a = $('j-pass').value;
    if (a.length < 15) return authFail('joinMsg', 'The password needs at least 15 characters.', $('j-pass'));
    if (a !== $('j-pass2').value) return authFail('joinMsg', 'The passwords don\u2019t match.', $('j-pass2'));
    var name = $('j-name').value.trim();
    (SESSION.user ? api('POST', '/api/logout', {}).then(function () { SESSION.user = null; $('j-back-box').hidden = true; }) : Promise.resolve()).then(function () { return api('POST', '/api/invite/accept', { token: INVITE, name: name, username: $('j-user').value.trim(), password: a,
      household: $('j-house').value.trim() || (name ? name + '\u2019s budget' : '') }); })
      .then(function () { INVITE = null; $('j-pass').value = $('j-pass2').value = ''; hideAllPasswords(); return start(); })
      .catch(function (err) { setMsg('joinMsg', plain(err), true); });
  }
  function doCode(e) {
    e.preventDefault();
    var code = $('c-code').value.trim();
    if (!code) return authFail('codeMsg', 'Type the code from your app.', $('c-code'));
    api('POST', '/api/login/code', { ticket: TICKET, code: code }).then(function () { TICKET = null; setMsg('codeMsg', '', false); return start(); })
      .catch(function (err) { $('c-code').value = ''; authFail('codeMsg', plain(err), $('c-code')); if (err.status === 401 && /too long/.test(err.message)) showAuth('login'); $('c-code').focus(); });
  }
  function emailSettings() { $('settingsBtn').click(); openSettingsPart('accountRoot'); var f = $('me-email'); if (f) { f.scrollIntoView({ block: 'center' }); f.focus(); } }
  function confirmEmail() {   // before the app is drawn, so Settings shows the answer
    var t = CONFIRM; CONFIRM = null;
    return api('POST', '/api/me/email/confirm', { token: t }).then(function (r) {
      SESSION.user.email = r.email; SESSION.user.email_ok = true; showApp();
      toast('Email confirmed. Password reset links can go there now.');
    }).catch(function (err) {
      if (needsEmail()) { askEmail(); return setMsg('emailMsg', plain(err), true); }
      showApp();
      ask({ title: 'Email not confirmed', text: plain(err), yes: 'Open Settings', no: 'Close' }).then(function (ok) { if (ok) emailSettings(); });
    });
  }
  /* Everyone needs a confirmed email before using the app, so they can reset their own password. Only
     when this server can send mail, and never whoever runs it: they're the one who fixes the mail settings.
     If the mail server turns a message down, they can go on for now instead of being stuck here. */
  var EMAIL_SKIP = false, EMAIL_POLL = null;
  function needsEmail() {
    var u = SESSION && SESSION.user;
    return !!(u && SESSION.email_reset && !u.email_ok && !u.server_admin && !EMAIL_SKIP);
  }
  function emailStage(waiting) {
    var u = SESSION.user;
    $('em-title').textContent = waiting ? 'Check your email' : 'Add your email';
    $('em-lede').textContent = waiting ? 'We sent a link to ' + u.email + '. Open it to finish. It can take a minute, and it may land in spam.'
      : 'You need one to use the app. It lets you reset your own password, and security alerts go there. We\u2019ll send a link to make sure it\u2019s yours.';
    $('em-fields').hidden = waiting; $('em-wait').hidden = !waiting;
  }
  function askEmail() {
    emailStage(!!SESSION.user.email); $('em-skip').hidden = true; setMsg('emailMsg', '', false);
    $('em-addr').value = SESSION.user.email || ''; $('em-pass').value = '';
    showAuth('email');
    if (!EMAIL_POLL) EMAIL_POLL = setInterval(function () { if (!document.hidden && !$('em-wait').hidden) checkEmail(true); }, 5000);
  }
  function leaveEmail() { clearInterval(EMAIL_POLL); EMAIL_POLL = null; }
  function checkEmail(quiet) {   // the link may be opened on another device, so look now and then
    return api('GET', '/api/session').then(function (sess) {
      if ($('emailForm').hidden) return leaveEmail();
      if (!sess.user || sess.user.email_ok) { leaveEmail(); return start(); }
      if (!quiet) setMsg('emailMsg', 'Not confirmed yet. Open the link in the email first.', true);
    }).catch(function (e) { if (!quiet) setMsg('emailMsg', plain(e), true); });
  }
  function emailFailed(e) { setMsg('emailMsg', plain(e), true); if (e.status === 502 || e.status === 503) $('em-skip').hidden = false; }
  function doEmail(e) {
    e.preventDefault();
    var a = $('em-addr').value.trim(), p = $('em-pass');
    if (!a) return authFail('emailMsg', 'Type your email address.', $('em-addr'));
    if (!p.value) return authFail('emailMsg', 'Type your password.', p);
    api('PUT', '/api/me/email', { email: a, password: p.value }).then(function (r) {
      SESSION.user.email = r.email; SESSION.user.email_ok = r.email_ok; p.value = ''; hideAllPasswords();
      if (r.email_ok) { leaveEmail(); return start(); }
      emailStage(true); $('em-skip').hidden = true; setMsg('emailMsg', '', false); $('em-check').focus();
    }).catch(emailFailed);
  }
  /* The server's admin isn't held at that step, so they get a reminder: once a week on each device. */
  function nudgeEmail() {
    var u = SESSION && SESSION.user, key = 'budget.emailNudge';
    if (!u || u.email_ok || !SESSION.email_reset || u.pw_upgrade || !$('guideView').hidden || document.querySelector('dialog[open]')) return;
    try { if (Date.now() - (+localStorage.getItem(key) || 0) < 7 * 86400000) return; localStorage.setItem(key, String(Date.now())); } catch (e) { return; }
    toast(u.email ? 'Confirm your email so you can reset your own password.' : 'Add your email so you can reset your own password.', u.email ? 'Open' : 'Add email', emailSettings);
  }
  function doForgot(e) {
    e.preventDefault();
    var who = $('f-who').value.trim();
    if (!who) return authFail('forgotMsg', 'Type your username.', $('f-who'));
    api('POST', '/api/password/forgot', { who: who }).then(function (r) { setMsg('forgotMsg', r.message, false); })
      .catch(function (err) { setMsg('forgotMsg', plain(err), true); });
  }
  function doReset(e) {
    e.preventDefault();
    var a = $('r-pass').value, b = $('r-pass2').value;
    if (a.length < 8) return authFail('resetMsg', 'The password needs at least 15 characters, or 8 with two-step sign-in or a passkey.', $('r-pass'));
    if (a !== b) return authFail('resetMsg', 'The passwords don\u2019t match.', $('r-pass2'));
    api('POST', '/api/password/reset', { token: RESET_TOKEN, password: a }).then(function () {
      RESET_TOKEN = null; $('r-pass').value = ''; $('r-pass2').value = ''; hideAllPasswords();
      showAuth('login'); setMsg('loginMsg', 'Password changed. Log in with your new one.', false);
    }).catch(function (err) { setMsg('resetMsg', plain(err), true); });
  }
  function doLogin(e) {
    e.preventDefault();
    var p = $('l-pass');
    api('POST', '/api/login', { username: $('l-user').value.trim(), password: p.value })
      .then(function (r) {
        p.value = ''; hideAllPasswords(); setMsg('loginMsg', '', false);
        if (r.two_step) { TICKET = r.ticket; $('c-code').value = ''; setMsg('codeMsg', '', false); return showAuth('code'); }
        return start();
      })
      .catch(function (err) { p.value = ''; authFail('loginMsg', plain(err), p); p.focus(); });
  }
  /* Passkeys: Face ID, a fingerprint or the phone's PIN instead of a password. Browsers allow them only on https or localhost. */
  function canPasskey() { return !!(window.PublicKeyCredential && window.isSecureContext); }
  function b64u(buf) { return btoa(String.fromCharCode.apply(null, new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); }
  function unb64u(s) { var b = atob(s.replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from(b, function (c) { return c.charCodeAt(0); }); }
  function passkeyMsg(err) {
    if (err && err.status) return plain(err);
    if (err && err.name === 'NotAllowedError') return 'Passkey canceled. Try again, or use your password.';
    if (err && err.name === 'InvalidStateError') return 'This device already has a passkey for this app.';
    return 'This device couldn\u2019t use a passkey. Use your password instead.';
  }
  function doPasskey() {
    api('POST', '/api/passkey/start', {}).then(function (r) {
      return navigator.credentials.get({ publicKey: { challenge: unb64u(r.challenge), rpId: r.rp_id, userVerification: 'required', timeout: 120000 } });
    }).then(function (c) {
      return api('POST', '/api/passkey/login', { id: c.id, client_data: b64u(c.response.clientDataJSON), auth_data: b64u(c.response.authenticatorData), signature: b64u(c.response.signature) });
    }).then(function () { setMsg('loginMsg', '', false); return start(); })
      .catch(function (err) { setMsg('loginMsg', passkeyMsg(err), true); });
  }
  function addPasskey(password) {   // resolves to the new list of passkeys
    return api('POST', '/api/me/passkeys/start', { password: password }).then(function (r) {
      return navigator.credentials.create({ publicKey: {
        challenge: unb64u(r.challenge), rp: { id: r.rp_id, name: 'Budget' },
        user: { id: new TextEncoder().encode(r.user_id), name: r.username, displayName: r.name },
        pubKeyCredParams: r.algs.map(function (a) { return { type: 'public-key', alg: a }; }),
        excludeCredentials: r.exclude.map(function (id) { return { type: 'public-key', id: unb64u(id) }; }),
        authenticatorSelection: { residentKey: 'required', userVerification: 'required' }, attestation: 'none', timeout: 120000 } });
    }).then(function (c) {
      var res = c.response;
      if (!res.getPublicKey || !res.getPublicKey()) throw new Error('old browser');
      return api('POST', '/api/me/passkeys', { id: c.id, client_data: b64u(res.clientDataJSON), auth_data: b64u(res.getAuthenticatorData()),
        public_key: b64u(res.getPublicKey()), alg: res.getPublicKeyAlgorithm(), name: deviceName(navigator.userAgent) || 'Passkey' });
    });
  }
  function doSetup(e) {
    e.preventDefault();
    var pw = SESSION.mode === 'password';
    if (pw && $('s-pass').value.length < 15) return authFail('setupMsg', 'The password needs at least 15 characters.', $('s-pass'));
    if (pw && $('s-pass').value !== $('s-pass2').value) return authFail('setupMsg', 'The passwords don\u2019t match.', $('s-pass2'));
    var name = $('s-name').value.trim();
    if (!$('s-code').value.trim()) return authFail('setupMsg', 'Type the setup code from the command below.', $('s-code'));
    api('POST', '/api/setup', { code: $('s-code').value.trim(), household: name ? name + '\u2019s budget' : 'My budget', name: name,
      username: pw ? $('s-user').value.trim() : null, password: pw ? $('s-pass').value : null })
      .then(function () { $('s-pass').value = $('s-pass2').value = ''; hideAllPasswords(); return start(); })
      .catch(function (err) { setMsg('setupMsg', plain(err), true); });
  }
  function doLogout() {
    EMAIL_SKIP = false;
    api('POST', '/api/logout', {}).then(start).catch(showError);
  }

  /* ---------- dropdowns that look the same everywhere ---------- */
  // Every <select> gets a drawn button and list on top. The real <select> stays in the page,
  // hidden, and keeps the value and the change events, so the rest of the code doesn't change.
  // Options with data-light and data-dark show a two-shade color dot.
  var openDD = null;
  function ddDot(o) {
    if (!o || !o.getAttribute('data-light')) return null;
    var dot = h('span', { 'class': 'dd-dot', 'aria-hidden': 'true' });
    dot.style.background = 'linear-gradient(90deg,' + o.getAttribute('data-light') + ' 50%,' + o.getAttribute('data-dark') + ' 50%)';
    return dot;
  }
  function ddRefresh(sel) {
    var dd = sel._dd; if (!dd) return;
    var o = sel.options[sel.selectedIndex];
    clear(dd.label);
    var dot = ddDot(o); if (dot) dd.label.appendChild(dot);
    dd.label.appendChild(document.createTextNode(o ? o.text : ''));
    dd.btn.disabled = sel.disabled;
  }
  function ddClose(focusBtn) {
    if (!openDD) return;
    var dd = openDD; openDD = null;
    dd.list.hidden = true; dd.btn.setAttribute('aria-expanded', 'false'); dd.wrap.classList.remove('open', 'up');
    if (focusBtn) dd.btn.focus();
  }
  function ddOpen(sel) {
    var dd = sel._dd; ddClose(false); if (sel.disabled) return;
    clear(dd.list);
    [].forEach.call(sel.options, function (o, i) {
      var li = h('li', { role: 'option', id: dd.id + '-o' + i, 'class': 'dd-opt', 'aria-selected': i === sel.selectedIndex ? 'true' : 'false', 'data-i': i }, [ddDot(o), o.text]);
      if (o.disabled) li.setAttribute('aria-disabled', 'true');
      dd.list.appendChild(li);
    });
    dd.list.hidden = false; dd.btn.setAttribute('aria-expanded', 'true'); dd.wrap.classList.add('open');
    var r = dd.btn.getBoundingClientRect();   // open upward when there's no room below
    if (window.innerHeight - r.bottom < Math.min(280, dd.list.scrollHeight) + 12 && r.top > window.innerHeight - r.bottom) dd.wrap.classList.add('up');
    openDD = dd;
    ddActive(dd, Math.max(0, sel.selectedIndex));
  }
  function ddActive(dd, i) {
    var items = dd.list.children; if (!items.length) return;
    i = Math.max(0, Math.min(items.length - 1, i)); dd.active = i;
    [].forEach.call(items, function (li, j) { li.classList.toggle('active', j === i); });
    dd.list.setAttribute('aria-activedescendant', items[i].id);
    var li = items[i], top = li.offsetTop, bottom = top + li.offsetHeight;
    if (top < dd.list.scrollTop) dd.list.scrollTop = top; else if (bottom > dd.list.scrollTop + dd.list.clientHeight) dd.list.scrollTop = bottom - dd.list.clientHeight;
  }
  function ddPick(sel, i) {
    if (sel.options[i] && sel.options[i].disabled) return;
    var changed = sel.selectedIndex !== i;
    sel.selectedIndex = i; ddRefresh(sel); ddClose(true);
    if (changed) sel.dispatchEvent(new Event('change', { bubbles: true }));
  }
  var ddN = 0;
  function enhanceSelect(sel) {
    if (sel._dd) return;
    var id = 'dd' + (++ddN), lab = sel.id && document.querySelector('label[for="' + sel.id + '"]');
    var btn = h('button', { type: 'button', 'class': 'dd-btn', 'aria-haspopup': 'listbox', 'aria-expanded': 'false', id: id + '-btn' });
    if (lab) { lab.id = lab.id || id + '-lab'; btn.setAttribute('aria-labelledby', lab.id + ' ' + id + '-btn'); lab.setAttribute('for', id + '-btn'); }
    else if (sel.getAttribute('aria-label')) btn.setAttribute('aria-label', sel.getAttribute('aria-label'));
    var label = h('span', { 'class': 'dd-label' });
    btn.appendChild(label);
    btn.appendChild(s('svg', { viewBox: '0 0 24 24', 'class': 'dd-chev', 'aria-hidden': 'true' })).appendChild(s('path', { d: 'm6 9 6 6 6-6' }));
    var list = h('ul', { role: 'listbox', 'class': 'dd-list', id: id + '-list', tabindex: '-1', hidden: true });
    if (lab) list.setAttribute('aria-labelledby', lab.id);
    list.setAttribute('data-title', lab ? lab.textContent : (sel.getAttribute('aria-label') || ''));
    var wrap = h('span', { 'class': 'dd' + (sel.className ? ' ' + sel.className : '') });
    sel.parentNode.insertBefore(wrap, sel);
    wrap.appendChild(sel); wrap.appendChild(btn); wrap.appendChild(list);
    sel.classList.add('dd-native'); sel.tabIndex = -1; sel.setAttribute('aria-hidden', 'true');
    sel._dd = { id: id, wrap: wrap, btn: btn, label: label, list: list, active: 0 };
    // keep the drawn label right when code sets .value directly
    var proto = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
    Object.defineProperty(sel, 'value', { configurable: true, get: function () { return proto.get.call(sel); },
      set: function (v) { proto.set.call(sel, v); ddRefresh(sel); } });
    sel.addEventListener('change', function () { ddRefresh(sel); });
    btn.addEventListener('click', function () { if (openDD && openDD.btn === btn) ddClose(true); else ddOpen(sel); });
    btn.addEventListener('keydown', function (e) {
      var dd = sel._dd, open = openDD === dd;
      if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); ddOpen(sel); return; }
      if (!open) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); ddActive(dd, dd.active + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); ddActive(dd, dd.active - 1); }
      else if (e.key === 'Home') { e.preventDefault(); ddActive(dd, 0); }
      else if (e.key === 'End') { e.preventDefault(); ddActive(dd, sel.options.length - 1); }
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ddPick(sel, dd.active); }
      else if (e.key === 'Escape') { e.preventDefault(); ddClose(true); }
      else if (e.key === 'Tab') ddClose(false);
      else if (e.key.length === 1) {   // type a letter to jump
        var k = e.key.toLowerCase(), n = sel.options.length;
        for (var j = 1; j <= n; j++) { var t = (dd.active + j) % n; if (sel.options[t].text.toLowerCase().charAt(0) === k) { ddActive(dd, t); break; } }
      }
    });
    list.addEventListener('mousedown', function (e) { e.preventDefault(); });   // keep focus on the button
    list.addEventListener('click', function (e) { var li = e.target.closest('.dd-opt'); if (li) ddPick(sel, +li.getAttribute('data-i')); });
    list.addEventListener('mousemove', function (e) { var li = e.target.closest('.dd-opt'); if (li) ddActive(sel._dd, +li.getAttribute('data-i')); });
    ddRefresh(sel);
  }
  function initDropdowns() {
    [].forEach.call(document.querySelectorAll('select'), enhanceSelect);
    // selects added later (every render builds new ones), and option lists that change
    new MutationObserver(function (muts) {
      muts.forEach(function (m) {
        if (m.target.tagName === 'SELECT') { ddRefresh(m.target); if (openDD && openDD === m.target._dd) ddClose(false); }
        [].forEach.call(m.addedNodes, function (n) {
          if (n.nodeType !== 1) return;
          if (n.tagName === 'SELECT') enhanceSelect(n);
          else [].forEach.call(n.querySelectorAll('select'), enhanceSelect);
        });
      });
    }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    // Money boxes: tapping selects what's there so typing replaces it, and commas go in as you type.
    var picked = null;
    function isNum(t) { return t && t.tagName === 'INPUT' && t.getAttribute('inputmode') === 'decimal'; }
    document.addEventListener('focusin', function (e) {
      var t = e.target;
      if (!isNum(t) || !t.value) return;
      picked = t;
      setTimeout(function () { if (document.activeElement === t) t.setSelectionRange(0, t.value.length); }, 0);
    });
    document.addEventListener('mouseup', function (e) {   // stop the click from undoing the selection
      if (picked && e.target === picked) e.preventDefault();
      picked = null;
    });
    document.addEventListener('beforeinput', function (e) { if (isNum(e.target)) e.target._was = e.target.value; }, true);
    document.addEventListener('input', function (e) {
      var t = e.target;
      if (!isNum(t) || t.hasAttribute('data-plain')) return;
      var old = t.value, at = t.selectionStart === null ? old.length : t.selectionStart;
      // Deleting just a comma would do nothing, so take the digit beside it too.
      if (/^delete/.test(e.inputType || '') && t._was && t._was.replace(/,/g, '') === old.replace(/,/g, '')) {
        if (e.inputType === 'deleteContentBackward' && at > 0) { old = old.slice(0, at - 1) + old.slice(at); at--; }
        else if (e.inputType === 'deleteContentForward') old = old.slice(0, at) + old.slice(at + 1);
      }
      var keep = old.slice(0, at).replace(/[^\d.-]/g, '').length, nv = commas(old);
      if (nv === old) return;
      t.value = nv;
      var pos = 0;
      for (var seen = 0; pos < nv.length && seen < keep; pos++) if (/[\d.-]/.test(nv[pos])) seen++;
      t.setSelectionRange(pos, pos);
    }, true);
    document.addEventListener('mousedown', function (e) {
      if (openDD && !openDD.list.contains(e.target) && !openDD.btn.contains(e.target)) ddClose(false);   // includes the phone backdrop
    });
    window.addEventListener('resize', function () { ddClose(false); });
  }

  function init() {
    initDropdowns();
    initLook();
    $('loginForm').addEventListener('submit', doLogin);
    $('passkeyBtn').addEventListener('click', doPasskey);
    $('forgotForm').addEventListener('submit', doForgot);
    $('joinForm').addEventListener('submit', doJoin);
    $('j-back').addEventListener('click', function () { INVITE = null; showApp(); });
    $('s-copy').addEventListener('click', function () {
      var b = this; try { navigator.clipboard.writeText($('s-cmd').textContent).then(function () { b.textContent = 'Copied'; setTimeout(function () { b.textContent = 'Copy'; }, 1500); }); } catch (e) { /* select it by hand */ }
    });
    $('codeForm').addEventListener('submit', doCode);
    $('codeBack').addEventListener('click', function () { TICKET = null; showAuth('login'); });
    $('resetForm').addEventListener('submit', doReset);
    $('forgotLink').addEventListener('click', function () { $('f-who').value = $('l-user').value.trim(); setMsg('forgotMsg', '', false); showAuth('forgot'); });
    $('emailForm').addEventListener('submit', doEmail);
    $('em-check').addEventListener('click', function () { checkEmail(false); });
    $('em-again').addEventListener('click', function () { api('POST', '/api/me/email/resend', {}).then(function () { setMsg('emailMsg', 'Sent again.', false); }).catch(emailFailed); });
    $('em-other').addEventListener('click', function () { emailStage(false); setMsg('emailMsg', '', false); $('em-addr').focus(); });
    $('em-skip').addEventListener('click', function () { EMAIL_SKIP = true; leaveEmail(); start(); });
    $('em-out').addEventListener('click', function () { leaveEmail(); doLogout(); });
    $('forgotBack').addEventListener('click', function () { showAuth('login'); });
    $('setupForm').addEventListener('submit', doSetup);
    $('logoutBtn').addEventListener('click', doLogout);
    initMenu();
    addReveal($('authView'));
    $('authView').addEventListener('input', function (e) { if (e.target.hasAttribute('aria-invalid')) e.target.removeAttribute('aria-invalid'); });   // typing again clears the red mark
    $('themeBtn').addEventListener('click', toggleTheme);
    document.addEventListener('click', function (e) {
      if (document.body.classList.contains('privacy') && !document.body.classList.contains('revealed') && e.target.closest('.safe-number,.ledger dd,.bill-amt,.cat-amt,.legend .am,#purchBody td.r,.summary,#chartCap,.safe-sub,.stat-value,.money,.feed-amt,.attn-sub,.side-sum,.ring-mid,.cat-foot,.util-txt,#ovPaceCap')) {
        document.body.classList.add('revealed');
      }
    });
    if (darkQuery && darkQuery.addEventListener) darkQuery.addEventListener('change', showThemeBtn);
    start();
    $('prevMonth').addEventListener('click', function () { setMonth(shiftMonth(month, -1)); });
    $('nextMonth').addEventListener('click', function () { setMonth(shiftMonth(month, 1)); });
    $('addForm').addEventListener('submit', addPurchase);
    $('addBtn').addEventListener('click', openAdd);
    $('addTop').addEventListener('click', openAdd);
    initSide();
    $('moreQ').addEventListener('input', showMore);
    $('moreQ').addEventListener('keydown', function (e) {   // Enter opens the first match, Escape clears
      if (e.key === 'Enter') { var b = document.querySelector('#moreResults .more-hit'); if (b) { e.preventDefault(); b.click(); } }
      else if (e.key === 'Escape' && this.value) { e.preventDefault(); clearMore(); }
    });
    $('f-card').addEventListener('change', function () { savingsHint(); catHint(); });
    $('safeBtn').addEventListener('click', function () { SAFE_OPEN = !SAFE_OPEN; renderSafe(S.overview); });
    $('f-date').addEventListener('change', function () { nextLabel(); savingsHint(); });
    $('addClose').addEventListener('click', closeAdd);
    $('addSheet').addEventListener('click', function (e) { if (e.target === $('addSheet')) closeAdd(); });   // tap outside
    $('payClose').addEventListener('click', closePaySheet);
    $('fsClose').addEventListener('click', closeFilterSheet);
    $('fsShow').addEventListener('click', closeFilterSheet);
    $('fsClear').addEventListener('click', pfClear);
    $('fsSheet').addEventListener('click', function (e) { if (e.target === $('fsSheet')) closeFilterSheet(); });
    $('fsSheet').addEventListener('close', function () { $('fsBtn').focus(); });
    $('paySheet').addEventListener('click', function (e) { if (e.target === $('paySheet')) closePaySheet(); });
    $('addSheet').addEventListener('close', function () { if (openDD) ddClose(false); ($('addTop').offsetParent ? $('addTop') : $('addBtn')).focus(); });
    $('f-spent').addEventListener('click', function () { setMode('spent'); });
    $('f-refund').addEventListener('click', function () { setMode('refund'); });
    $('f-back').addEventListener('change', function () { $('f-back-row').hidden = !$('f-back').checked; if ($('f-back').checked) $('f-back-amt').focus(); });
    $('f-back-amt').addEventListener('focus', function () {   // start from half, the usual case
      var a = toCents($('f-amount').value);
      if (!$('f-back-amt').value && isFinite(a) && a > 0) $('f-back-amt').value = toInput(Math.round(a / 2));
    });
    $('f-income').addEventListener('click', function () { setMode('income'); });
    $('f-store').addEventListener('input', autoLabel);
    $('q').addEventListener('input', renderPurchases);
    $('fsBtn').addEventListener('click', openFilterSheet);
    $('pMenuBtn').addEventListener('click', function () { setMenu(!this.getAttribute('aria-expanded') || this.getAttribute('aria-expanded') === 'false'); });
    $('pMenu').addEventListener('keydown', function (e) { if (e.key === 'Escape') { setMenu(false); $('pMenuBtn').focus(); } });
    document.addEventListener('click', function (e) { if (!$('pMenu').hidden && !e.target.closest('.menu-wrap')) setMenu(false); });
    $('exportBtn').addEventListener('click', function () { setMenu(false); exportCsv(); });
    $('importBtn').addEventListener('click', function () { setMenu(false); openImport(); });
    $('pickBtn').addEventListener('click', togglePick);
    $('importClose').addEventListener('click', closeImport);
    $('lesClose').addEventListener('click', closeLes);
    $('noticeOk').addEventListener('click', function () { $('noticeSheet').close(); });
    $('noticeSheet').addEventListener('close', noticesSeen);
    $('lesSheet').addEventListener('close', function () { LES = null; clear($('lesRoot')); });
    $('importSheet').addEventListener('click', function (e) { if (e.target === $('importSheet')) closeImport(); });   // tap outside
    $('importSheet').addEventListener('close', function () { $('pMenuBtn').focus(); });
    $('guideForm').addEventListener('submit', guideNext);
    $('g-hello-go').addEventListener('click', helloDone);
    tourInit();
    $('g-pay-more').addEventListener('click', function () { G.more = true; guideNext({ preventDefault: function () {} }); });
    setupSlides();
    $('g-back').addEventListener('click', function () { guideStep(G.steps[G.steps.indexOf(G.step) - 1]); });
    $('g-skip').addEventListener('click', guideSkip);
    $('g-sub-add').addEventListener('click', function () { addRow($('g-subs'), subRow, {}, false).querySelector('input').focus(); });
    $('g-card-add').addEventListener('click', function () { addRow($('g-cards'), cardRow, {}, false).querySelector('input').focus(); });
    $('g-save-add').addEventListener('click', function () { addRow($('g-saves'), saveRow, {}, false).querySelector('input').focus(); });
    $('g-bill-add').addEventListener('click', function () { addRow($('g-bills-list'), billRow, {}, false).querySelector('input').focus(); });
    $('g-bills-list').addEventListener('input', billsTotal); $('g-bills-list').addEventListener('rows', billsTotal);
    $('g-subs').addEventListener('input', subsTotal); $('g-subs').addEventListener('rows', subsTotal);
    $('g-later').addEventListener('click', guideLater);
    $('g-freq').addEventListener('change', guidePay);
    $('g-dow').addEventListener('change', guidePay);
    $('g-varies').addEventListener('change', guidePay);
    ['g-hourly', 'g-rate', 'g-hours'].forEach(function (id) { $(id).addEventListener(id === 'g-hourly' ? 'change' : 'input', guidePay); });
    $('g-pay').addEventListener('input', guidePay);
    $('repSpan').addEventListener('change', renderReports);
    $('repMode').addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      REP_MODE = b.getAttribute('data-mode');
      [].forEach.call($('repMode').children, function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
      if (REPORT) { drawChart12(REPORT.months); drawDetail(REPORT.months); }
    });
    // phones: the Plan pages have a back button to the Plan hub
    [].forEach.call(document.querySelectorAll('[data-back]'), function (b) { b.addEventListener('click', function () { selectTab(tabs.indexOf($('tab-plan')), true); }); });
  }
  /* ---------- back and forward ----------
     Every move between screens (a tab, Setup or Settings and the part open in them) goes into the
     browser's history, so Back and Forward work: the browser buttons, Android's back gesture, and
     iPhone's edge swipe (the Home Screen app has it too, once there's somewhere to go back to).
     Months and pop-up sheets aren't screens and stay out of it. */
  var RESTORING = false, PLACE_DUE = false;
  function placeNow() {
    if ($('appView').hidden) return null;
    if (!$('view-setup').hidden) return { v: 'view-setup', part: SETUP_OPEN };
    if (!$('view-settings').hidden) return { v: 'view-settings', part: SETTINGS_OPEN };
    var t = tabs.filter(function (x) { return x.getAttribute('aria-selected') === 'true'; })[0];
    if (t && t.id === 'tab-purchases' && PF.cats.length) return { v: t.id, part: 'cats:' + PF.cats.join(',') };   // opened from a category: Forward brings the filter back
    return t ? { v: t.id } : null;
  }
  function samePlace(a, b) { return !!a && !!b && a.v === b.v && (a.part || null) === (b.part || null); }
  function rememberPlace() {   // once per round of changes, after they've all happened
    if (RESTORING || PLACE_DUE) return;
    PLACE_DUE = true;
    setTimeout(function () {
      PLACE_DUE = false;
      var p = placeNow(), was = history.state && history.state.place;
      if (!p || samePlace(p, was)) return;
      if (was) history.pushState({ place: p }, ''); else history.replaceState({ place: p }, '');
    }, 0);
  }
  function keepPlace() {   // a filter changed on Purchases: this same step remembers it, so Back brings back what was picked
    var p = placeNow(), was = history.state && history.state.place;
    if (!RESTORING && p && was && p.v === 'tab-purchases' && was.v === p.v && !samePlace(p, was)) history.replaceState({ place: p }, '');
  }
  function goTo(p) {
    RESTORING = true;
    try {
      if (p.v === 'view-setup') { showSetup(); if (p.part) openSetupPart(p.part); }
      else if (p.v === 'view-settings') { $('settingsBtn').click(); if (p.part) openSettingsPart(p.part); }
      else if ($(p.v) && !$(p.v).hidden) {
        if (p.v === 'tab-purchases') { if (!PF_READ) pfLoad(); PF.cats = p.part ? p.part.slice(5).split(',').map(Number) : []; pfSave(); DIRTY['view-purchases'] = true; }
        selectTab(tabs.indexOf($(p.v)), false);
      }
      else selectTab(0, false);   // a tool that's since been switched off
      window.scrollTo(0, 0);
    } finally { RESTORING = false; }
  }
  window.addEventListener('popstate', function (e) { if (e.state && e.state.place && !$('appView').hidden) goTo(e.state.place); });
  [['selectTab', selectTab], ['showPage', showPage], ['openSetupPart', openSetupPart], ['openSettingsPart', openSettingsPart]].forEach(function (f) {
    var orig = f[1], wrapped = function () { var r = orig.apply(this, arguments); rememberPlace(); return r; };
    if (f[0] === 'selectTab') selectTab = wrapped; else if (f[0] === 'showPage') showPage = wrapped;
    else if (f[0] === 'openSetupPart') openSetupPart = wrapped; else openSettingsPart = wrapped;
  });
  document.addEventListener('click', function (e) { if (e.target.closest('#setupBack, #settingsBack')) rememberPlace(); });   // back to a list

  init();
})();
