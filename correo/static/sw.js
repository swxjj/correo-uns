'use strict';
const CACHE = 'correo-public-__ASSET_VERSION__';
// Complete cache allowlist. NEVER add / or /api/ here.
const PUBLIC = ['/offline.html','/style.css','/reader.css','/app.js','/login.js','/pwa.js','/manifest.webmanifest','/icons/icon-192.png','/icons/icon-512.png','/icons/apple-touch-icon.png'];
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(PUBLIC.map(path => new Request(path, {cache:'reload'})))));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('correo-public-') && key !== CACHE).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});
self.addEventListener('message', event => {if (event.data === 'ACTIVATE_UPDATE') self.skipWaiting();});
self.addEventListener('fetch', event => {
  const request = event.request, url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  // Always obtain fresh sessions and CSRF from the server. Never cache private HTML.
  if (request.mode === 'navigate' && url.pathname === '/') {
    event.respondWith(fetch(new Request(request, {cache:'no-store'})).catch(async () => {
      const cache = await caches.open(CACHE);
      return await cache.match('/offline.html') || Response.error();
    })); return;
  }
  if (!url.search && PUBLIC.includes(url.pathname)) {
    event.respondWith(caches.open(CACHE).then(async cache => {
      const response = await fetch(new Request(request, {cache:'no-store'})).catch(() => null);
      if (response?.ok && response.type === 'basic') {await cache.put(request, response.clone()); return response;}
      return await cache.match(request) || response || Response.error();
    }));
  }
});
