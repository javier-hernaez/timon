// Apps: todas, también las que no se abren (servicios, copias, proyectos), con cómo les ha ido el último día.
import { html, useMemo } from "../preact.js";
import { useEstado } from "../almacen.js";
import { Enlace, rutaApp } from "../rutas.js";
import { BotonMenu, Cabecera, IconoApp, Situacion, Vacio } from "../componentes/comun.js";
import { BarrasDia } from "../componentes/graficas.js";
import { EnlaceApp, fueraDeAlcance, opcionesDeApp } from "../componentes/indice.js";
import { FIJO, listaY, plural, porcentaje } from "../formato.js";

function Como({ app }) {
  const { datos } = useEstado();
  if (app.problema) return html`<${Situacion} nivel=${app.estado === "cerrada" ? "aviso" : "critico"}>${app.problema[0].toUpperCase() + app.problema.slice(1)}<//>`;
  if (app.estado === "sin_vigilar") return html`<span class="nota">${app.repo ? "Solo código" : "Sin vigilar"}</span>`;
  const aviso = datos.atencion.find((a) => a.app === app.id && a.categoria === "caida");
  if (aviso) return html`<${Situacion} nivel="aviso">${aviso.titulo.replace(`${app.nombre}: `, "").replace(/^./, (l) => l.toUpperCase())}<//>`;
  return html`<span class="nota">${app.disponibilidad != null ? `${porcentaje(app.disponibilidad, app.disponibilidad === 100 ? 0 : 2)} en 7${FIJO}días` : "Funciona"}</span>`;
}

function Fila({ app }) {
  return html`<li class="fila fila--app">
    <${IconoApp} app=${app} tam="m" />
    <div class="fila__texto"><p class="fila__nombre"><${Enlace} a=${rutaApp(app.id)} class="fila__enlace">${app.nombre}<//></p>${app.descripcion && html`<p class="nota">${app.descripcion}</p>`}</div>
    <div class="fila__estado"><${Como} app=${app} /></div>
    <div class="fila__dia"><${BarrasDia} barras=${app.barras} /></div>
    <div class="fila__acciones">
      ${app.se_abre && !fueraDeAlcance(app) && html`<${EnlaceApp} app=${app} class="boton" aria-label=${`Abrir ${app.nombre}`}>Abrir<//>`}
      <${BotonMenu} etiqueta=${`Opciones de ${app.nombre}`} opciones=${() => opcionesDeApp(app)} />
    </div>
  </li>`;
}

export function Apps() {
  const { datos } = useEstado();
  const grupos = useMemo(() => [...new Set(datos.apps.map((a) => a.grupo))].map((grupo) => [grupo, datos.apps.filter((a) => a.grupo === grupo)]), [datos.apps]);
  const [mal, cerradas] = [datos.apps.filter((a) => a.problema && a.estado !== "cerrada"), datos.apps.filter((a) => a.estado === "cerrada")];
  return html`<div class="pagina">
    <${Cabecera} titulo="Apps">${plural(datos.apps.length, "app", "apps")}. ${mal.length ? `${mal.length === 1 ? "Falla" : "Fallan"} ${listaY(mal.map((a) => a.nombre))}.` : cerradas.length ? "Las demás que se vigilan funcionan." : "Todas las que se vigilan funcionan."}${cerradas.length ? html` Cerradas en <${Enlace} a="/seguridad">Seguridad<//>: ${listaY(cerradas.map((a) => a.nombre))}.` : ""} Las barras son las últimas 24 horas.<//>
    ${!datos.apps.length && html`<${Vacio} titulo="Todavía no hay apps.">Timón las encuentra solo en Docker y en Centinela, o las lees de <code>~/.config/timon/timon.toml</code>.<//>`}
    ${grupos.map(([grupo, apps]) => html`<section key=${grupo}><h2>${grupo}</h2><ul class="lista">${apps.map((app) => html`<${Fila} key=${app.id} app=${app} />`)}</ul></section>`)}
  </div>`;
}
