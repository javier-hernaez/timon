// Lo que se puede hacer desde Timón: reiniciar, parar, leer registros, completar… cada cosa con su pregunta.
import { html, useEffect, useMemo, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { anotarTocado, api, avisar, cambiar, cargarEstado, estado, quitarTostada, useEstado } from "../almacen.js";
import { Enlace, rutaApp, rutaRepo } from "../rutas.js";
import { BotonAccion, Dialogo, confirmar, copiar, useAccion } from "./comun.js";
import { hora, listaY } from "../formato.js";

const VERBOS = {
  reiniciar: { boton: "Reiniciar", hecho: "reiniciado", mientras: "Reiniciando" },
  arrancar: { boton: "Arrancar", hecho: "arrancado", mientras: "Arrancando" },
  parar: { boton: "Parar", hecho: "parado", mientras: "Parando" },
  eliminar: { boton: "Eliminar", hecho: "eliminado", mientras: "Eliminando" },
};

// Dice que está en ello, lo hace y cuenta el resultado.
async function hacer(nombre, accion, funcion, piezas = [nombre]) {
  const verbo = VERBOS[accion];
  piezas.forEach(anotarTocado);
  const aviso = avisar(`${verbo.mientras} ${nombre}…`, { duracion: 0 });
  try {
    await funcion();
    avisar(`${nombre}: ${verbo.hecho}.`);
    setTimeout(cargarEstado, 1200);
    return true;
  } catch (error) {
    avisar(error.message, { tono: "critico", duracion: 9000 });
    return false;
  } finally {
    quitarTostada(aviso);
  }
}

const cuidadoCon = (unidad) => estado.datos?.avisos_unidades?.[unidad]
  || (unidad === "timon.service" ? "Es el propio Timón: la página se reconecta sola en unos segundos." : null);

export async function accionContenedor(nombre, accion) {
  const textos = {
    reiniciar: "Se para y vuelve a arrancar. La app no responderá durante unos segundos.",
    arrancar: "Arranca con la configuración que ya tenía.",
    parar: "La app dejará de funcionar hasta que lo arranques otra vez.",
    eliminar: "Se borra el contenedor parado. Sus volúmenes y su imagen se quedan.",
  };
  const peligro = accion === "parar" || accion === "eliminar";
  if (!await confirmar({ titulo: `¿${VERBOS[accion].boton} ${nombre}?`, texto: textos[accion], boton: VERBOS[accion].boton, peligro })) return false;
  return hacer(nombre, accion, () => api(`/api/contenedores/${encodeURIComponent(nombre)}/${accion}`, { metodo: "POST" }));
}

export async function accionUnidad(nombre, accion) {
  const alerta = cuidadoCon(nombre);
  const texto = accion === "parar" ? "El servicio dejará de funcionar hasta que lo arranques otra vez." : accion === "arrancar" ? "Se pone en marcha ahora." : "Se para y vuelve a arrancar.";
  if (!await confirmar({ titulo: `¿${VERBOS[accion].boton} ${nombre}?`, texto, alerta, boton: VERBOS[accion].boton, peligro: accion === "parar" || Boolean(alerta) })) return false;
  return hacer(nombre, accion, () => api(`/api/unidades/${encodeURIComponent(nombre)}/${accion}`, { metodo: "POST" }));
}

// Lo que hay que reiniciar para reiniciar una app: sus contenedores y sus servicios en marcha.
export function piezasDe(app) {
  const { contenedores = [], unidades = [] } = estado.datos || {};
  return [
    ...contenedores.filter((c) => app.contenedores.includes(c.nombre) && !c.una_vez).map((c) => ({ nombre: c.nombre, ruta: `/api/contenedores/${encodeURIComponent(c.nombre)}/reiniciar` })),
    ...unidades.filter((u) => app.unidades.includes(u.nombre) && u.usuario && !u.programada && !u.nombre.endsWith(".timer"))
      .map((u) => ({ nombre: u.nombre, ruta: `/api/unidades/${encodeURIComponent(u.nombre)}/reiniciar` })),
  ];
}

export async function reiniciarApp(app) {
  const piezas = piezasDe(app);
  const alerta = piezas.map((p) => cuidadoCon(p.nombre)).filter(Boolean).join(" ");
  const ok = await confirmar({
    titulo: `¿Reiniciar ${app.nombre}?`, boton: "Reiniciar", alerta: alerta || null, peligro: Boolean(alerta),
    texto: `Se reinicia ${listaY(piezas.map((p) => p.nombre))}. No responderá durante unos segundos.`,
  });
  if (!ok) return false;
  return hacer(app.nombre, "reiniciar", async () => { for (const p of piezas) await api(p.ruta, { metodo: "POST" }); }, piezas.map((p) => p.nombre));
}

export const abrirRegistros = (objetivo) => cambiar({ registros: objetivo });

// Los registros de todo lo que hace funcionar una app, juntos.
export function registrosDe(app) {
  if (app.contenedores.length) return { titulo: app.nombre, contenedores: app.contenedores };
  return app.unidades.length ? { titulo: app.nombre, unidad: app.unidades[0], usuario: true } : null;
}

export async function completarPendiente(id) {
  const cambiarlo = async (hecho) => {
    await api(`/api/pendientes/${id}`, { metodo: "PATCH", cuerpo: { hecho } });
    cargarEstado();
    cambiar({ pendientesVersion: Date.now() });
  };
  await cambiarlo(true);
  avisar("Hecho.", { accion: { texto: "Deshacer", funcion: () => cambiarlo(false).catch((e) => avisar(e.message, { tono: "critico" })) } });
}

// El botón de una de las acciones que propone un aviso.
export function BotonDeAccion({ accion }) {
  const [ocupado, lanzar] = useAccion();
  switch (accion.tipo) {
    case "registros":
      return html`<button type="button" class="boton" onClick=${() => abrirRegistros(accion)}>Registros</button>`;
    case "contenedor":
      return html`<button type="button" class="boton" onClick=${() => accionContenedor(accion.contenedor, accion.accion)}>${VERBOS[accion.accion].boton}</button>`;
    case "unidad":
      return html`<button type="button" class="boton" onClick=${() => accionUnidad(accion.unidad, accion.accion)}>${VERBOS[accion.accion].boton}</button>`;
    case "repo":
      return html`<${Enlace} class="boton" a=${rutaRepo(accion.repo)}>Ver cambios<//>`;
    case "app":
      return html`<${Enlace} class="boton" a=${rutaApp(accion.app)}>Detalles<//>`;
    case "ir":
      return html`<${Enlace} class="boton" a=${"/" + accion.vista}>${accion.etiqueta || "Ver"}<//>`;
    case "copiar":
      return html`<button type="button" class="boton" title=${accion.texto} onClick=${() => copiar(accion.texto)}>${accion.etiqueta || "Copiar"}</button>`;
    case "completar":
      return html`<${BotonAccion} ocupado=${ocupado} onClick=${() => lanzar("x", () => completarPendiente(accion.pendiente))}>Hecho<//>`;
    default:
      return null;
  }
}

// ------------------------------------------------------------------ registros
export function VisorRegistros() {
  const { registros: objetivo } = useEstado();
  if (!objetivo) return null;
  return html`<${Registros} key=${objetivo.contenedor || objetivo.unidad || objetivo.contenedores.join()} objetivo=${objetivo} alCerrar=${() => cambiar({ registros: null })} />`;
}

// Docker manda muchos errores por la salida normal, así que manda el texto y no el flujo.
const PARECE_ERROR = /\b(error|errors|fatal|panic|critical|crit|exception|traceback|warn|warning|fail|failed|fallo|unhealthy)\b|\b[45]\d\d (Internal|Bad|Service)/i;
const RITMO = 4000; // ms entre lecturas al seguir los registros en directo

// Con varios contenedores se piden todos y se mezclan por hora: así se ve qué pasó en cada uno a la vez.
async function leerRegistros(objetivo, cantidad) {
  if (objetivo.unidad) {
    const usuario = objetivo.usuario === false ? 0 : 1;
    return (await api(`/api/registros/unidad/${encodeURIComponent(objetivo.unidad)}?usuario=${usuario}&lineas=${cantidad}`)).lineas;
  }
  const nombres = objetivo.contenedores || [objetivo.contenedor];
  const partes = await Promise.all(nombres.map(async (nombre) => {
    const { lineas } = await api(`/api/registros/contenedor/${encodeURIComponent(nombre)}?lineas=${cantidad}`);
    return nombres.length > 1 ? lineas.map((l) => ({ ...l, de: nombre })) : lineas;
  }));
  if (nombres.length === 1) return partes[0];
  return partes.flat().sort((a, b) => (a.ts || 0) - (b.ts || 0)).slice(-cantidad);
}

function Registros({ objetivo, alCerrar }) {
  const [lineas, setLineas] = useState(null);
  const [error, setError] = useState(null);
  const [filtro, setFiltro] = useState("");
  const [cantidad, setCantidad] = useState(300);
  const [soloErrores, setSoloErrores] = useState(false);
  const [seguir, setSeguir] = useState(true);
  const cuerpo = useRef(null);
  const vigente = useRef(0);
  const nombre = objetivo.titulo || objetivo.contenedor || objetivo.unidad;

  const cargar = async (alFinal) => {
    const turno = ++vigente.current;
    try {
      const nuevas = await leerRegistros(objetivo, cantidad);
      if (turno !== vigente.current) return; // ya se ha pedido otra lectura
      const c = cuerpo.current;
      // Si se ha subido a leer algo, una lectura automática no mueve la vista.
      const abajo = alFinal || !c || c.scrollHeight - c.scrollTop - c.clientHeight < 40;
      setLineas(nuevas);
      setError(null);
      if (abajo) requestAnimationFrame(() => { if (cuerpo.current) cuerpo.current.scrollTop = cuerpo.current.scrollHeight; });
    } catch (e) {
      if (turno === vigente.current) setError(e.message);
    }
  };
  useEffect(() => {
    let vivo = true;
    let espera = null;
    const vuelta = async (primera) => {
      if (primera || !document.hidden) await cargar(primera);
      if (vivo && seguir) espera = setTimeout(vuelta, RITMO);
    };
    vuelta(true);
    return () => { vivo = false; clearTimeout(espera); };
  }, [seguir, cantidad]);

  const visibles = useMemo(() => {
    const f = filtro.trim().toLowerCase();
    return (lineas || []).filter((l) => (!soloErrores || PARECE_ERROR.test(l.texto) || (objetivo.unidad && l.flujo !== "salida")) && (!f || l.texto.toLowerCase().includes(f)));
  }, [lineas, filtro, soloErrores]);

  const guardar = () => {
    const texto = visibles.map((l) => `${l.ts ? new Date(l.ts * 1000).toISOString() + " " : ""}${l.de ? `[${l.de}] ` : ""}${l.texto}`).join("\n");
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(new Blob([texto + "\n"], { type: "text/plain" }));
    enlace.download = `${nombre}.log`;
    enlace.click();
    setTimeout(() => URL.revokeObjectURL(enlace.href), 1000);
  };
  const segundos = (ts) => `${hora(ts)}:${String(new Date(ts * 1000).getSeconds()).padStart(2, "0")}`;

  return html`<${Dialogo} titulo=${`Registros de ${nombre}`} clase="dialogo--registros" alCerrar=${alCerrar}>
    <div class="registros__barra">
      <input class="campo" type="search" placeholder="Filtrar" value=${filtro} onInput=${(e) => setFiltro(e.target.value)} aria-label="Filtrar líneas" autofocus />
      <select class="campo" value=${cantidad} onChange=${(e) => setCantidad(Number(e.target.value))} aria-label="Cuántas líneas">
        ${[100, 300, 1000, 2000].map((n) => html`<option value=${n}>Últimas ${n}</option>`)}
      </select>
      <button type="button" class="boton boton--alterna" aria-pressed=${soloErrores ? "true" : "false"} onClick=${() => setSoloErrores(!soloErrores)}>Solo errores</button>
      <button type="button" class="boton boton--alterna" aria-pressed=${seguir ? "true" : "false"} onClick=${() => setSeguir(!seguir)}>En directo</button>
      <button type="button" class="boton" disabled=${!visibles.length} onClick=${guardar}><${Icono} nombre="traer" />Guardar</button>
    </div>
    <div class="registros__cuerpo" ref=${cuerpo} tabindex="0" role="log" aria-live="off" aria-label=${`Registros de ${nombre}`}>
      ${error ? html`<p class="registros__vacio">${error}</p>`
        : !lineas ? html`<p class="registros__vacio">Leyendo los registros…</p>`
        : !visibles.length ? html`<p class="registros__vacio">${filtro || soloErrores ? "Ninguna línea coincide." : "No ha escrito nada todavía."}</p>`
        : visibles.map((l, i) => html`<div key=${i} class=${PARECE_ERROR.test(l.texto) ? "registros__fallo" : undefined}><time>${l.ts ? segundos(l.ts) : ""}</time><span>${l.de && html`<b>${l.de}</b> `}${l.texto}</span></div>`)}
    </div>
  <//>`;
}

// ----------------------------------------------------------------- diferencias
export function Diff({ texto }) {
  if (!texto) return html`<p class="nota">No hay diferencias de texto: puede ser un cambio de permisos o un fichero binario.</p>`;
  const lineas = texto.replace(/\n$/, "").split("\n");
  const clase = (l) => {
    if (l.startsWith("@@")) return "diff__trozo";
    if (/^(diff --git|index |--- |\+\+\+ |new file|deleted file|similarity|rename |old mode|new mode)/.test(l)) return "diff__cabeza";
    return l.startsWith("+") ? "diff__mas" : l.startsWith("-") ? "diff__menos" : undefined;
  };
  return html`<div class="diff" role="region" aria-label="Diferencias" tabindex="0"><div>${lineas.map((l, i) => html`<div key=${i} class=${clase(l)}>${l || " "}</div>`)}</div></div>`;
}
