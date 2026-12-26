// SPDX-License-Identifier: Apache-2.0
// Companion phone app: keeps the app shell offline. Never caches "/api/" calls,
// so Review, Ask and Report always show what the Base has now.
const VERSION = "companion-app-21";
const SHELL = [
  "/app/",
  "/app/app.js",
  "/app/app.css",
  "/app/manifest.webmanifest",
  "/app/icon-180.png",
  "/app/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((n) => n !== VERSION).map((n) => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  if (!SHELL.includes(url.pathname)) return;
  // Cache first, so the app opens at once also away from home. The fetch updates
  // the cache in the background; a new version shows on the next start.
  event.respondWith(
    caches.open(VERSION).then(async (cache) => {
      const cached = await cache.match(event.request);
      const fresh = fetch(event.request)
        .then((response) => {
          if (response.ok) cache.put(event.request, response.clone());
          return response;
        })
        .catch(() => cached);
      return cached || fresh;
    })
  );
});
