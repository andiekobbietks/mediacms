/* Watch-session player shell: offline-capable page shell only.
   Media bytes are never cached here; tokens stay short-lived. */
var CACHE = 'watch-shell-v1';
self.addEventListener('install', function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(['/manifest.webmanifest']); }).catch(function () {}));
  self.skipWaiting();
});
self.addEventListener('activate', function (e) { e.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', function (e) {
  var url = new URL(e.request.url);
  if (url.pathname === '/api/token' && e.request.method === 'POST') {
    e.respondWith(fetch(e.request).catch(function () {
      return new Response(JSON.stringify({ error: 'offline' }), {
        status: 503, headers: { 'Content-Type': 'application/json' }
      });
    }));
    return;
  }
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(function () {
      return caches.match('/manifest.webmanifest');
    }));
  }
});
