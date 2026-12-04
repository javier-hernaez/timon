// Service worker mínimo: deja instalar Timón como app y que arranque aunque la red tarde.
// La API nunca se guarda en caché: los datos siempre son los de ahora.
const CACHE = "timon-v1";

self.addEventListener("install", (evento) => {
  evento.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/", "/estaticos/css/timon.css", "/estaticos/js/preact.js"])));
  self.skipWaiting();
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(caches.keys().then((claves) => Promise.all(claves.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (evento) => {
  const url = new URL(evento.request.url);
  if (evento.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  // Primero la red; si no hay, lo último que se vio.
  evento.respondWith(
    fetch(evento.request)
      .then((respuesta) => {
        if (respuesta.ok && (url.pathname.startsWith("/estaticos/") || evento.request.mode === "navigate")) {
          const copia = respuesta.clone();
          caches.open(CACHE).then((c) => c.put(evento.request.mode === "navigate" ? "/" : evento.request, copia));
        }
        return respuesta;
      })
      .catch(() => caches.match(evento.request.mode === "navigate" ? "/" : evento.request)),
  );
});
