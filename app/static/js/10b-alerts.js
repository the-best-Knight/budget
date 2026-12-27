  /* ---------- phone alerts, for the device you're on ---------- */
  var ALERT_KINDS = [['bills', 'A bill is due tomorrow'], ['over', 'A category goes over its limit'], ['details', 'Names and amounts too']];
  function alertsProblem() {   // why this browser can't get alerts, or null
    if (SESSION.demo) return 'Alerts are off in the demo.';
    if (!window.isSecureContext) return 'Alerts need the app\u2019s https address. Open Budget there, then come back to this page.';
    if ('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window) return null;
    return /iPhone|iPad|Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1
      ? 'On an iPhone or iPad, alerts work from the Home Screen app. In Safari tap Share, then Add to Home Screen, open Budget from there and come back to this page.'
      : 'This browser doesn\u2019t support alerts.';
  }
  function deviceSub() {   // this browser's own subscription, if it has one
    return navigator.serviceWorker.getRegistration('/').then(function (r) { return r ? r.pushManager.getSubscription() : null; });
  }
  function renderAlerts(root) {
    var body = h('div'), msg = h('p', { 'class': 'status', role: 'status', 'aria-live': 'polite' }), problem = alertsProblem();
    root.appendChild(cardHead('h-alerts', 'Alerts'));
    root.appendChild(h('p', { 'class': 'lede', text: 'A heads-up on this device, between 8 AM and 9 PM. Each one comes once. Signing out turns them off here.' }));
    root.appendChild(body); root.appendChild(msg);
    if (problem) { body.appendChild(h('p', { text: problem })); return; }
    function fail(e) { setMsgEl(msg, e instanceof DOMException ? 'This browser couldn\u2019t turn alerts on. Check your connection and try again.' : plain(e), true); }
    function put(sub, st) {
      var j = sub.toJSON();
      return api('PUT', '/api/me/alerts', { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth, bills: st.bills, over: st.over, details: st.details });
    }
    function turnOn() {   // asking has to come straight from the tap, or iPhones refuse
      return Notification.requestPermission().then(function (p) {
        if (p !== 'granted') throw new Error('Alerts are blocked for Budget. Allow them in this device\u2019s notification settings, then try again.');
        return Promise.all([api('GET', '/api/me/alerts'), navigator.serviceWorker.register('/sw.js').then(function () { return navigator.serviceWorker.ready; })]);
      }).then(function (r) {
        var key = Uint8Array.from(atob(r[0].key.replace(/-/g, '+').replace(/_/g, '/')), function (c) { return c.charCodeAt(0); });
        return r[1].pushManager.getSubscription().then(function (old) { return old ? old.unsubscribe() : null; })   // one made with another key won't work
          .then(function () { return r[1].pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }); });
      }).then(function (sub) {
        var st = { on: true, bills: true, over: true, details: false };
        return put(sub, st).then(function () { draw(sub, st); setMsgEl(msg, 'On for this device.', false); });
      }).catch(fail);
    }
    function draw(sub, st) {
      clear(body);
      if (!st.on) { body.appendChild(h('button', { 'class': 'btn', type: 'button', id: 'alertsOn', text: 'Turn on for this device', onclick: turnOn })); return; }
      body.appendChild(h('fieldset', { 'class': 'tools-pick' }, [h('legend', { text: 'What to send' })].concat(ALERT_KINDS.map(function (k) {
        var cb = h('input', { type: 'checkbox', id: 'alert-' + k[0] }); cb.checked = st[k[0]];
        cb.addEventListener('change', function () { st[k[0]] = cb.checked; put(sub, st).then(function () { setMsgEl(msg, 'Saved.', false); }).catch(fail); });
        return h('label', { 'class': 'check' }, [cb, document.createTextNode(k[1])]);
      })).concat([h('p', { 'class': 'hint', text: 'With names and amounts off, an alert only says something like \u201cA bill is due tomorrow.\u201d Anyone who sees your lock screen can read it.' })])));
      body.appendChild(h('div', { 'class': 'found-acts mt' }, [
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Send a test', onclick: function () {
          api('POST', '/api/me/alerts/test', { endpoint: sub.endpoint }).then(function () { setMsgEl(msg, 'Sent. It should show up in a few seconds.', false); }).catch(fail); } }),
        h('button', { 'class': 'btn ghost', type: 'button', text: 'Turn off', onclick: function () {
          api('POST', '/api/me/alerts/off', { endpoint: sub.endpoint }).then(function () { return sub.unsubscribe(); })
            .then(function () { draw(null, { on: false }); setMsgEl(msg, 'Off for this device.', false); }).catch(fail); } })]));
    }
    deviceSub().then(function (sub) {
      return sub && Notification.permission === 'granted' ? api('POST', '/api/me/alerts/status', { endpoint: sub.endpoint }).then(function (st) { draw(sub, st); }) : draw(null, { on: false });
    }).catch(fail);
  }

