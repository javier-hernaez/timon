// La página de una app: qué le pasa, cómo le ha ido, con qué funciona y lo que tienes apuntado de ella.
import { html, useEffect, useRef, useState } from "../preact.js";
import { api, appPorId, useEstado } from "../almacen.js";
import { Enlace, rutaRepo } from "../rutas.js";
import { abrirRegistros, piezasDe, registrosDe, reiniciarApp } from "../componentes/acciones.js";
import { ListaAvisos } from "../componentes/atencion.js";
import { ListaEventos, useBitacora } from "../componentes/bitacora.js";
import { BotonClaude } from "../componentes/claude.js";
import { BotonMenu, Cabecera, IconoApp, Situacion, Tiempo } from "../componentes/comun.js";
import { FilaComprobacion, FilaContenedor, FilaUnidad, textoSondeo } from "../componentes/filas.js";
import { EnlaceApp, estaEnInicio, fueraDeAlcance, ponerEnInicio } from "../componentes/indice.js";
import { Anotador, Apuntados } from "./pendientes.js";
import { frasePendiente } from "./codigo.js";
import { Perdida } from "./perdida.js";
import { FIJO, host, plural, porcentaje } from "../formato.js";

function Notas({ app }) {
  const [texto, setTexto] = useState(null);
  const [estado, setEstado] = useState("");
  const espera = useRef(null);
  const guardar = async (valor) => {
    try {
      await api(`/api/notas/${encodeURIComponent(app)}`, { metodo: "PUT", cuerpo: { texto: valor } });
      setEstado("Guardado");
    } catch (error) {
      setEstado(`No se ha guardado: ${error.message}`);
    }
  };
  useEffect(() => {
    api(`/api/notas/${encodeURIComponent(app)}`).then((d) => setTexto(d.texto || "")).catch((e) => { setTexto(""); setEstado(e.message); });
  }, [app]);
  const escribir = (valor) => {
    setTexto(valor);
    setEstado("Guardando…");
    clearTimeout(espera.current);
    espera.current = setTimeout(() => guardar(valor), 700);
  };
  return html`<div class="notas"><textarea class="campo" rows="5" value=${texto ?? ""} disabled=${texto === null} onInput=${(e) => escribir(e.target.value)} placeholder="Órdenes, ideas, dónde está cada cosa… Contraseñas no." aria-label="Notas"></textarea>
    <p class="nota" role="status">${estado}</p></div>`;
}

function Reciente({ app }) {
  const { eventos } = useBitacora({ app, limite: 12 });
  return html`<${ListaEventos} eventos=${eventos} vacio="Nada todavía." />`;
}

function Codigo({ app, repo, remoto }) {
  const ultimo = repo.recientes?.[0];
  return html`<div class="lista"><div class="fila fila--codigo">
    <div class="fila__texto">
      <p class="fila__nombre"><${Enlace} a=${rutaRepo(repo.nombre)} class="fila__enlace">${repo.nombre}<//> <span class="mono nota">${repo.rama || "sin rama"}</span></p>
      <p>${frasePendiente(repo, remoto)}</p>
      ${ultimo && html`<p class="nota">Último commit <${Tiempo} ts=${ultimo.ts} />: ${ultimo.asunto}</p>`}
      ${app.despliegue && html`<p class="nota">En marcha está <code>${app.despliegue.revision.slice(0, 7)}</code>${app.despliegue.pendientes ? `, le faltan ${plural(app.despliegue.pendientes, "commit")} de ${app.despliegue.rama}` : `, lo último de ${app.despliegue.rama}`}.</p>`}
    </div>
    <div class="fila__acciones">${remoto && html`<a class="boton" href=${remoto.url} target="_blank" rel="noopener">GitHub</a>`}<${Enlace} class="boton" a=${rutaRepo(repo.nombre)}>Ver cambios<//></div>
  </div></div>`;
}

