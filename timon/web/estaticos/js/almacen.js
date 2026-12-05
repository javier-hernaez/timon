// Estado global de la web y conexión con el servidor (peticiones y eventos en directo).
import { useEffect, useState } from "./preact.js";

const oyentes = new Set();

export const estado = {
  sesion: null,        // { autenticado, tiene_clave, local, version }
  datos: null,         // /api/estado
  metricas: null,      // métricas en vivo del servidor
  preferencias: {},
  conectado: false,
  ruta: leerRuta(),
  tostadas: [],
  reloj: Date.now(),
};

let version = 0;

export function cambiar(parcial) {
  Object.assign(estado, parcial);
  version++;
  for (const oyente of oyentes) oyente();
}

export function useEstado() {
  const [, forzar] = useState(0);
  const vista = version;
  useEffect(() => {
    const oyente = () => forzar((n) => n + 1);
    oyentes.add(oyente);
    // El efecto llega después de pintar: si el estado cambió entre medias (p. ej. la respuesta de
    // /api/sesion al arrancar), ese aviso se perdió y hay que volver a pintar.
    if (version !== vista) oyente();
    return () => oyentes.delete(oyente);
  }, []);
  return estado;
}

// ---------------------------------------------------------------- rutas
export function leerRuta() {
  const url = new URL(location.href);
  const partes = url.pathname.split("/").filter(Boolean);
  return {
    vista: partes[0] || "inicio",
    encargo: partes[0] === "claude" && /^\d+$/.test(partes[1] || "") ? Number(partes[1]) : null,
    app: url.searchParams.get("app"),
    repo: url.searchParams.get("repo"),
  };
}

export function ir(destino, { reemplazar = false } = {}) {
  const url = new URL(destino, location.origin);
  if (url.pathname + url.search === location.pathname + location.search) return;
  history[reemplazar ? "replaceState" : "pushState"]({}, "", url.pathname + url.search);
  cambiar({ ruta: leerRuta() });
  if (!url.searchParams.has("app") && !url.searchParams.has("repo")) window.scrollTo({ top: 0 });
}

export function conParametro(nombre, valor) {
  const url = new URL(location.href);
  for (const otro of ["app", "repo"]) url.searchParams.delete(otro);
  if (valor) url.searchParams.set(nombre, valor);
  return url.pathname + url.search;
}

window.addEventListener("popstate", () => cambiar({ ruta: leerRuta() }));

// ----------------------------------------------------------- peticiones
export class ErrorApi extends Error {
  constructor(mensaje, estadoHttp) {
    super(mensaje);
    this.estado = estadoHttp;
  }
}

export async function api(ruta, { metodo = "GET", cuerpo, señal } = {}) {
  const opciones = { method: metodo, headers: { Accept: "application/json" }, credentials: "same-origin", signal: señal };
  if (metodo !== "GET") {
    opciones.headers["X-Timon"] = "1";
    if (cuerpo !== undefined) {
      opciones.headers["Content-Type"] = "application/json";
      opciones.body = JSON.stringify(cuerpo);
    }
  }
  let respuesta;
  try {
    respuesta = await fetch(ruta, opciones);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ErrorApi("No hay conexión con Timón.", 0);
  }
  if (respuesta.status === 401 && ruta !== "/api/entrar") {
    cambiar({ sesion: { ...(estado.sesion || {}), autenticado: false } });
  }
  if (respuesta.status === 204 || respuesta.status === 304) return null;
  let datos = null;
  try {
    datos = await respuesta.json();
  } catch {
    datos = null;
  }
  if (!respuesta.ok) throw new ErrorApi(datos?.error || `Error ${respuesta.status}`, respuesta.status);
  return datos;
}

// ------------------------------------------------------------- tostadas
let siguienteTostada = 1;
export function avisar(texto, { tono = "normal", duracion = 4200, accion } = {}) {
  const id = siguienteTostada++;
  cambiar({ tostadas: [...estado.tostadas, { id, texto, tono, accion }].slice(-4) });
  if (duracion) setTimeout(() => quitarTostada(id), duracion);
  return id;
}
export function quitarTostada(id) {
  cambiar({ tostadas: estado.tostadas.filter((t) => t.id !== id) });
}

// ------------------------------------------------------- estado general
let pidiendo = null;
let pendienteOtra = false;
let etiqueta = null;

