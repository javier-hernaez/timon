// Acciones sobre contenedores, servicios y repos, con su confirmación; y el visor de registros.
import { html, useEffect, useMemo, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, cargarEstado, conParametro, estado, ir, useEstado } from "../almacen.js";
import { BotonAccion, Dialogo, confirmar, copiar, useAccion } from "./comun.js";
import { hora } from "../formato.js";

const VERBOS = {
  reiniciar: { boton: "Reiniciar", hecho: "reiniciado", gerundio: "Reiniciando" },
  arrancar: { boton: "Arrancar", hecho: "arrancado", gerundio: "Arrancando" },
  parar: { boton: "Parar", hecho: "parado", gerundio: "Parando" },
  eliminar: { boton: "Eliminar", hecho: "eliminado", gerundio: "Eliminando" },
};

export async function accionContenedor(nombre, accion) {
  const verbo = VERBOS[accion];
  const textos = {
    reiniciar: "Se para y vuelve a arrancar. La app no responderá durante unos segundos.",
    arrancar: "Arranca el contenedor con la configuración que ya tenía.",
    parar: "La app dejará de funcionar hasta que lo vuelvas a arrancar.",
    eliminar: "Se borra el contenedor parado. Sus volúmenes y su imagen se quedan.",
  };
  const ok = await confirmar({
    titulo: `${verbo.boton} ${nombre}`,
    texto: textos[accion],
    boton: verbo.boton,
    peligro: accion === "parar" || accion === "eliminar",
  });
  if (!ok) return false;
  const id = avisar(`${verbo.gerundio} ${nombre}…`, { duracion: 0 });
  try {
    await api(`/api/contenedores/${encodeURIComponent(nombre)}/${accion}`, { metodo: "POST" });
    avisar(`${nombre}: ${verbo.hecho}.`);
    cargarEstado();
    return true;
  } catch (error) {
    avisar(error.message, { tono: "critico", duracion: 8000 });
    return false;
  } finally {
    cambiar({ tostadas: estado.tostadas.filter((t) => t.id !== id) });
  }
}

export async function accionUnidad(nombre, accion) {
  const verbo = VERBOS[accion];
  const delicado = estado.datos?.avisos_unidades?.[nombre]
    || (/^timon\./.test(nombre) ? "Es el propio Timón: la página se reconectará sola en unos segundos." : null);
  const ok = await confirmar({
    titulo: `${verbo.boton} ${nombre}`,
    texto: accion === "parar" ? "El servicio dejará de funcionar hasta que lo arranques." : "systemd lo reinicia en segundo plano.",
    alerta: delicado,
    boton: verbo.boton,
    peligro: accion === "parar" || Boolean(delicado),
  });
  if (!ok) return false;
  try {
    await api(`/api/unidades/${encodeURIComponent(nombre)}/${accion}`, { metodo: "POST" });
    avisar(`${nombre}: ${verbo.hecho}.`);
    setTimeout(cargarEstado, 1500);
    return true;
  } catch (error) {
    avisar(error.message, { tono: "critico", duracion: 8000 });
    return false;
  }
}

export function abrirRegistros(objetivo) {
  cambiar({ registros: objetivo });
}

export async function completarPendiente(id) {
  try {
    await api(`/api/pendientes/${id}`, { metodo: "PATCH", cuerpo: { hecho: true } });
    avisar("Pendiente hecho.", {
      accion: { texto: "Deshacer", funcion: async () => { await api(`/api/pendientes/${id}`, { metodo: "PATCH", cuerpo: { hecho: false } }); cargarEstado(); cambiar({ pendientesVersion: Date.now() }); } },
    });
    cargarEstado();
    cambiar({ pendientesVersion: Date.now() });
  } catch (error) {
    avisar(error.message, { tono: "critico" });
  }
}

