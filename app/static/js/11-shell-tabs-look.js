  /* ---------- selects that depend on accounts and categories ---------- */
  function fillSelect(sel, items, keep) {
    var cur = sel.value; clear(sel);
    items.forEach(function (it) { sel.appendChild(opt(it[0], it[1])); });
    if (keep && cur) sel.value = cur;
    if (sel.selectedIndex < 0) sel.selectedIndex = 0;
  }
  function renderForms() {
    fillSelect($('f-card'), acctItems(), true);
    fillSelect($('f-cat'), [['', 'Pick for me']].concat(catItems()), true);
    var fc = $('f-card'), fixed = SESSION.user.prefs.card, pick = fixed && S.acctMap[fixed] ? fixed : recall(LAST_CARD);
    if (!fc.dataset.init && pick && S.acctMap[pick]) { fc.value = pick; fc.dataset.init = '1'; }
    var dl = $('storeList'); clear(dl);
    S.stores.forEach(function (n) { dl.appendChild(h('option', { value: n })); });
    autoLabel();
    // today, and it moves with the day unless you picked a date yourself
    var d = $('f-date'), auto = S.today.slice(0, 7) === month ? S.today : month + '-01';
    if (!d.value || d.value === d.dataset.auto || d.value.slice(0, 7) !== month) d.value = auto;
    d.dataset.auto = auto;
  }

  /* ---------- tabs ---------- */
  var tabs = [].slice.call(document.querySelectorAll('.tabs [role=tab]'));   // the main sections only, not the Overview pills
  var VIEWS = { 'view-overview': function () { renderOverview(S.overview); }, 'view-purchases': function () { renderPurchases(); },
    'view-bills': function () { renderComingUp(); renderCalendar(); renderFound(); renderBills(S.overview); renderSubs(); },
    'view-reports': function () { renderLedger(S.overview); renderReports(); var t = S.overview; drawChart(t); drawFlowChart(t); drawCatChart(t); showSlide(SLIDE.i, false); },
    'view-goals': function () { drawGoals(); }, 'view-debt': function () { drawDebt(); },
    'view-net': function () { drawNet(); }, 'view-retire': function () { drawRetire(); }, 'view-trips': function () { drawTrips(); },
    'view-plan': function () { drawPlan(); },
    'view-setup': function () { renderSetup(S.overview); }, 'view-settings': function () { renderSettings(); } };
  var DIRTY = {};
  function renderView(id) { if (!S) return; DIRTY[id] = false; VIEWS[id](); tidyTables($(id)); keyHints($(id)); addReveal($(id)); }
  /* Edit tables: the add row gets the column names as labels (phones show them), and once a
     list has something in it the empty add row waits behind "+ Add another". */
  /* A small (i) next to anything that needs explaining. Tap it for a sentence or two. */
  var INFO = {
    'Counts as spending': 'Turn this off for money that moves but isn\u2019t spending, like a card payment or a transfer to savings. It won\u2019t count against your budget.',
    'Rolls over': 'What you don\u2019t spend this month is added to next month\u2019s limit. If you go over, next month\u2019s limit goes down by that much. Off means every month starts fresh.',
    'Planned savings each month': 'What you mean to save each month. It\u2019s kept out of what\u2019s left over after bills and limits, so you don\u2019t spend it by accident.',
    'Credit limit': 'Optional. With it, the app shows how much of the card you\u2019re using. Staying under about 30% is good for your credit score. Leave it blank for a card with no preset limit, like Amex Gold. It\u2019s left out of the math, the same way credit scores mostly leave it out.',
    'Goal': 'Optional. A target for this account, so you can see how close you are.',
    'Store name contains': 'When a purchase\u2019s store name has this text in it, the purchase gets this category on its own. For example, aldi catches ALDI #1234.'
  };
  function infoBtn(label) {
    var b = h('button', { 'class': 'info-i', type: 'button', 'aria-label': 'What does ' + label + ' mean?', 'aria-expanded': 'false', text: 'i' });
    b.addEventListener('click', function (e) { e.stopPropagation(); showInfo(b, INFO[label]); });
    return b;
  }
  function showInfo(btn, text) {
    var old = $('infoBubble'), same = old && old._for === btn, hopping = !!old && !same;
    hideInfo();
    if (same) return;
    var bub = h('div', { 'class': 'info-bubble' + (hopping ? ' instant' : ''), id: 'infoBubble', role: 'note', text: text });
    bub._for = btn; btn.setAttribute('aria-expanded', 'true'); btn.setAttribute('aria-describedby', 'infoBubble');
    document.body.appendChild(bub);
    var r = btn.getBoundingClientRect(), w = Math.min(300, window.innerWidth - 32);
    bub.style.width = w + 'px';
    var left = Math.max(16, Math.min(window.innerWidth - w - 16, r.left + r.width / 2 - w / 2));
    bub.style.left = left + 'px';
    bub.style.setProperty('--ox', Math.round(r.left + r.width / 2 - left) + 'px');   // it grows out of its button
    bub.style.top = (r.bottom + window.scrollY + 8) + 'px';
  }
  function hideInfo() {
    var b = $('infoBubble'); if (!b) return;
    b._for.setAttribute('aria-expanded', 'false'); b._for.removeAttribute('aria-describedby'); b.remove();
  }
  document.addEventListener('click', function (e) { if (!e.target.closest || !e.target.closest('#infoBubble')) hideInfo(); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hideInfo(); });
  window.addEventListener('resize', hideInfo);
  /* The phone keyboard's action button says what Enter does: Search in a search box, Next when
     another field in the same form follows, Go on a form's last field, Done on a field that saves
     on its own. Fields that already say keep theirs. */
  var statusIds = 0;
  function keyHints(root) {
    var text = 'input:not([type]),input[type=text],input[type=email],input[type=password],input[type=search],input[type=url],input[type=tel]';
    // Each form's message line belongs to its fields, so a screen reader reads an error with the field.
    root = root || document;
    var forms = [].slice.call(root.querySelectorAll('form'));
    if (root.tagName === 'FORM') forms.unshift(root);
    forms.forEach(function (f) {
      var st = f.querySelector('.status');
      if (!st) return;
      if (!st.id) st.id = 'status-' + (++statusIds);
      [].forEach.call(f.querySelectorAll('input,select,textarea'), function (el) {
        var ids = (el.getAttribute('aria-describedby') || '').split(' ').filter(Boolean);
        if (ids.indexOf(st.id) < 0) el.setAttribute('aria-describedby', ids.concat(st.id).join(' '));
      });
    });
    [].forEach.call(root.querySelectorAll(text), function (el) {
      if (el.hasAttribute('enterkeyhint') && !el.hasAttribute('data-kh')) return;   // set in the page itself: keep it
      el.setAttribute('data-kh', '');
      if (el.type === 'search') return el.setAttribute('enterkeyhint', 'search');
      var form = el.form;
      if (!form) return el.setAttribute('enterkeyhint', 'done');
      // A form drawn while its page is folded away has no layout yet, so then only a [hidden] part
      // of the form itself and disabled fields count.
      var fields = [].filter.call(form.querySelectorAll(text), function (f) {
        var off = f.closest('[hidden]');
        return !f.disabled && !(off && off !== form && form.contains(off)) && (f.offsetParent || !form.offsetParent);
      });
      el.setAttribute('enterkeyhint', fields.indexOf(el) < fields.length - 1 ? 'next' : (form.id === 'forgotForm' ? 'send' : 'go'));
    });
  }
  function tidyTables(root) {
    [].forEach.call(root.querySelectorAll('table.tbl'), function (t) {
      [].forEach.call(t.querySelectorAll('thead th'), function (th) { if (INFO[th.textContent] && !th.querySelector('.info-i')) th.appendChild(infoBtn(th.textContent)); });
      [].forEach.call(t.querySelectorAll('tbody td[data-label]'), function (td) {
        var k = td.getAttribute('data-label');
        if (!INFO[k] || td.querySelector('.td-label')) return;
        td.classList.add('has-info');   // phones: a real label with the (i), in place of the plain one
        td.insertBefore(h('span', { 'class': 'td-label' }, [k, infoBtn(k)]), td.firstChild);
      });
      var heads = [].map.call(t.querySelectorAll('thead th'), function (th) { return th.querySelector('.sr-only') ? '' : th.firstChild && th.firstChild.nodeType === 3 ? th.firstChild.nodeValue : th.textContent; });
      [].forEach.call(t.querySelectorAll('tr.addrow'), function (tr) {
        [].forEach.call(tr.children, function (td, i) { if (!td.hasAttribute('data-label') && heads[i] && td.querySelector('input,select,.dd')) td.setAttribute('data-label', heads[i]); });
        var others = [].some.call(tr.parentNode.children, function (r) { return r !== tr && !r.classList.contains('addrow'); });
        if (!others || tr.hasAttribute('data-open')) return;
        tr.hidden = true;
        var more = h('button', { 'class': 'linkbtn small add-another', type: 'button', text: '+ Add another', onclick: function () {
          tr.hidden = false; tr.setAttribute('data-open', ''); more.remove(); var f = tr.querySelector('input,select,button'); if (f) f.focus(); } });
        t.parentNode.insertBefore(more, t.nextSibling);
      });
    });
  }
  function showView(id) { $(id).hidden = false; if (DIRTY[id] !== false) renderView(id); }
  function selectTab(i, focus) {
    tabs.forEach(function (tab, j) {
      var on = i === j;
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      if (on) showView(tab.getAttribute('aria-controls')); else $(tab.getAttribute('aria-controls')).hidden = true;
    });
    $('view-setup').hidden = true; $('view-settings').hidden = true;
    $('appView').classList.remove('on-page');
    var t = tabs[i];
    document.querySelector('.tabbar').classList.toggle('in-plan', !!t && (t.classList.contains('plan-tab') || t.id === 'tab-plan'));
    $('appView').classList.toggle('plan-view', !!t && (t.classList.contains('plan-tab') || t.id === 'tab-plan'));
    $('appView').classList.toggle('list-view', !!t && (t.id === 'tab-purchases' || t.id === 'tab-bills'));   // phones skip the hero here
    showPageName();
    if (focus) tabs[i].focus();
  }
  // Setup and Settings live in the profile menu, not the tabs. Opening one hides the tab views.
  function showPage(id, headingId) {
    tabs.forEach(function (tab, j) {
      tab.setAttribute('aria-selected', 'false'); tab.tabIndex = j === 0 ? 0 : -1;
      $(tab.getAttribute('aria-controls')).hidden = true;
    });
    $(id === 'view-setup' ? 'view-settings' : 'view-setup').hidden = true;
    showView(id);
    $('appView').classList.add('on-page');   // hides the summary, Add a purchase and the tabs
    window.scrollTo(0, 0);
    $(headingId).setAttribute('tabindex', '-1'); $(headingId).focus();
  }
  function showSetup() {
    SETUP_OPEN = null;
    DIRTY['view-setup'] = true;   // always open on the list, not the part you left
    showPage('view-setup', 'h-setup');
  }

  /* ---------- profile menu: Setup, Settings, Log out ---------- */
  function menuItems() { return [].slice.call($('profileMenu').querySelectorAll('[role=menuitem]')).filter(function (b) { return !b.hidden && getComputedStyle(b).display !== 'none'; }); }
  function openMenu(open, focusFirst) {
    $('profileMenu').hidden = !open;
    $('profile').classList.toggle('open', open);
    document.body.classList.toggle('menu-open', open);   // lifts the header above the bottom bar on phones
    $('profileBtn').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open && focusFirst) menuItems()[0].focus();
  }
  function initMenu() {
    $('profileBtn').addEventListener('click', function () { openMenu($('profileMenu').hidden, false); });
    $('profileBtn').addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openMenu(true, true); }
    });
    $('profileMenu').addEventListener('keydown', function (e) {
      var items = menuItems(), i = items.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); openMenu(false); $('profileBtn').focus(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); items[(i + items.length - 1) % items.length].focus(); }
      else if (e.key === 'Tab') openMenu(false);
    });
    $('profileMenu').addEventListener('click', function (e) { if (e.target.closest('[role=menuitem]')) openMenu(false); });
    document.addEventListener('click', function (e) { if (!e.target.closest('.profile') || e.target === $('profile')) openMenu(false); });
    $('setupBtn').addEventListener('click', showSetup);
    $('homeBtn').addEventListener('click', function () { selectTab(0, true); window.scrollTo(0, 0); });
    $('setupDone').addEventListener('click', function () { selectTab(0, true); });
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener('click', function () { selectTab(i, false); });
    tab.addEventListener('keydown', function (e) {
      var next = null;
      var shown = tabs.filter(function (t) { return t.offsetParent !== null; }), k = shown.indexOf(tab);
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = tabs.indexOf(shown[(k + 1) % shown.length]);
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = tabs.indexOf(shown[(k + shown.length - 1) % shown.length]);
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = tabs.length - 1;
      if (next !== null) { e.preventDefault(); selectTab(next, true); }
    });
  });

  /* ---------- wiring ---------- */
  function render() {
    var focusId = document.activeElement && document.activeElement.id;
    setMoneyFormat(S.settings.currency || 'USD', SESSION.user.prefs.cents !== false);
    showHidden();
    S.catMap = byId(S.categories);
    S.acctMap = byId(S.accounts);
    var t = S.overview;
    $('monthLabel').textContent = monthName(month) + ' ' + month.slice(0, 4);
    renderHero(t); renderNewMonth(); renderForms(); applyTools();
    // Only the view on screen is drawn now. The others are drawn when they're opened.
    Object.keys(VIEWS).forEach(function (id) { if (!$(id).hidden) renderView(id); else DIRTY[id] = true; });
    showPageName(); renderSide(t);
    if (focusId && $(focusId) && document.activeElement !== $(focusId)) $(focusId).focus();
    addReveal($('appView'));
    keyHints(document);
    popAfterRender();
    if ($('paySheet').open) renderPaySheet();   // paydays are asked about in Coming up, never in a popup on their own
  }
  // The month you're viewing survives a reload of this tab, but every fresh start opens the
  // current month. (It used to live in the address, so a home screen icon got stuck on one month.)
  var MONTH_KEY = 'budget.month';
  function setMonth(m) {
    month = m;
    try { sessionStorage.setItem(MONTH_KEY, m); } catch (e) { /* storage blocked */ }
    return load();
  }
  /* ---------- look: theme, accent, text size ---------- */
  // Fixed choices only. The server rejects anything else, and anything unexpected here falls
  // back to the default, so a bad value can never leave the page unreadable.
  var LOOK_KEY = 'budget.look.v2';   // v2: ignores looks saved before green became the default
  var LOOK_DEFAULT = { theme: 'system', accent: 'green', surface: 'graphite', text: 'normal', density: 'comfortable', motion: 'system' };
  var LOOK_CHOICES = { theme: ['system', 'light', 'dark'], accent: ['green', 'blue', 'teal', 'purple', 'orange', 'pink'],
    surface: ['graphite', 'classic', 'stone', 'slate', 'sandstone', 'granite', 'marble', 'basalt'], text: ['normal', 'large'], density: ['comfortable', 'compact'], motion: ['system', 'reduce'] };
  // [name, light background, dark background], for the two-shade dots. "graphite" is the saved name
  // of the default (now the Soft look), kept so looks saved before still load; Classic is the old one.
  var SURFACE_NAMES = { graphite: ['Soft', '#f0ebe1', '#1b1b1f'], classic: ['Classic', '#d9d6d1', '#212124'], stone: ['Stone', '#dcd9d7', '#1c1917'], slate: ['Slate', '#d5dbe3', '#0f172a'],
    sandstone: ['Sandstone', '#e2d9ca', '#221d17'], granite: ['Granite', '#d4d4d8', '#18181b'], marble: ['Marble', '#e6e5e1', '#1f2023'], basalt: ['Basalt', '#d6d9dd', '#0e1013'] };
  var STYLES = [['soft', 'Soft', 'graphite', 'green'], ['classic', 'Classic', 'classic', 'green'], ['riverstone', 'Riverstone', 'slate', 'teal'], ['desert', 'Desert', 'sandstone', 'orange'],
    ['granite', 'Granite', 'granite', 'blue'], ['amethyst', 'Amethyst', 'stone', 'purple'], ['rosequartz', 'Rose Quartz', 'marble', 'pink'], ['basalt', 'Night Basalt', 'basalt', 'blue']];
  function styleOf(p) { var m = STYLES.filter(function (x) { return x[2] === p.surface && x[3] === p.accent; })[0]; return m ? m[0] : 'custom'; }
  // [name, light-mode shade, dark-mode shade]. Each accent has two shades so it stays readable on both backgrounds.
  var ACCENT_NAMES = { blue: ['Blue', '#1f55c4', '#66a5f6'], green: ['Green', '#17693f', '#4bbf8a'], teal: ['Teal', '#09625b', '#2fc4b2'],
    purple: ['Purple', '#5d3fb5', '#a48ce0'], orange: ['Orange', '#8f4505', '#f0a04b'], pink: ['Pink', '#a3174d', '#f07ab0'] };
  function cleanLook(p) {
    var out = {};
    Object.keys(LOOK_DEFAULT).forEach(function (k) {
      out[k] = p && LOOK_CHOICES[k].indexOf(p[k]) > -1 ? p[k] : LOOK_DEFAULT[k];
    });
    return out;
  }
  function applyLook(p) {
    p = cleanLook(p);
    var r = document.documentElement;
    if (p.theme === 'system') r.removeAttribute('data-theme'); else r.setAttribute('data-theme', p.theme);
    r.setAttribute('data-accent', p.accent);
    r.setAttribute('data-text', p.text);
    r.setAttribute('data-density', p.density);
    if (p.surface === 'graphite') r.removeAttribute('data-surface'); else r.setAttribute('data-surface', p.surface);
    setTimeout(function () {   // the phone's status bar takes the background color
      var bg = getComputedStyle(r).getPropertyValue('--bg').trim();
      [].forEach.call(document.querySelectorAll('meta[name=theme-color]'), function (m) { if (bg) m.setAttribute('content', bg); });
    }, 0);
    r.setAttribute('data-motion', p.motion);
    remember(LOOK_KEY, JSON.stringify(p));   // so the next visit starts in the right look before login
    showThemeBtn();
    return p;
  }
  /* sun and moon button: flips between light and dark, and saves it like the Settings choice */
  var darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function isDark() {
    var t = document.documentElement.getAttribute('data-theme');
    return t ? t === 'dark' : !!(darkQuery && darkQuery.matches);
  }
  function showThemeBtn() {
    var dark = isDark(), b = $('themeBtn');
    b.classList.toggle('is-dark', dark);
    b.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
    b.title = b.getAttribute('aria-label');
  }
  function toggleTheme() {
    var p = cleanLook(SESSION && SESSION.user ? SESSION.user.prefs : JSON.parse(recall(LOOK_KEY) || 'null'));
    p.theme = isDark() ? 'light' : 'dark';
    var btn = $('themeBtn');   // a little bounce, and the new icon spins in (the CSS skips it for Reduce Motion)
    btn.classList.remove('pop'); void btn.offsetWidth; btn.classList.add('pop');
    btn.addEventListener('animationend', function done(e) { if (e.target === btn) { btn.classList.remove('pop'); btn.removeEventListener('animationend', done); } });
    function flip() { if (SESSION && SESSION.user) saveLook(p); else applyLook(p); }
    // The new theme grows out of the button as a circle. Browsers without view transitions,
    // Reduce Motion and the app's own Motion: Reduce get the plain instant flip.
    var r = document.documentElement;
    var still = r.getAttribute('data-motion') === 'reduce' || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    if (!document.startViewTransition || still) return flip();
    var b = $('themeBtn').getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2;
    var radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    r.classList.add('theme-reveal');
    var t = document.startViewTransition(flip);
    t.ready.then(function () {
      r.animate({ clipPath: ['circle(0 at ' + x + 'px ' + y + 'px)', 'circle(' + radius + 'px at ' + x + 'px ' + y + 'px)'] },
        { duration: 450, easing: 'ease-out', pseudoElement: '::view-transition-new(root)' });
    }).catch(function () {});
    t.finished.catch(function () {}).then(function () { r.classList.remove('theme-reveal'); });
  }
  function currentLook() {
    var f = $('lookForm'), p = {};
    Object.keys(LOOK_DEFAULT).forEach(function (k) { p[k] = f.elements[k].value; });
    return cleanLook(p);
  }
  function showLook(p) {
    var f = $('lookForm');
    Object.keys(LOOK_DEFAULT).forEach(function (k) { f.elements[k].value = p[k]; });
    $('look-style').value = styleOf(p);
  }
  // Prefs hold the look plus your display name and icon. Every save sends all of them, so
  // changing one never resets the others.
  function savePrefs(changes, msgId) {
    var p = {};
    Object.keys(SESSION.user.prefs || {}).forEach(function (k) { p[k] = SESSION.user.prefs[k]; });
    Object.keys(changes).forEach(function (k) { p[k] = changes[k]; });
    if (msgId) setMsg(msgId, 'Saving\u2026', false);
    return api('PUT', '/api/me/prefs', p).then(function (saved) {
      SESSION.user.prefs = saved; showWho();
      if (msgId) setMsg(msgId, 'Saved.', false);
      return saved;
    }).catch(function (e) { if (msgId) setMsg(msgId, plain(e), true); throw e; });
  }
  function saveLook(p) {
    p = applyLook(p);
    if (!(SESSION && SESSION.user)) return;
    if (S) { renderSide(S.overview); drawRingParts(S.overview); DIRTY = {}; Object.keys(VIEWS).forEach(function (id) { if (!$(id).hidden) renderView(id); else DIRTY[id] = true; }); }   // Auto card colors follow the new accent
    showLook(p);
    savePrefs(p, 'lookMsg').catch(function () {});
  }
  /* your name and icon, in the header and on the Settings page */
  var ICON_COLORS = { accent: 'Accent', green: 'Green', blue: 'Blue', teal: 'Teal', purple: 'Purple', orange: 'Orange', pink: 'Pink', gray: 'Gray' };
  function displayName(u) { return (u.prefs && u.prefs.name) || u.username; }
  function avatar(u, cls) {
    var name = u.name || displayName(u), icon = (u.prefs && u.prefs.icon) || u.icon || 'accent';
    return h('span', { 'class': 'avatar' + (cls ? ' ' + cls : ''), 'data-icon': icon, 'aria-hidden': 'true', text: name.charAt(0).toUpperCase() });
  }
  function showWho() {
    if (!(SESSION && SESSION.user)) return;
    $('who').textContent = displayName(SESSION.user);
    var a = $('avatar'); a.textContent = displayName(SESSION.user).charAt(0).toUpperCase();
    a.setAttribute('data-icon', SESSION.user.prefs.icon || 'accent');
  }
  function initLook() {
    var ss = $('look-surface');
    LOOK_CHOICES.surface.forEach(function (k) {
      var o = opt(k, SURFACE_NAMES[k][0]); o.setAttribute('data-light', SURFACE_NAMES[k][1]); o.setAttribute('data-dark', SURFACE_NAMES[k][2]); ss.appendChild(o);
    });
    var sty = $('look-style');
    STYLES.forEach(function (x) {
      var o = opt(x[0], x[1] + ' (' + SURFACE_NAMES[x[2]][0] + ' + ' + ACCENT_NAMES[x[3]][0].toLowerCase() + ')');
      o.setAttribute('data-light', ACCENT_NAMES[x[3]][1]); o.setAttribute('data-dark', SURFACE_NAMES[x[2]][2]); sty.appendChild(o);
    });
    sty.appendChild(opt('custom', 'Custom'));
    sty.addEventListener('change', function (e) {
      e.stopPropagation();
      var x = STYLES.filter(function (s2) { return s2[0] === sty.value; })[0];
      if (!x) return;   // Custom: leave the background and accent as they are
      $('look-surface').value = x[2]; $('look-accent').value = x[3];
      saveLook(currentLook());
    });
    var sel = $('look-accent');
    LOOK_CHOICES.accent.forEach(function (a) {
      var o = opt(a, ACCENT_NAMES[a][0]); o.setAttribute('data-light', ACCENT_NAMES[a][1]); o.setAttribute('data-dark', ACCENT_NAMES[a][2]);
      sel.appendChild(o);
    });
    var saved = null;
    try { saved = JSON.parse(recall(LOOK_KEY) || 'null'); } catch (e) { saved = null; }
    applyLook(saved);
    $('lookForm').addEventListener('change', function () { saveLook(currentLook()); });
    $('lookForm').addEventListener('submit', function (e) { e.preventDefault(); });
    $('settingsDone').addEventListener('click', function () { selectTab(0, true); });
    sortable($('billsBody'), 'bills');
    $('lookReset').addEventListener('click', function () { showLook(LOOK_DEFAULT); saveLook(LOOK_DEFAULT); });
    function openSettings(part) {
      showLook(cleanLook(SESSION && SESSION.user ? SESSION.user.prefs : null));
      setMsg('lookMsg', '', false);
      SETTINGS_OPEN = part || null;
      showPage('view-settings', 'h-settings');
      layoutSettings();
      if (part) $('settingsBack').focus();
    }
    $('settingsBtn').addEventListener('click', function () { openSettings(null); });
    $('g-2step').addEventListener('click', function () { hideGuide(); openSettings('accountRoot'); $('twoStep').scrollIntoView({ block: 'center' }); });
    $('cardsFix').addEventListener('click', openCheckin);
    initPanes();
    // Admins share their budget with an invite. Everyone else can pass on the app itself, to run their own copy.
    $('shareBtn').addEventListener('click', function () {
      if (SESSION.mode === 'password' && SESSION.user.is_admin) return openSettings('peopleRoot');
      var copied = function () { notice('Link copied. It shows how to set up your own copy of Budget.'); };
      if (navigator.share) return navigator.share({ title: 'Budget', text: 'A free budget app you run on your own server:', url: APP_HOME }).catch(function () {});
      try { navigator.clipboard.writeText(APP_HOME).then(copied, function () { notice('Your own copy of Budget: ' + APP_HOME); }); }
      catch (e) { notice('Your own copy of Budget: ' + APP_HOME); }
    });
    $('settingsBack').addEventListener('click', function () { var k = SETTINGS_OPEN; SETTINGS_OPEN = null; layoutSettings(); var r = $('settings-' + k); if (r) r.focus(); });
  }

