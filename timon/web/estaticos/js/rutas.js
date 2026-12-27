// Direcciones de la web: qué página pide cada una y cómo ir de una a otra sin recargar.
import { html } from "./preact.js";
import { cambiar, estado } from "./almacen.js";

const PAGINAS = new Set(["apps", "codigo", "servidor", "seguridad", "pendientes", "bitacora", "claude", "ajustes", "abrir"]);

const limpio = (parte) => { try { return decodeURIComponent(parte); } catch { return parte; } };

export function leerRuta(direccion = location.href) {
  const partes = new URL(direccion, location.origin).pathname.split("/").filter(Boolean).map(limpio);
  const [vista, id = null, sub = null] = partes;
  if (!vista) return { vista: "inicio", id: null, sub: null };
  return { vista: PAGINAS.has(vista) ? vista : "perdida", id, sub };
}

export const rutaApp = (id) => `/apps/${encodeURIComponent(id)}`;
export const rutaRepo = (nombre, sub) => `/codigo/${encodeURIComponent(nombre)}${sub ? "/" + sub : ""}`;

// Las direcciones que usaba Timón antes de tener una página por app y por repo.
export function direccionNueva(direccion = location.href) {
  const url = new URL(direccion, location.origin);
  const app = url.searchParams.get("app");
  const repo = url.searchParams.get("repo");
  if (app) return rutaApp(app);
  if (repo) return rutaRepo(repo);
  return url.pathname === "/servicios" ? "/servidor/contenedores" : null;
}

export function alSitio(ancla) {
  // La página nueva se pinta después de cambiar el estado: se espera a que exista.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const destino = ancla ? document.getElementById(ancla.slice(1)) : null;
    if (destino?.matches("input")) return destino.focus();
    if (destino) destino.scrollIntoView({ block: "start" });
    else window.scrollTo({ top: 0 });
    // Quien use lector de pantalla o teclado empieza por el título de la página a la que ha ido.
    return document.querySelector("#contenido h1")?.focus({ preventScroll: true });
  }));
}

export function ir(destino, { reemplazar = false } = {}) {
  const url = new URL(destino, location.origin);
  const nueva = url.pathname + url.search + url.hash;
  const antes = estado.ruta;
  if (nueva !== location.pathname + location.search + location.hash) history[reemplazar ? "replaceState" : "pushState"]({}, "", nueva);
  const ruta = leerRuta();
  cambiar({ ruta });
  // Cambiar de pestaña dentro de una misma página no mueve la vista.
  if (url.hash || ruta.vista !== antes.vista || (ruta.id !== antes.id && ruta.vista !== "servidor")) alSitio(url.hash);
}

window.addEventListener("popstate", () => cambiar({ ruta: leerRuta() }));

// Un enlace interno: navega sin recargar, pero deja abrirlo en otra pestaña como cualquier enlace.
export function Enlace({ a, children, onClick, ...resto }) {
  const pulsar = (e) => {
    onClick?.(e);
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    ir(a);
  };
  return html`<a ...${resto} href=${a} onClick=${pulsar}>${children}</a>`;
}