export async function cargarEstado() {
  if (pidiendo) {
    pendienteOtra = true;
    return pidiendo;
  }
  pidiendo = (async () => {
    try {
      const cabeceras = { Accept: "application/json" };
      if (etiqueta && estado.datos) cabeceras["If-None-Match"] = etiqueta;
      const respuesta = await fetch("/api/estado", { headers: cabeceras, credentials: "same-origin" });
      if (respuesta.status === 401) {
        cambiar({ sesion: { ...(estado.sesion || {}), autenticado: false } });
        return;
      }
      if (respuesta.status === 304) return;
      if (respuesta.ok) {
        etiqueta = respuesta.headers.get("ETag");
        const datos = await respuesta.json();
        avisarCambios(estado.datos, datos);
        cambiar({ datos });
      }
    } catch {
      /* sin red: lo reintentará el siguiente evento o el temporizador */
    } finally {
      pidiendo = null;
      if (pendienteOtra) {
        pendienteOtra = false;
        cargarEstado();
      }
    }
  })();
  return pidiendo;
}

export async function cargarClaude() {
  const datos = await api("/api/claude");
  cambiar({ claude: datos.resumen, encargos: datos.encargos });
  return datos;
}

export async function cargarMetricas(horas = 24) {
  const datos = await api(`/api/metricas?horas=${horas}`);
  cambiar({ metricas: datos.vivas, historial: datos.historial });
  return datos;
}

// Avisos del navegador y tostadas cuando aparece algo grave nuevo.
function avisarCambios(antes, despues) {
  if (!antes) return;
  const previos = new Set(antes.atencion.filter((a) => a.nivel === "critico").map((a) => a.id));
  const nuevos = despues.atencion.filter((a) => a.nivel === "critico" && !previos.has(a.id));
  for (const aviso of nuevos) {
    avisar(aviso.titulo, { tono: "critico", duracion: 8000 });
    if (estado.preferencias.notificaciones && "Notification" in window && Notification.permission === "granted" && document.hidden) {
      try {
        new Notification(aviso.titulo, { body: aviso.detalle || "", tag: aviso.id, icon: "/estaticos/iconos/icono-192.png" });
      } catch {
        /* algunos navegadores solo permiten notificaciones desde el service worker */
      }
    }
  }
}

// -------------------------------------------------------- en directo
let fuente = null;
let reintento = null;

export function conectar() {
  if (fuente) return;
  fuente = new EventSource("/api/eventos");
  fuente.addEventListener("hola", () => {
    cambiar({ conectado: true });
    cargarEstado();
    cargarClaude().catch(() => {});
  });
  fuente.addEventListener("estado", () => cargarEstado());
  fuente.addEventListener("metricas", (e) => cambiar({ metricas: JSON.parse(e.data) }));
  fuente.addEventListener("claude", (e) => {
    const evento = JSON.parse(e.data);
    cambiar({ claude: { ...(estado.claude || {}), ...evento.resumen }, claudeEvento: evento });
  });
  fuente.addEventListener("bitacora", (e) => {
    const evento = JSON.parse(e.data);
    cambiar({ ultimoEvento: evento });
  });
  fuente.onerror = () => {
    cambiar({ conectado: false });
    fuente.close();
    fuente = null;
    clearTimeout(reintento);
    reintento = setTimeout(async () => {
      try {
        const sesion = await api("/api/sesion");
        cambiar({ sesion });
        if (sesion.autenticado) conectar();
      } catch {
        reintento = setTimeout(conectar, 5000);
      }
    }, 3000);
  };
}

export function desconectar() {
  if (fuente) fuente.close();
  fuente = null;
  cambiar({ conectado: false });
}

// Red de seguridad: si los eventos fallan sin avisar, refrescamos cada minuto.
setInterval(() => {
  cambiar({ reloj: Date.now() });
  if (estado.sesion?.autenticado && !document.hidden) cargarEstado();
}, 60_000);

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && estado.sesion?.autenticado) {
    cambiar({ reloj: Date.now() });
    cargarEstado();
    if (!fuente) conectar();
  }
});

// ------------------------------------------------------ preferencias
const LOCAL = "timon:preferencias";
export function preferenciasLocales() {
  try {
    return JSON.parse(localStorage.getItem(LOCAL) || "{}");
  } catch {
    return {};
  }
}
export function guardarPreferenciaLocal(clave, valor) {
  const actuales = { ...preferenciasLocales(), [clave]: valor };
  try {
    localStorage.setItem(LOCAL, JSON.stringify(actuales));
  } catch {
    /* modo privado: no pasa nada */
  }
  cambiar({ preferencias: { ...estado.preferencias, [clave]: valor } });
}

export function aplicarTema(tema) {
  if (tema === "dia" || tema === "noche") document.documentElement.dataset.tema = tema;
  else delete document.documentElement.dataset.tema;
}
