/* Runs in <head>, before the page is drawn, so a saved theme shows from the first frame instead of
   flashing the device's light or dark first. It reads the look the app saved on this device last
   time (the app itself applies the account's look again once it loads). "Match device" leaves the
   theme to the stylesheet's prefers-color-scheme rules. */
(function () {
  try {
    var p = JSON.parse(localStorage.getItem('budget.look.v2') || 'null');
    if (!p || typeof p !== 'object') return;
    var r = document.documentElement, ok = { test: function (v) { return typeof v === 'string' && /^[a-z]{1,20}$/.test(v); } };
    if (ok.test(p.theme) && p.theme !== 'system') r.setAttribute('data-theme', p.theme);
    if (ok.test(p.surface) && p.surface !== 'graphite') r.setAttribute('data-surface', p.surface);
    ['accent', 'text', 'density', 'motion'].forEach(function (k) { if (ok.test(p[k])) r.setAttribute('data-' + k, p[k]); });
  } catch (e) { /* storage blocked or unreadable: the stylesheet's defaults stand */ }
})();
