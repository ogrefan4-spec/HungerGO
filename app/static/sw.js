// Service worker HungerGO : notifications push et consultation hors ligne du dernier menu.
const CACHE = "hungergo-v2";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/static/style.css", "/static/icons/icone-192.png"])));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((cles) => Promise.all(cles.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/static/")) {
    // Fichiers statiques : cache d'abord
    e.respondWith(caches.match(req).then((r) => r || fetch(req)));
  } else if (req.mode === "navigate") {
    // Pages : réseau d'abord, dernière version en cache si le serveur est injoignable
    e.respondWith(
      fetch(req).then((r) => {
        const copie = r.clone();
        caches.open(CACHE).then((c) => c.put(req, copie));
        return r;
      }).catch(() => caches.match(req).then((r) => r || caches.match("/")))
    );
  }
});

self.addEventListener("push", (e) => {
  let d = { title: "HungerGO", body: "Ton menu du jour est prêt", url: "/" };
  try { d = Object.assign(d, e.data.json()); } catch (_) {}
  e.waitUntil(
    self.registration.showNotification(d.title, {
      body: d.body,
      icon: "/static/icons/icone-192.png",
      badge: "/static/icons/badge-96.png",
      tag: d.tag || "menu",
      renotify: true,
      data: { url: d.url },
    })
  );
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const cible = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((fenetres) => {
      for (const f of fenetres) {
        if ("focus" in f) { f.navigate(cible); return f.focus(); }
      }
      return self.clients.openWindow(cible);
    })
  );
});
