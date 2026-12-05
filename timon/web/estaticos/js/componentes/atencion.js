// «Lo que te toca»: avisos importantes arriba, los menores plegados.
import { html, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, cargarEstado, estado } from "../almacen.js";
import { BotonDeAccion } from "./acciones.js";
import { BotonClaude, pedirAClaude } from "./claude.js";
import { Dialogo, Menu, Monograma, OpcionMenu, Tiempo, Vacio, appPorId } from "./comun.js";
import { plural } from "../formato.js";

const FILTROS = [
  { id: "todo", texto: "Todo", prueba: () => true },
  { id: "caida", texto: "Caídas", prueba: (a) => a.categoria === "caida" },
  { id: "codigo", texto: "Código", prueba: (a) => a.categoria === "codigo" || a.categoria === "despliegue" },
  { id: "github", texto: "GitHub", prueba: (a) => a.categoria === "github" },
  { id: "resto", texto: "Servidor y más", prueba: (a) => !["caida", "codigo", "despliegue", "github"].includes(a.categoria) },
];

export async function silenciar(aviso, hasta) {
  try {
    await api("/api/silencios", { metodo: "POST", cuerpo: { id: aviso.id, hasta } });
    const textos = { hora: "durante una hora", manana: "hasta mañana", semana: "una semana", cambio: "hasta que cambie" };
    avisar(`Silenciado ${textos[hasta]}.`, {
      accion: { texto: "Deshacer", funcion: async () => { await api(`/api/silencios/${encodeURIComponent(aviso.id)}`, { metodo: "DELETE" }); cargarEstado(); } },
    });
    cargarEstado();
  } catch (error) {
    avisar(error.message, { tono: "critico" });
  }
}

function MenuSilencio({ aviso }) {
  return html`<${Menu} etiqueta="Silenciar este aviso" icono="silenciar">
    <div class="menu__titulo">Silenciar</div>
    <${OpcionMenu} icono="reloj" onClick=${() => silenciar(aviso, "hora")}>Durante una hora<//>
    <${OpcionMenu} icono="calendario" onClick=${() => silenciar(aviso, "manana")}>Hasta mañana<//>
    <${OpcionMenu} icono="calendario" onClick=${() => silenciar(aviso, "semana")}>Una semana<//>
    <${OpcionMenu} icono="silenciar" onClick=${() => silenciar(aviso, "cambio")}>Hasta que cambie<//>
    ${aviso.categoria !== "pendiente" && html`<${OpcionMenu} icono="pendientes" onClick=${() => convertir(aviso)}>Convertir en pendiente<//>`}
    ${estado.claude?.disponible && html`<${OpcionMenu} icono="claude" onClick=${() => pedirAClaude({ aviso: aviso.id, titulo: aviso.titulo, app: aviso.app })}>Pedir a Claude<//>`}
  <//>`;
}

async function convertir(aviso) {
  try {
    await api("/api/pendientes", { metodo: "POST", cuerpo: { titulo: aviso.titulo, notas: aviso.detalle || "", app: aviso.app, origen: `aviso:${aviso.id}` } });
    avisar("Añadido a pendientes.");
    cargarEstado();
  } catch (error) {
    avisar(error.message, { tono: "critico" });
  }
}

function Enlace({ aviso }) {
  if (!aviso.enlace) return null;
  const texto = aviso.enlace.includes("github.com") ? "Abrir en GitHub" : aviso.enlace.includes("centinela") ? "Abrir Centinela" : "Abrir";
  return html`<a class="boton boton--pequeno" href=${aviso.enlace} target="_blank" rel="noopener"><${Icono} nombre="externo" />${texto}</a>`;
}

export function Aviso({ aviso }) {
  const app = appPorId(aviso.app);
  return html`<li class=${`aviso aviso--${aviso.nivel}`}>
    <span class="aviso__app" title=${app?.nombre}><${Monograma} app=${app} tamano="s" /></span>
    <p class="aviso__titulo">${aviso.titulo}</p>
    <span class="aviso__tiempo">${aviso.desde && html`<${Tiempo} ts=${aviso.desde} />`}</span>
    ${aviso.detalle && html`<p class="aviso__detalle">${aviso.detalle}</p>`}
    <div class="aviso__acciones">
      ${aviso.acciones.map((accion, i) => html`<${BotonDeAccion} key=${i} accion=${accion} />`)}
      <${Enlace} aviso=${aviso} />
      ${aviso.categoria !== "pendiente" && html`<${BotonClaude} aviso=${aviso} plano=${true} />`}
      <${MenuSilencio} aviso=${aviso} />
    </div>
  </li>`;
}