export function App({ id }) {
  const { datos } = useEstado();
  const app = appPorId(id);
  if (!app) return html`<${Perdida} titulo="Esa app no está" texto="Puede que se haya quitado o que ahora se llame de otra manera." a="/apps" enlace="Ver todas las apps" />`;
  const avisos = datos.atencion.filter((a) => a.app === app.id && a.categoria !== "pendiente"); // lo apuntado ya está al lado
  const comprobaciones = datos.comprobaciones.filter((c) => c.app === (app.centinela || app.id));
  const contenedores = datos.contenedores.filter((c) => app.contenedores.includes(c.nombre));
  const unidades = datos.unidades.filter((u) => app.unidades.includes(u.nombre));
  const repo = datos.repos.find((r) => r.nombre === app.repo);
  const remoto = datos.github?.repos?.find((r) => r.slug === repo?.github);
  const lejos = fueraDeAlcance(app);
  const estado = app.estado === "cerrada" ? html`<${Situacion} nivel="aviso">${app.problema === "cerrada" ? "Cerrada" : "Congelada"} en <${Enlace} a="/seguridad">Seguridad<//><//>`
    : app.problema ? html`<${Situacion} nivel="critico">${app.problema[0].toUpperCase() + app.problema.slice(1)}<//>`
    : app.estado === "sin_vigilar" ? "No se vigila" : app.estado === "aviso" ? html`<${Situacion} nivel="aviso">Funciona, con avisos<//>` : "Funciona";
  const direcciones = [app.url, app.local].filter(Boolean);
  const opciones = () => [
    Boolean(registrosDe(app)) && { texto: "Registros", icono: "registros", hacer: () => abrirRegistros(registrosDe(app)) },
    piezasDe(app).length > 0 && { texto: "Reiniciar", icono: "reiniciar", hacer: () => reiniciarApp(app) },
    app.se_abre && (estaEnInicio(app) ? { texto: "Quitar del inicio", icono: "quitar", hacer: () => ponerEnInicio(app, false) } : { texto: "Poner en el inicio", icono: "añadir", hacer: () => ponerEnInicio(app, true) }),
  ];

  return html`<div class="pagina">
    <${Cabecera} titulo=${app.nombre} icono=${html`<${IconoApp} app=${app} tam="g" />`} acciones=${html`
      ${app.se_abre && !lejos && html`<${EnlaceApp} app=${app} class="boton boton--principal">Abrir<//>`}
      <${BotonClaude} app=${app} />
      <${BotonMenu} etiqueta=${`Opciones de ${app.nombre}`} opciones=${opciones} />`}>
      ${app.descripcion && html`<p>${app.descripcion}</p>`}
      <p>${estado}${app.disponibilidad != null ? html`<span class="nota">, ${porcentaje(app.disponibilidad, app.disponibilidad === 100 ? 0 : 2)} del tiempo en 7${FIJO}días</span>` : null}</p>
    <//>
    <div class="dos">
      <div>
        ${avisos.length > 0 && html`<section><h2>Pide atención</h2><${ListaAvisos} avisos=${avisos} sinIcono /></section>`}
        ${comprobaciones.length > 0 && html`<section><h2>Últimas 24 horas</h2><ul class="lista">${comprobaciones.map((c) => html`<${FilaComprobacion} key=${c.clave} comprobacion=${c} />`)}</ul></section>`}
        ${(direcciones.length > 0 || app.enlaces.length > 0) && html`<section><h2>Direcciones</h2><dl class="datos">
          ${app.url && html`<dt>Pública</dt><dd><a href=${app.url} target="_blank" rel="noopener">${host(app.url)}</a></dd>`}
          ${app.local && html`<dt>En el servidor</dt><dd>${app.local.replace(/^https?:\/\//, "")}${lejos ? html` <span class="nota">(desde aquí no se puede abrir)</span>` : ""}</dd>`}
          ${app.publico && ["ipv4", "ipv6"].map((f) => { const s = textoSondeo(app.publico[f]); return html`<dt key=${f}>Por ${f === "ipv4" ? "IPv4" : "IPv6"}</dt><dd><${Situacion} nivel=${s.nivel}>${s.texto}<//></dd>`; })}
          ${app.enlaces.map((e) => html`<dt key=${e.url}>${e.nombre}</dt><dd><a href=${e.url} target="_blank" rel="noopener">${host(e.url)}</a></dd>`)}
        </dl></section>`}
        ${contenedores.length > 0 && html`<section><h2>Contenedores</h2><ul class="lista">${contenedores.map((c) => html`<${FilaContenedor} key=${c.nombre} contenedor=${c} />`)}</ul></section>`}
        ${unidades.length > 0 && html`<section><h2>Servicios</h2><ul class="lista">${unidades.map((u) => html`<${FilaUnidad} key=${u.nombre} unidad=${u} />`)}</ul></section>`}
        ${repo && html`<section><h2>Código</h2><${Codigo} app=${app} repo=${repo} remoto=${remoto} /></section>`}
      </div>
      <div>
        <section><h2>Pendientes</h2><${Anotador} app=${app.id} /><${Apuntados} app=${app.id} /></section>
        <section><h2>Notas</h2><${Notas} key=${app.id} app=${app.id} /></section>
        <section><h2>Bitácora</h2><${Reciente} app=${app.id} /></section>
      </div>
    </div>
  </div>`;
}
