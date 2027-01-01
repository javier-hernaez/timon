// Estado global de la web y conexión con el servidor (peticiones y eventos en directo).
import { useEffect, useState } from "./preact.js";

const oyentes = new Set();

export const estado = {
  sesion: null,        // { autenticado, otro_pais, tiene_clave, clave_de_centinela, valen_dos_claves, pide_llave, local, version }
  datos: null,         // /api/estado
  metricas: null,      // medidas en vivo del servidor
  historial: null,     // las de las últimas 24 horas
  preferencias: {},
  conectado: null,     // null hasta la primera conexión
  sinConexionDesde: null,
  ruta: null,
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

// ----------------------------------------------------------- peticiones
class ErrorApi extends Error {
  constructor(mensaje, estadoHttp, datos) {
    super(mensaje);
    this.estado = estadoHttp;
    this.datos = datos;
  }
}

// Aquí un 401 es «esa contraseña no» y no «te has quedado sin sesión».
const PARA_ENTRAR = new Set(["/api/entrar", "/api/llave/entrar"]);

function sesionPerdida() {
  cambiar({ sesion: { ...(estado.sesion || {}), autenticado: false } });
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
    throw new ErrorApi("No hay conexión con Timón. Comprueba tu red o prueba otra vez en un momento.", 0);
  }
  if (respuesta.status === 401 && !PARA_ENTRAR.has(ruta)) sesionPerdida();
  if (respuesta.status === 204 || respuesta.status === 304) return null;
  let datos = null;
  try {
    datos = await respuesta.json();
  } catch {
    datos = null;
  }
  if (!respuesta.ok) throw new ErrorApi(datos?.error || `Timón ha respondido con un error ${respuesta.status}.`, respuesta.status, datos);
  return datos;
}

// Vuelve a pedir algo cada cierto tiempo mientras la página se vea, y en el acto si cambia `vez`.
export function usePeriodico(ruta, segundos, vez = 0) {
  const [datos, setDatos] = useState(null);
  useEffect(() => {
    if (!ruta) return undefined;
    let vivo = true;
    const cargar = () => api(ruta).then((d) => vivo && setDatos(d)).catch(() => {}); // si falla, se queda lo que había
    cargar();
    const cada = setInterval(() => { if (!document.hidden) cargar(); }, segundos * 1000);
    return () => { vivo = false; clearInterval(cada); };
  }, [ruta, vez]);
  return datos;
}

// ------------------------------------------------------- avisos breves
let siguienteTostada = 1;
export function avisar(texto, { tono = "normal", duracion = 4200, accion } = {}) {
  const id = siguienteTostada++;
  cambiar({ tostadas: [...estado.tostadas, { id, texto, tono, accion }].slice(-3) });
  // Con un botón dentro hace falta más tiempo para llegar a pulsarlo.
  if (duracion) setTimeout(() => quitarTostada(id), accion ? Math.max(duracion, 7000) : duracion);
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
      if (respuesta.status === 401) return sesionPerdida();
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

export async function cargarMetricas() {
  const datos = await api("/api/metricas?horas=24");
  cambiar({ metricas: datos.vivas, historial: datos.historial });
  return datos;
}

export async function comprobarTodo() {
  await api("/api/actualizar", { metodo: "POST", cuerpo: {} });
  avisar("Comprobando todo otra vez…");
}

// Lo que se acaba de parar o reiniciar desde aquí: que se note no es noticia.
const tocados = new Map();
export const anotarTocado = (nombre) => tocados.set(nombre, Date.now());
const recienTocado = (aviso) => [aviso.id, ...aviso.acciones.map((a) => a.contenedor || a.unidad)].some((nombre) => Date.now() - (tocados.get(nombre) || 0) < 60_000);

// Aviso del navegador y mensaje breve cuando aparece algo grave nuevo.
function avisarCambios(antes, despues) {
  if (!antes) return;
  const previos = new Set(antes.atencion.filter((a) => a.nivel === "critico").map((a) => a.id));
  const nuevos = despues.atencion.filter((a) => a.nivel === "critico" && !previos.has(a.id) && !recienTocado(a));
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
    cambiar({ conectado: true, sinConexionDesde: null });
    cargarEstado();
    cargarClaude().catch(() => {});
  });
  fuente.addEventListener("estado", () => cargarEstado());
  fuente.addEventListener("metricas", (e) => cambiar({ metricas: JSON.parse(e.data), reloj: Date.now() }));
  fuente.addEventListener("claude", (e) => {
    const evento = JSON.parse(e.data);
    cambiar({ claude: { ...(estado.claude || {}), ...evento.resumen }, claudeEvento: evento });
  });
  fuente.addEventListener("bitacora", (e) => cambiar({ ultimoEvento: JSON.parse(e.data) }));
  fuente.onerror = () => {
    cambiar({ conectado: false, sinConexionDesde: estado.sinConexionDesde || Date.now() });
    fuente?.close();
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
  clearTimeout(reintento);
  fuente?.close();
  fuente = null;
  cambiar({ conectado: null, sinConexionDesde: null });
}

// Red de seguridad: si los eventos fallan sin avisar, se refresca cada minuto; la gráfica del día, cada cinco.
let minutos = 0;
setInterval(() => {
  cambiar({ reloj: Date.now() });
  if (!estado.sesion?.autenticado || document.hidden) return;
  cargarEstado();
  if (++minutos % 5 === 0) cargarMetricas().catch(() => {});
}, 60_000);

document.addEventListener("visibilitychange", () => {
  if (document.hidden || !estado.sesion?.autenticado) return;
  cambiar({ reloj: Date.now() });
  cargarEstado();
  cargarMetricas().catch(() => {});
  if (!fuente) conectar();
});

// ------------------------------------------------------ preferencias
// Las de este navegador (tema, dónde se abren las apps, avisos) se guardan aquí; el orden del índice, en el servidor.
const LOCAL = "timon:preferencias";
export function preferenciasLocales() {
  try {
    return JSON.parse(localStorage.getItem(LOCAL) || "{}");
  } catch {
    return {};
  }
}
export function guardarPreferenciaLocal(clave, valor) {
  try {
    localStorage.setItem(LOCAL, JSON.stringify({ ...preferenciasLocales(), [clave]: valor }));
  } catch {
    /* modo privado: vale hasta que se cierre la pestaña */
  }
  cambiar({ preferencias: { ...estado.preferencias, [clave]: valor } });
}

export function aplicarTema(tema) {
  if (tema === "dia" || tema === "noche") document.documentElement.dataset.tema = tema;
  else delete document.documentElement.dataset.tema;
}

export function appPorId(id) {
  return estado.datos?.apps?.find((a) => a.id === id) || null;
}
