// Shows phone alerts. Nothing else: it keeps no pages and never touches the app's requests.
self.addEventListener('push', function (e) {
  var m = { title: 'Budget', body: 'Open Budget to see what\u2019s new.' };
  try { m = Object.assign(m, e.data.json()); } catch (x) { /* an empty message still has to show something */ }
  e.waitUntil(self.registration.showNotification(m.title, { body: m.body, icon: '/static/icon-192.png' }));
});
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (open) {
    return open.length ? open[0].focus() : self.clients.openWindow('/');
  }));
});
