// Deja instalar Timón como app y que se vea algo aunque no haya red.
// Los datos nunca se guardan: siempre son los de ahora. Tampoco lo de /abrir, que lleva un pase de un solo uso.
const CACHE = "timon-v2";

self.addEventListener("install", (evento) => {
  evento.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/", "/estaticos/css/timon.css", "/estaticos/js/preact.js"])));
  self.skipWaiting();
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(caches.keys().then((claves) => Promise.all(claves.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (evento) => {
  const { request: peticion } = evento;
  const url = new URL(peticion.url);
  const pagina = peticion.mode === "navigate";
  if (peticion.method !== "GET" || url.origin !== location.origin || /^\/(api|abrir)\//.test(url.pathname)) return;
  // Primero la red; si no hay, lo último que se vio.
  evento.respondWith(
    fetch(peticion)
      .then((respuesta) => {
        if (respuesta.ok && (pagina || /^\/(estaticos|iconos)\//.test(url.pathname))) {
          const copia = respuesta.clone();
          caches.open(CACHE).then((c) => c.put(pagina ? "/" : peticion, copia));
        }
        return respuesta;
      })
      .catch(() => caches.match(pagina ? "/" : peticion)),
  );
});