function Menor({ aviso }) {
  const [abierto, setAbierto] = useState(false);
  const app = appPorId(aviso.app);
  return html`<div class="menor">
    <${Monograma} app=${app} tamano="s" />
    <div class="menor__titulo"><button type="button" aria-expanded=${abierto ? "true" : "false"} onClick=${() => setAbierto(!abierto)}>${aviso.titulo}</button></div>
    <div class="menor__lado">
      ${aviso.acciones.slice(0, 1).map((accion, i) => html`<${BotonDeAccion} key=${i} accion=${accion} />`)}
      ${aviso.enlace && html`<a class="boton boton--plano boton--pequeno boton--icono" href=${aviso.enlace} target="_blank" rel="noopener" aria-label="Abrir enlace"><${Icono} nombre="externo" /></a>`}
      <${MenuSilencio} aviso=${aviso} />
    </div>
    ${abierto && aviso.detalle && html`<p class="menor__detalle">${aviso.detalle}</p>`}
  </div>`;
}

export function ListaAtencion({ avisos, conFiltros = true, vacio }) {
  const [filtro, setFiltro] = useState("todo");
  const [menoresAbiertos, setMenoresAbiertos] = useState(false);
  const prueba = FILTROS.find((f) => f.id === filtro).prueba;
  const filtrados = avisos.filter(prueba);
  const importantes = filtrados.filter((a) => a.nivel !== "info");
  const menores = filtrados.filter((a) => a.nivel === "info");
  const silenciados = estado.datos?.silenciados?.length || 0;

  return html`<div class="pila">
    ${conFiltros && avisos.length > 3 && html`<div class="filtros" role="group" aria-label="Filtrar avisos">
      ${FILTROS.map((f) => {
        const n = avisos.filter(f.prueba).length;
        if (f.id !== "todo" && !n) return null;
        return html`<button type="button" class="filtro" aria-pressed=${filtro === f.id ? "true" : "false"} onClick=${() => setFiltro(f.id)}>${f.texto} <b>${n}</b></button>`;
      })}
    </div>`}
    <div class="hoja">
      ${!filtrados.length && (vacio || html`<${Vacio} titulo="Nada por aquí.">No hay nada de este tipo pendiente.<//>`)}
      ${importantes.length > 0 && html`<ul class="avisos">${importantes.map((a) => html`<${Aviso} key=${a.id} aviso=${a} />`)}</ul>`}
      ${menores.length > 0 && html`<div class=${importantes.length ? "menores" : ""}>
        <button type="button" class="menores__boton" aria-expanded=${menoresAbiertos || !importantes.length ? "true" : "false"}
          onClick=${() => setMenoresAbiertos(!menoresAbiertos)}>
          <${Icono} nombre="derecha" />
          ${importantes.length ? `Para cuando tengas un rato: ${plural(menores.length, "cosa", "cosas")}` : `${plural(menores.length, "cosa menor", "cosas menores")}`}
        </button>
        ${(menoresAbiertos || !importantes.length) && menores.map((a) => html`<${Menor} key=${a.id} aviso=${a} />`)}
      </div>`}
    </div>
    ${silenciados > 0 && html`<p class="seccion__nota">${plural(silenciados, "aviso silenciado", "avisos silenciados")}. <button type="button" class="enlace-boton" onClick=${() => mostrarSilenciados()}>Ver</button></p>`}
  </div>`;
}

function mostrarSilenciados() {
  cambiar({ verSilenciados: true });
}

export function DialogoSilenciados() {
  const lista = estado.datos?.silenciados || [];
  if (!estado.verSilenciados) return null;
  const cerrar = () => cambiar({ verSilenciados: false });
  const quitar = async (aviso) => {
    await api(`/api/silencios/${encodeURIComponent(aviso.id)}`, { metodo: "DELETE" });
    await cargarEstado();
  };
  return html`<${Dialogo} alCerrar=${cerrar} etiqueta="Avisos silenciados">
    <h2 class="dialogo__titulo">Avisos silenciados</h2>
    ${!lista.length && html`<p class="dialogo__texto">No hay ninguno.</p>`}
    <ul class="pila">
      ${lista.map((a) => html`<li key=${a.id} class="separado">
        <span>${a.titulo}<br /><small class="texto-2">${a.silenciado_hasta ? "Hasta " + new Date(a.silenciado_hasta * 1000).toLocaleString("es-ES", { weekday: "long", hour: "2-digit", minute: "2-digit" }) : "Hasta que cambie"}</small></span>
        <button type="button" class="boton boton--pequeno" onClick=${() => quitar(a)}>Volver a mostrar</button>
      </li>`)}
    </ul>
    <div class="dialogo__botones"><button type="button" class="boton" onClick=${cerrar}>Cerrar</button></div>
  <//>`;
}