// Botón para una acción de un aviso de «lo que te toca».
export function BotonDeAccion({ accion }) {
  const [ocupado, lanzar] = useAccion();
  switch (accion.tipo) {
    case "registros":
      return html`<button type="button" class="boton boton--pequeno" onClick=${() => abrirRegistros(accion)}>
        <${Icono} nombre="registros" />Registros</button>`;
    case "contenedor":
      return html`<${BotonAccion} clase="boton--pequeno" icono=${accion.accion === "arrancar" ? "arrancar" : "reiniciar"} ocupado=${ocupado}
        onClick=${() => lanzar("x", () => accionContenedor(accion.contenedor, accion.accion))}>${VERBOS[accion.accion].boton}<//>`;
    case "unidad":
      return html`<${BotonAccion} clase="boton--pequeno" icono=${accion.accion === "arrancar" ? "arrancar" : "reiniciar"} ocupado=${ocupado}
        onClick=${() => lanzar("x", () => accionUnidad(accion.unidad, accion.accion))}>${VERBOS[accion.accion].boton}<//>`;
    case "repo":
      return html`<a class="boton boton--pequeno" href=${conParametro("repo", accion.repo)}
        onClick=${(e) => { e.preventDefault(); ir(conParametro("repo", accion.repo)); }}><${Icono} nombre="codigo" />Ver cambios</a>`;
    case "app":
      return html`<a class="boton boton--pequeno" href=${conParametro("app", accion.app)}
        onClick=${(e) => { e.preventDefault(); ir(conParametro("app", accion.app)); }}>Detalles</a>`;
    case "ir":
      return html`<a class="boton boton--pequeno" href=${"/" + accion.vista}
        onClick=${(e) => { e.preventDefault(); ir("/" + accion.vista); }}>${accion.etiqueta || "Ver"}</a>`;
    case "copiar":
      return html`<button type="button" class="boton boton--pequeno" onClick=${() => copiar(accion.texto)} title=${accion.texto}>
        <${Icono} nombre="copiar" />${accion.etiqueta || "Copiar"}</button>`;
    case "completar":
      return html`<${BotonAccion} clase="boton--pequeno" icono="check" ocupado=${ocupado}
        onClick=${() => lanzar("x", () => completarPendiente(accion.pendiente))}>Hecho<//>`;
    default:
      return null;
  }
}

