// Trinity Dashboard — Service Worker (Zieldatei 10.3.11).
// Cached NUR die statische "Shell" (HTML/JS/Manifest/Icons), damit die App
// offline überhaupt startet — /api/* und /ws bleiben bewusst UNGECACHT,
// "keine echten Daten offline" (Zieldatei). Ein Offline-Aufruf von /api/*
// schlägt dann einfach fehl, app.js zeigt das schon über den bestehenden
// "GETRENNT"-Zustand an, kein zusätzlicher Code hier nötig.

// v2 (2026-10-28): app.js schickt die Sitzung jetzt auch für Verlauf und WebSocket — neuer Name, damit der alte
// Cache samt alter app.js beim nächsten Start verworfen wird
// v3 (2026-11-09): Schriften lokal statt Google Fonts — die alte Seite mit dem Google-Link soll nicht aus dem Cache kommen
const CACHE_NAME = "trinity-shell-v7";   // v7 (2026-11-29): Farben aus /theme.css (Marketplace 5a); v6 (2026-11-16): Werkbank-Layout; v5: Nocturne-Palette und Inter; v4: Freigaben im Dashboard
const SHELL_FILES = ["/", "/app.js", "/manifest.json", "/icon-192.png", "/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // API- und WebSocket-Verkehr nie aus dem Cache bedienen — echte Daten
  // sollen nie offline "erfunden" werden.
  if (url.pathname.startsWith("/api/") || url.pathname === "/ws") {
    return;
  }

  // Shell: cache-first, damit die App auch offline sofort lädt; im
  // Hintergrund trotzdem versuchen zu aktualisieren (stale-while-revalidate).
  event.respondWith(
    caches.match(event.request).then((cached) => {
      const network = fetch(event.request)
        .then((response) => {
          if (response.ok) {
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, response.clone()));
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    })
  );
});
