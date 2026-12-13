/* Yes Print CRM 360 service worker.
   - Never caches API calls or pages (they hold private, changing data).
   - Caches Next.js build files, which have unique names, so the app opens fast.
   - Shows a friendly offline page when the phone has no internet. */
const VERSION = "ct360-v5"; // v5: urgent group notifications (v4: Yes Print logo icons)
const OFFLINE_URL = "/offline.html";
const PRECACHE = [OFFLINE_URL, "/icons/icon-192.png", "/icons/icon-512.png", "/icons/badge-96.png"];

self.addEventListener("install", (event) => {
  // Each file is cached on its own: one missing or blocked file must not stop the service worker (and the app
  // install) from working, which c.addAll() would do.
  event.waitUntil(
    caches
      .open(VERSION)
      .then((c) => Promise.all(PRECACHE.map((u) => c.add(new Request(u, { cache: "reload" })).catch(() => undefined))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;

  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE_URL)));
    return;
  }
  if (url.pathname.startsWith("/_next/static/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.match(req).then(
        (hit) =>
          hit ||
          fetch(req).then((res) => {
            if (res.ok) {
              const copy = res.clone();
              caches.open(VERSION).then((c) => c.put(req, copy));
            }
            return res;
          }),
      ),
    );
  }
});

/* ---------------------------------------------------------------- phone push notifications */

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { title: "Yes Print CRM 360", body: event.data ? event.data.text() : "" };
  }
  const title = data.title || "Yes Print CRM 360";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: data.body || "",
      icon: "/icons/icon-192.png",
      badge: "/icons/badge-96.png", // small white icon in the Android status bar
      tag: data.tag || undefined, // a newer message about the same task replaces the older one
      renotify: true, // ...and still rings again
      // v2.30: high-priority group messages stay on screen until opened and vibrate harder
      requireInteraction: !!data.urgent,
      vibrate: data.urgent ? [400, 150, 400, 150, 400] : [200, 100, 200],
      timestamp: Date.now(),
      data: { url: data.url || "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin);
  if (target.origin !== self.location.origin) return; // only ever open our own pages
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      for (const w of wins) {
        if (new URL(w.url).origin === self.location.origin && "focus" in w) {
          w.navigate(target.href).catch(() => undefined);
          return w.focus();
        }
      }
      return self.clients.openWindow(target.href);
    }),
  );
});

// The phone's push service renewed the subscription: tell Yes Print CRM 360 about the new one.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil(
    self.clients.matchAll({ type: "window" }).then((wins) => wins.forEach((w) => w.postMessage({ type: "push-resubscribe" }))),
  );
});
