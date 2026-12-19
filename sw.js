// Service worker "red primero": con internet carga siempre la versión publicada; sin internet, la última copia.
const CACHE = 'micasa-6';
const BASICOS = ['./', './index.html', './manifest.json', './icon-180.png', './icon-192.png', './icon-512.png'];
const HOSTS = [self.location.origin, 'https://www.gstatic.com'];
self.addEventListener('install', e => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then(c => c.addAll(BASICOS)).catch(() => {})); });
self.addEventListener('activate', e => {
  e.waitUntil(Promise.all([caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))), self.clients.claim()]));
});
self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || !HOSTS.includes(url.origin)) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const red = fetch(req, url.origin === self.location.origin ? { cache: 'no-cache' } : {}).then(res => { if (res.ok) cache.put(req, res.clone()); return res; });
      const lento = new Promise((_, rej) => setTimeout(() => rej(new Error('lento')), 6000));
      return await Promise.race([red, lento]).catch(async () => (await cache.match(req, { ignoreSearch: true })) || red);
    } catch (err) { return (await cache.match(req, { ignoreSearch: true })) || Response.error(); }
  })());
});

// Avisos que manda el PC de casa (casa.py → push.py)
self.addEventListener('push', e => {
  let d = {}; try { d = e.data.json(); } catch (x) { d = { titulo: 'Mi Casa', texto: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.titulo || 'Mi Casa', { body: d.texto || '', icon: 'icon-192.png', badge: 'icon-192.png', tag: d.tag || undefined, data: { url: d.url || './' } }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || './', self.registration.scope).href;
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then(ws => {
    for (const w of ws) if (w.url.startsWith(url.split('#')[0]) && 'focus' in w) { w.navigate(url); return w.focus(); }
    return clients.openWindow(url);
  }));
});
