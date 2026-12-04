// Servicios: comprobaciones de Centinela, contenedores, systemd, tareas programadas, accesos y puertos.
import { html, useMemo, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { conParametro, ir, useEstado } from "../almacen.js";
import { Chip, Monograma, Vacio } from "../componentes/comun.js";
import { FilaComprobacion, FilaContenedor, FilaUnidad, Publico } from "../componentes/filas.js";
import { plural } from "../formato.js";

const SECCIONES = [
  ["comprobaciones", "Comprobaciones"],
  ["contenedores", "Contenedores"],
  ["systemd", "Servicios de systemd"],
  ["publicos", "Acceso desde internet"],
  ["puertos", "Puertos"],
];

function siguientePuertoLibre(puertos) {
  const ocupados = new Set(puertos.map((p) => p.puerto));
  for (let p = 8000; p < 8100; p += 10) if (!ocupados.has(p)) return p;
  return null;
}

export function Servicios() {
  const { datos } = useEstado();
  const [seccion, setSeccion] = useState("todo");
  const appsPorCentinela = useMemo(() => Object.fromEntries(datos.apps.map((a) => [a.centinela || a.id, a])), [datos.apps]);

  const porApp = useMemo(() => {
    const mapa = new Map();
    for (const c of datos.comprobaciones) {
      if (!mapa.has(c.app)) mapa.set(c.app, []);
      mapa.get(c.app).push(c);
    }
    return [...mapa.entries()].sort(([a, la], [b, lb]) =>
      lb.some((c) => c.incidente) - la.some((c) => c.incidente) || a.localeCompare(b));
  }, [datos.comprobaciones]);

  const proyectos = useMemo(() => {
    const mapa = new Map();
    for (const c of datos.contenedores) {
      const clave = c.proyecto || "";
      if (!mapa.has(clave)) mapa.set(clave, []);
      mapa.get(clave).push(c);
    }
    return [...mapa.entries()].sort(([a], [b]) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)));
  }, [datos.contenedores]);

  const caidas = datos.comprobaciones.filter((c) => c.incidente).length;
  const enMarcha = datos.contenedores.filter((c) => c.estado === "running").length;
  const mostrar = (id) => seccion === "todo" || seccion === id;
  const libre = siguientePuertoLibre(datos.puertos);

  return html`<div>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">Servicios</h1>
        <p class="cabecera__texto">
          ${datos.comprobaciones.length ? `${plural(datos.comprobaciones.length, "comprobación", "comprobaciones")}${caidas ? `, ${caidas} fallando` : ", todas bien"}. ` : ""}
          ${enMarcha} de ${plural(datos.contenedores.length, "contenedor", "contenedores")} en marcha.
        </p>
      </div>
      ${datos.centinela_url && html`<div class="cabecera__acciones"><a class="boton" href=${datos.centinela_url} target="_blank" rel="noopener"><${Icono} nombre="actividad" />Abrir Centinela</a></div>`}
    </header>

    <div class="filtros" role="group" aria-label="Qué mostrar" style=${{ marginBottom: "28px" }}>
      <button type="button" class="filtro" aria-pressed=${seccion === "todo" ? "true" : "false"} onClick=${() => setSeccion("todo")}>Todo</button>
      ${SECCIONES.map(([id, texto]) => html`<button type="button" key=${id} class="filtro" aria-pressed=${seccion === id ? "true" : "false"} onClick=${() => setSeccion(id)}>${texto}</button>`)}
    </div>

    ${mostrar("comprobaciones") && html`<section class="seccion">
      <div class="seccion__cabeza"><h2 class="seccion__titulo">Comprobaciones</h2><span class="seccion__nota">Las hace Centinela cada 30 s; barras de las últimas 24 h</span></div>
      ${!porApp.length && html`<div class="hoja"><${Vacio} titulo="No hay comprobaciones.">Instala Centinela o indica dónde está su base de datos en timon.toml.<//></div>`}
      <div class="dos-columnas" style=${{ gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 400px), 1fr))" }}>
        ${porApp.map(([id, lista]) => {
          const app = appsPorCentinela[id];
          return html`<div class="pila" key=${id}>
            <a class="separado" style=${{ justifyContent: "flex-start", textDecoration: "none", fontWeight: 620 }} href=${app ? conParametro("app", app.id) : "#"}
              onClick=${(e) => { e.preventDefault(); if (app) ir(conParametro("app", app.id)); }}>
              <${Monograma} app=${app} tamano="s" />${app?.nombre || id}
            </a>
            <div class="hoja lista">${lista.map((c) => html`<${FilaComprobacion} key=${c.clave} comprobacion=${c} />`)}</div>
          </div>`;
        })}
      </div>
    </section>`}

    ${mostrar("contenedores") && html`<section class="seccion">
      <div class="seccion__cabeza"><h2 class="seccion__titulo">Contenedores</h2><span class="seccion__nota">Agrupados por proyecto de Docker Compose</span></div>
      ${!datos.contenedores.length && html`<div class="hoja"><${Vacio} titulo="No hay contenedores.">O Docker no responde.<//></div>`}
      ${proyectos.map(([proyecto, lista]) => html`<div class="pila grupo-filas" key=${proyecto || "-"}>
        <div class="separado">
          <strong>${proyecto || "Sin proyecto"}</strong>
          ${datos.compose[proyecto]?.desfasados?.length ? html`<${Chip} tono="aviso">compose sin aplicar<//>` : null}
          ${!proyecto && html`<span class="seccion__nota">Restos de pruebas y órdenes sueltas; se pueden eliminar desde su menú.</span>`}
        </div>
        <div class="hoja lista">${lista.map((c) => html`<${FilaContenedor} key=${c.nombre} contenedor=${c} />`)}</div>
      </div>`)}
    </section>`}

    ${mostrar("systemd") && html`<section class="seccion">
      <div class="seccion__cabeza"><h2 class="seccion__titulo">Servicios de systemd</h2><span class="seccion__nota">Los tuyos y los del sistema que importan</span></div>
      ${datos.unidades.length ? html`<div class="hoja lista">${datos.unidades.map((u) => html`<${FilaUnidad} key=${(u.usuario ? "u" : "s") + u.nombre} unidad=${u} />`)}</div>`
        : html`<div class="hoja"><${Vacio} titulo="No hay servicios.">Crea los tuyos en ~/.config/systemd/user.<//></div>`}
    </section>`}

    ${mostrar("publicos") && Object.keys(datos.publicos).length > 0 && html`<section class="seccion">
      <div class="seccion__cabeza"><h2 class="seccion__titulo">Acceso desde internet</h2><span class="seccion__nota">Se prueba por IPv4 y por IPv6 por separado, porque algunos operadores bloquean solo una</span></div>
      <div class="dos-columnas">
        ${Object.entries(datos.publicos).map(([id, sondeo]) => {
          const app = datos.apps.find((a) => a.id === id);
          return html`<div class="pila" key=${id}>
            <div class="separado" style=${{ justifyContent: "flex-start", fontWeight: 620 }}><${Monograma} app=${app} tamano="s" />${app?.nombre || id}
              <a class="seccion__nota" href=${sondeo.url} target="_blank" rel="noopener" style=${{ fontWeight: 400 }}>${sondeo.url.replace("https://", "")}</a></div>
            <div class="hoja"><${Publico} sondeo=${sondeo} /></div>
          </div>`;
        })}
      </div>
    </section>`}

    ${mostrar("puertos") && html`<section class="seccion">
      <div class="seccion__cabeza"><h2 class="seccion__titulo">Puertos abiertos</h2>
        <span class="seccion__nota">${libre ? html`Siguiente libre para una app nueva: <code>${libre}</code>` : ""}</span></div>
      <div class="hoja lista">
        ${datos.puertos.map((p) => html`<div class="fila" key=${p.ip + p.puerto} style=${{ gridTemplateColumns: "90px minmax(0, 1fr) auto" }}>
          <strong class="numeros">${p.puerto}</strong>
          <div style=${{ minWidth: 0 }}>
            <div class="fila__nombre">${p.app || p.contenedor || p.unidad || p.conocido || p.proceso || "Otro programa del sistema"}</div>
            <div class="fila__sub mono">${p.ip}${[p.contenedor && p.app ? p.contenedor : null, p.unidad].filter(Boolean).map((x) => ` (${x})`).join("")}</div>
          </div>
          <${Chip} tono=${p.ambito === "todas" ? "aviso" : p.ambito === "local" ? "ok" : "info"}
            titulo=${p.ambito === "todas" ? "Escucha en todas las interfaces: se puede entrar desde la red" : ""}>
            ${{ local: "solo este equipo", todas: "toda la red", tailscale: "Tailscale", docker: "red de Docker", red: "red local" }[p.ambito]}
          <//>
        </div>`)}
      </div>
    </section>`}
  </div>`;
}