// ------------------------------------------------------------ registros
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
  const [cargando, setCargando] = useState(false);
  const [soloErrores, setSoloErrores] = useState(false);
  const [seguir, setSeguir] = useState(false);
  const cuerpo = useRef(null);
  const vigente = useRef(0);
  const nombre = objetivo.titulo || objetivo.contenedor || objetivo.unidad;

  const cargar = async ({ callado = false } = {}) => {
    const turno = ++vigente.current;
    if (!callado) setCargando(true);
    try {
      const nuevas = await leerRegistros(objetivo, cantidad);
      if (turno !== vigente.current) return; // ya se ha pedido otra lectura
      const c = cuerpo.current;
      // Si se ha subido a leer algo, una lectura automática no mueve la vista.
      const alFinal = !callado || !c || c.scrollHeight - c.scrollTop - c.clientHeight < 40;
      setLineas(nuevas);
      setError(null);
      if (alFinal) requestAnimationFrame(() => { if (cuerpo.current) cuerpo.current.scrollTop = cuerpo.current.scrollHeight; });
    } catch (e) {
      if (turno === vigente.current) setError(e.message);
    } finally {
      if (turno === vigente.current) setCargando(false);
    }
  };
  useEffect(() => { cargar(); }, [cantidad]);
  useEffect(() => {
    if (!seguir) return;
    let vivo = true;
    let espera = null;
    const vuelta = async () => {
      if (!document.hidden) await cargar({ callado: true });
      if (vivo) espera = setTimeout(vuelta, RITMO);
    };
    vuelta();
    return () => { vivo = false; clearTimeout(espera); };
  }, [seguir, cantidad]);

  const visibles = useMemo(() => {
    if (!lineas) return [];
    const f = filtro.trim().toLowerCase();
    return lineas.filter((l) => (!soloErrores || PARECE_ERROR.test(l.texto) || (objetivo.unidad && l.flujo !== "salida")) && (!f || l.texto.toLowerCase().includes(f)));
  }, [lineas, filtro, soloErrores]);

  const guardar = () => {
    const texto = visibles.map((l) => `${l.ts ? new Date(l.ts * 1000).toISOString() + " " : ""}${l.de ? `[${l.de}] ` : ""}${l.texto}`).join("\n");
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(new Blob([texto + "\n"], { type: "text/plain" }));
    enlace.download = `${nombre}.log`;
    enlace.click();
    setTimeout(() => URL.revokeObjectURL(enlace.href), 1000);
  };

  return html`<${Dialogo} ancho alCerrar=${alCerrar} etiqueta=${`Registros de ${nombre}`}>
    <div class="registros__barra">
      <h2 class="registros__titulo">Registros de ${nombre}</h2>
      <input class="entrada" type="search" placeholder="Filtrar" value=${filtro} onInput=${(e) => setFiltro(e.target.value)} aria-label="Filtrar líneas" />
      <select class="selector" value=${cantidad} onChange=${(e) => setCantidad(Number(e.target.value))} aria-label="Cuántas líneas">
        ${[100, 300, 1000, 2000].map((n) => html`<option value=${n}>Últimas ${n}</option>`)}
      </select>
      <button type="button" class="filtro" aria-pressed=${soloErrores ? "true" : "false"} onClick=${() => setSoloErrores(!soloErrores)}
        title="Solo las líneas que hablan de errores, avisos o excepciones">Errores</button>
      <button type="button" class="filtro" aria-pressed=${seguir ? "true" : "false"} onClick=${() => setSeguir(!seguir)}
        title="Vuelve a leer cada pocos segundos">Seguir</button>
      ${!seguir && html`<${BotonAccion} icono="actualizar" ocupado=${cargando} onClick=${() => cargar()}>Actualizar<//>`}
      <button type="button" class="boton" disabled=${!visibles.length} onClick=${guardar} title="Guarda en un fichero lo que se ve">Guardar</button>
      <button type="button" class="boton boton--plano boton--icono" onClick=${alCerrar} aria-label="Cerrar"><${Icono} nombre="cerrar" /></button>
    </div>
    <div class="registros__cuerpo" ref=${cuerpo} tabindex="0">
      ${error && html`<div class="registros__vacio">${error}</div>`}
      ${!error && lineas && !visibles.length && html`<div class="registros__vacio">${filtro || soloErrores ? "Ninguna línea coincide." : "No hay registros."}</div>`}
      ${!lineas && !error && html`<div class="registros__vacio">Cargando…</div>`}
      ${visibles.map((l, i) => html`<div key=${i} class=${`registros__linea ${l.flujo !== "salida" ? "registros__linea--" + l.flujo : ""}`}>
        <time>${l.ts ? hora(l.ts) + ":" + String(new Date(l.ts * 1000).getSeconds()).padStart(2, "0") : ""}</time><span>${l.de && html`<b class="registros__de">${l.de}</b> `}${l.texto}</span>
      </div>`)}
    </div>
  <//>`;
}

// ----------------------------------------------------------------- diff
export function Diff({ texto }) {
  if (!texto) return html`<p class="texto-2">Sin diferencias de texto (puede ser un cambio de permisos o un binario).</p>`;
  const lineas = texto.split("\n");
  if (lineas[lineas.length - 1] === "") lineas.pop();
  return html`<div class="diff" role="region" aria-label="Diferencias" tabindex="0">
    ${lineas.map((l, i) => {
      let clase = "";
      if (l.startsWith("@@")) clase = "d-trozo";
      else if (/^(diff --git|index |--- |\+\+\+ |new file|deleted file|similarity|rename |old mode|new mode)/.test(l)) clase = "d-cabeza";
      else if (l.startsWith("+")) clase = "d-mas";
      else if (l.startsWith("-")) clase = "d-menos";
      return html`<div key=${i} class=${clase}>${l || " "}</div>`;
    })}
  </div>`;
}
