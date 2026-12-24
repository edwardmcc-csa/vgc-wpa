// Keeps the page itself for use without a connection, when it is served over https.
// Games are never put here: they stay in the page, or in the browser if you keep them.
const NAME = "match-review-1";
const FILES = ["./", "index.html", "style.css", "records.js", "example.js", "app.js", "manifest.webmanifest",
  "icon-180.png", "icon-192.png", "icon-512.png"];
self.addEventListener("install", e => e.waitUntil(caches.open(NAME).then(c => c.addAll(FILES))));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(keys =>
  Promise.all(keys.filter(k => k.startsWith("match-review-") && k !== NAME).map(k => caches.delete(k))))));
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  // the newest page when there is a connection, the kept one when there is not
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request, {ignoreSearch: true})));
});
