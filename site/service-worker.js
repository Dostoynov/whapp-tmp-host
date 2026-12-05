// Retire the historical cache-first worker at the same URL. HTML must follow the current release.
self.addEventListener('install', (event) => event.waitUntil(self.skipWaiting()))
self.addEventListener('activate', (event) =>
  event.waitUntil(
    (async () => {
      await caches.delete('cache-v2')
      await self.clients.claim()
      await self.registration.unregister()
    })(),
  ),
)
