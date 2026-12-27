// Los avisos que Timón saca solo: qué pasa, de qué app y qué se puede hacer.
import { html } from "../preact.js";
import { api, appPorId, avisar, cambiar, cargarEstado, estado, useEstado } from "../almacen.js";
import { BotonDeAccion } from "./acciones.js";
import { pedirAClaude } from "./claude.js";
import { BotonMenu, Dialogo, IconoApp, Senal, Tiempo } from "./comun.js";

export const importantes = (avisos) => avisos.filter((a) => a.nivel !== "info");

const PLAZOS = [["hora", "una hora"], ["manana", "hasta mañana"], ["semana", "una semana"], ["cambio", "hasta que cambie"]];

async function silenciar(aviso, hasta, hecho) {
  try {
    await api("/api/silencios", { metodo: "POST", cuerpo: { id: aviso.id, hasta } });
    avisar(hecho, { accion: { texto: "Deshacer", funcion: () => quitarSilencio(aviso) } });
    cargarEstado();
  } catch (error) {
    avisar(error.message, { tono: "critico" });
  }
}

async function quitarSilencio(aviso) {
  await api(`/api/silencios/${encodeURIComponent(aviso.id)}`, { metodo: "DELETE" }).catch((e) => avisar(e.message, { tono: "critico" }));
  cargarEstado();
}

async function apuntar(aviso) {
  try {
    await api("/api/pendientes", { metodo: "POST", cuerpo: { titulo: aviso.titulo, notas: aviso.detalle || "", app: aviso.app, origen: `aviso:${aviso.id}` } });
    avisar("Apuntado en tus pendientes.");
    cambiar({ pendientesVersion: Date.now() });
    cargarEstado();
  } catch (error) {
    avisar(error.message, { tono: "critico" });
  }
}

const opcionesDe = (aviso) => [
  estado.claude?.disponible && aviso.categoria !== "pendiente" && { texto: "Pedir a Claude", icono: "claude", hacer: () => pedirAClaude({ aviso: aviso.id, titulo: aviso.titulo, app: aviso.app }) },
  aviso.categoria !== "pendiente" && { texto: "Apuntar como pendiente", icono: "pendientes", hacer: () => apuntar(aviso) },
  null,
  ...PLAZOS.map(([hasta, texto]) => ({ texto: `Silenciar ${texto}`, icono: hasta === "cambio" ? "silenciar" : "reloj", hacer: () => silenciar(aviso, hasta, `Silenciado ${texto}.`) })),
];

// Lo que ya ha pasado no se arregla: basta con que lo haya visto. Si vuelve a pasar, avisa otra vez.
function BotonVisto({ aviso }) {
  return html`<button type="button" class="boton" onClick=${() => silenciar(aviso, "cambio", "Visto. Si vuelve a pasar, avisará otra vez.")}>Visto</button>`;
}

function Externo({ url }) {
  const texto = url.includes("github.com") ? "Ver en GitHub" : "Abrir";
  return html`<a class="boton" href=${url} target="_blank" rel="noopener">${texto}</a>`;
}

const ICONO_CATEGORIA = { seguridad: "escudo", servidor: "servidor", copias: "copia", github: "codigo", codigo: "codigo", despliegue: "contenedor", docker: "contenedor", pendiente: "pendientes", timon: "ajustes", caida: "servidor" };

const sinNombre = (titulo, app) => {
  const nombre = [app?.nombre, app?.repo].find((n) => n && titulo.startsWith(`${n}: `));
  return nombre ? titulo.slice(nombre.length + 2).replace(/^./, (l) => l.toUpperCase()) : titulo;
};

// `breve`: en Inicio solo cabe una acción; el resto está en la página de pendientes.
export function Aviso({ aviso, breve = false, sinIcono = false }) {
  const app = appPorId(aviso.app);
  const titulo = sinIcono ? sinNombre(aviso.titulo, app) : aviso.titulo; // en la página de la app sobra decir cuál es
  const botones = [
    ...aviso.acciones.map((accion, i) => (accion.tipo === "visto" ? html`<${BotonVisto} key=${i} aviso=${aviso} />` : html`<${BotonDeAccion} key=${i} accion=${accion} />`)),
    aviso.enlace && html`<${Externo} key="enlace" url=${aviso.enlace} />`,
  ].filter(Boolean);
  return html`<li class=${`aviso aviso--${aviso.nivel} ${sinIcono ? "aviso--solo" : ""}`}>
    ${!sinIcono && html`<span class="aviso__de" title=${app?.nombre}><${IconoApp} app=${app} tam="s" otro=${ICONO_CATEGORIA[aviso.categoria]} /></span>`}
    <div class="aviso__texto">
      <p class="aviso__titulo">${aviso.nivel === "critico" && html`<${Senal} nivel="critico" />`}<span>${titulo}</span></p>
      ${(aviso.detalle || (!breve && aviso.desde)) && html`<p class="aviso__detalle">${aviso.detalle}${!breve && aviso.desde && !/\bhace\b/.test(aviso.detalle || "") ? html` Desde <${Tiempo} ts=${aviso.desde} />.` : null}</p>`}
    </div>
    ${botones.length > 0 && html`<div class="aviso__acciones">${breve ? botones[0] : botones}</div>`}
    <${BotonMenu} clase="aviso__mas" etiqueta=${`Más opciones: ${aviso.titulo}`} opciones=${() => opcionesDe(aviso)} />
  </li>`;
}

export function ListaAvisos({ avisos, breve, sinIcono }) {
  return html`<ul class="avisos">${avisos.map((a) => html`<${Aviso} key=${a.id} aviso=${a} breve=${breve} sinIcono=${sinIcono} />`)}</ul>`;
}

export function Silenciados() {
  const { verSilenciados, datos } = useEstado();
  if (!verSilenciados) return null;
  const lista = datos?.silenciados || [];
  const hasta = (a) => a.silenciado_hasta
    ? `Hasta el ${new Date(a.silenciado_hasta * 1000).toLocaleString("es-ES", { weekday: "long", hour: "2-digit", minute: "2-digit" })}` : "Hasta que cambie";
  return html`<${Dialogo} titulo="Avisos silenciados" alCerrar=${() => cambiar({ verSilenciados: false })}>
    ${lista.length ? html`<ul class="lista">${lista.map((a) => html`<li key=${a.id} class="fila">
      <div class="fila__texto"><p>${a.titulo}</p><p class="nota">${hasta(a)}</p></div>
      <button type="button" class="boton" onClick=${() => quitarSilencio(a)}>Volver a avisar</button></li>`)}</ul>`
      : html`<p class="nota">No hay ninguno.</p>`}
  <//>`;
}
