// Apps: todas, con su estado, y el detalle de cada una en un panel lateral.
import { html, useEffect, useMemo, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, conParametro, estado, ir, useEstado } from "../almacen.js";
import { Barras, Chip, Monograma, Panel, Punto, TEXTO_ESTADO, Vacio, appPorId } from "../componentes/comun.js";
import { abrirRegistros } from "../componentes/acciones.js";
import { ListaAtencion } from "../componentes/atencion.js";
import { BotonClaude } from "../componentes/claude.js";
import { FilaComprobacion, FilaContenedor, FilaUnidad, Publico } from "../componentes/filas.js";
import { BitacoraReciente, alternarFavorita, esFavorita } from "../componentes/resumenes.js";
import { Anotador, ListaPendientes } from "./pendientes.js";
import { hace, host, plural, porcentaje, sinTildes } from "../formato.js";

function Enlaces({ app }) {
  return html`<div class="chips">
    ${app.url && html`<a class="chip chip--info" href=${app.url} target="_blank" rel="noopener" onClick=${(e) => e.stopPropagation()}><${Icono} nombre="globo" />${host(app.url)}</a>`}
    ${app.local && html`<a class="chip" href=${app.local} target="_blank" rel="noopener" onClick=${(e) => e.stopPropagation()}>${host(app.local)}</a>`}
    ${app.git && app.git.cambios > 0 && html`<${Chip} tono="aviso" icono="codigo">${app.git.cambios} sin commitear<//>`}
    ${app.git && app.git.delante > 0 && html`<${Chip} tono="aviso" icono="subir">${app.git.delante} sin subir<//>`}
    ${app.github && app.github.ci === "fallo" && html`<${Chip} tono="critico">CI en rojo<//>`}
    ${app.github && app.github.prs > 0 && html`<${Chip} icono="pr">${app.github.prs} PR<//>`}
    ${app.despliegue && app.despliegue.pendientes > 0 && html`<${Chip} tono=${app.despliegue.viejo ? "aviso" : ""}>${app.despliegue.pendientes} sin desplegar<//>`}
  </div>`;
}

function resumenEstado(app) {
  if (app.estado === "sin_vigilar") return app.repo ? "Solo código" : "Sin vigilar";
  if (app.estado === "caido") return "Con problemas";
  if (app.total_contenedores) return `${app.en_marcha} de ${plural(app.total_contenedores, "contenedor", "contenedores")} en marcha`;
  if (app.comprobaciones) return plural(app.comprobaciones, "comprobación", "comprobaciones");
  return TEXTO_ESTADO[app.estado];
}

function FilaApp({ app }) {
  const favorita = esFavorita(app);
  const abrir = () => ir(conParametro("app", app.id));
  return html`<div class="fila fila-app fila--pulsable" onClick=${abrir}>
    <div class="fila__principal">
      <span class="ficha__icono"><${Monograma} app=${app} /><${Punto} estado=${app.estado} /></span>
      <div style=${{ minWidth: 0 }}>
        <div class="fila__nombre"><a href=${conParametro("app", app.id)} onClick=${(e) => { e.preventDefault(); e.stopPropagation(); abrir(); }}>${app.nombre}</a></div>
        <div class="fila__sub">${app.descripcion || resumenEstado(app)}</div>
      </div>
    </div>
    <div class="apilable"><${Enlaces} app=${app} /></div>
    <div class="ocultable">${app.barras ? html`<${Barras} barras=${app.barras} fina />` : html`<span class="fila__sub">${resumenEstado(app)}</span>`}</div>
    <div class="fila__fin">
      <button type="button" class="boton boton--plano boton--pequeno boton--icono" aria-pressed=${favorita ? "true" : "false"}
        aria-label=${favorita ? `Quitar ${app.nombre} de favoritas` : `Añadir ${app.nombre} a favoritas`} title=${favorita ? "Quitar de favoritas" : "Añadir a favoritas"}
        style=${favorita ? { color: "var(--senal)" } : {}} onClick=${(e) => { e.stopPropagation(); alternarFavorita(app); }}>
        <${Icono} nombre="estrella" />
      </button>
      ${(app.url || app.local) && html`<a class="boton boton--pequeno" href=${app.url || app.local} target="_blank" rel="noopener" onClick=${(e) => e.stopPropagation()}>
        <${Icono} nombre="externo" />Abrir</a>`}
    </div>
  </div>`;
}

export function Apps() {
  const { datos } = useEstado();
  const [busqueda, setBusqueda] = useState("");
  const filtradas = useMemo(() => {
    const q = sinTildes(busqueda.trim());
    return datos.apps.filter((a) => !q || sinTildes(`${a.nombre} ${a.descripcion || ""} ${a.url || ""} ${a.repo || ""}`).includes(q));
  }, [datos.apps, busqueda]);
  const grupos = useMemo(() => {
    const mapa = new Map();
    for (const app of filtradas) {
      if (!mapa.has(app.grupo)) mapa.set(app.grupo, []);
      mapa.get(app.grupo).push(app);
    }
    return [...mapa.entries()];
  }, [filtradas]);
  const conProblemas = datos.apps.filter((a) => a.estado === "caido").length;

  return html`<div>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">Apps</h1>
        <p class="cabecera__texto">${plural(datos.apps.length, "app", "apps")}${conProblemas ? `, ${conProblemas} con problemas` : ", todas funcionando"}. La estrella decide cuáles salen en Inicio.</p>
      </div>
      <div class="cabecera__acciones">
        <input class="entrada" type="search" placeholder="Buscar app" value=${busqueda} onInput=${(e) => setBusqueda(e.target.value)} aria-label="Buscar app" />
      </div>
    </header>
    ${!filtradas.length && html`<div class="hoja"><${Vacio} titulo="Ninguna app coincide.">Prueba con otro nombre.<//></div>`}
    ${grupos.map(([grupo, apps]) => html`<section class="seccion grupo-filas" key=${grupo}>
      <div class="seccion__cabeza"><h2 class="seccion__titulo">${grupo}</h2><span class="seccion__nota">${apps.length}</span></div>
      <div class="hoja lista">${apps.map((app) => html`<${FilaApp} key=${app.id} app=${app} />`)}</div>
    </section>`)}
  </div>`;
}

// --------------------------------------------------------------- detalle
function Nota({ app }) {
  const [texto, setTexto] = useState(null);
  const [guardado, setGuardado] = useState("");
  const espera = useRef(null);
  useEffect(() => {
    api(`/api/notas/${encodeURIComponent(app)}`).then((d) => setTexto(d.texto || "")).catch(() => setTexto(""));
  }, [app]);
  const escribir = (valor) => {
    setTexto(valor);
    setGuardado("Guardando…");
    clearTimeout(espera.current);
    espera.current = setTimeout(async () => {
      try {
        await api(`/api/notas/${encodeURIComponent(app)}`, { metodo: "PUT", cuerpo: { texto: valor } });
        setGuardado("Guardado");
      } catch (error) {
        setGuardado(error.message);
      }
    }, 700);
  };
  if (texto === null) return html`<div class="esqueleto"></div>`;
  return html`<div class="nota-app pila">
    <textarea class="entrada" value=${texto} onInput=${(e) => escribir(e.target.value)} placeholder="Comandos, contraseñas no, ideas sí. Se guarda sola." aria-label="Notas de la app"></textarea>
    <span class="estado-guardado" aria-live="polite">${guardado}</span>
  </div>`;
}

function Seccion({ titulo, nota, children }) {
  return html`<section class="seccion">
    <div class="seccion__cabeza"><h3 class="seccion__titulo">${titulo}</h3>${nota && html`<span class="seccion__nota">${nota}</span>`}</div>
    ${children}
  </section>`;
}

export function PanelApp({ id }) {
  const { datos } = useEstado();
  const app = appPorId(id);
  const cerrar = () => ir(conParametro("app", null));
  if (!app) {
    return html`<${Panel} titulo="App no encontrada" alCerrar=${cerrar}><p class="texto-2">Puede que ya no exista o que se haya renombrado.</p><//>`;
  }
  const avisos = datos.atencion.filter((a) => a.app === app.id);
  const comprobaciones = datos.comprobaciones.filter((c) => c.app === (app.centinela || app.id));
  const contenedores = datos.contenedores.filter((c) => app.contenedores.includes(c.nombre));
  const unidades = datos.unidades.filter((u) => app.unidades.includes(u.nombre));
  const repo = datos.repos.find((r) => r.nombre === app.repo);
  const remoto = datos.github?.repos?.find((r) => r.slug === repo?.github);
  const favorita = esFavorita(app);

  const enlaces = html`
    ${app.url && html`<a class="boton boton--primario boton--pequeno" href=${app.url} target="_blank" rel="noopener"><${Icono} nombre="externo" />Abrir ${host(app.url)}</a>`}
    ${app.local && html`<a class="boton boton--pequeno" href=${app.local} target="_blank" rel="noopener">${host(app.local)}</a>`}
    ${remoto && html`<a class="boton boton--pequeno" href=${remoto.url} target="_blank" rel="noopener"><${Icono} nombre="pr" />GitHub</a>`}
    ${datos.centinela_url && app.centinela && html`<a class="boton boton--pequeno" href=${datos.centinela_url} target="_blank" rel="noopener"><${Icono} nombre="actividad" />Centinela</a>`}
    ${app.enlaces.map((e) => html`<a key=${e.url} class="boton boton--pequeno" href=${e.url} target="_blank" rel="noopener">${e.nombre}</a>`)}
    <${BotonClaude} app=${app} />
    <button type="button" class="boton boton--plano boton--pequeno" onClick=${() => alternarFavorita(app)} aria-pressed=${favorita ? "true" : "false"}>
      <${Icono} nombre="estrella" />${favorita ? "En Inicio" : "Añadir a Inicio"}
    </button>`;

  const estadoTexto = app.estado === "caido" ? "Con problemas ahora mismo" : app.estado === "aviso" ? "Funciona, con avisos" : app.estado === "ok" ? "Funciona" : "Sin vigilancia";
  return html`<${Panel} titulo=${app.nombre} etiqueta=${`Detalles de ${app.nombre}`} alCerrar=${cerrar}
    cabecera=${html`<${Monograma} app=${app} tamano="l" />`}
    subtitulo=${html`<span class="separado" style=${{ justifyContent: "flex-start", gap: "8px" }}><${Punto} estado=${app.estado} /> ${estadoTexto}${app.disponibilidad != null ? `, ${porcentaje(app.disponibilidad, 2)} en 7 días` : ""}${app.descripcion ? `. ${app.descripcion}` : ""}</span>`}
    enlaces=${enlaces}>
    ${avisos.length > 0 && html`<${Seccion} titulo="Lo que te toca"><${ListaAtencion} avisos=${avisos} conFiltros=${false} /><//>`}

    ${comprobaciones.length > 0 && html`<${Seccion} titulo="Comprobaciones" nota="Centinela, últimas 24 h">
      <div class="hoja lista">${comprobaciones.map((c) => html`<${FilaComprobacion} key=${c.clave} comprobacion=${c} />`)}</div>
    <//>`}

    ${app.publico && html`<${Seccion} titulo="Acceso desde internet" nota="Cada 5 min, por las dos familias de IP">
      <div class="hoja"><${Publico} sondeo=${app.publico} /></div>
    <//>`}

    ${contenedores.length > 0 && html`<${Seccion} titulo="Contenedores" nota=${app.docker ? `proyecto ${app.docker}` : ""}>
      <div class="hoja lista">${contenedores.map((c) => html`<${FilaContenedor} key=${c.nombre} contenedor=${c} />`)}</div>
      ${contenedores.length > 1 && html`<button type="button" class="boton boton--pequeno" style=${{ marginTop: "10px", justifySelf: "start" }}
        onClick=${() => abrirRegistros({ titulo: app.nombre, contenedores: contenedores.map((c) => c.nombre) })}><${Icono} nombre="registros" />Registros de todos juntos</button>`}
    <//>`}

    ${unidades.length > 0 && html`<${Seccion} titulo="Servicios">
      <div class="hoja lista">${unidades.map((u) => html`<${FilaUnidad} key=${u.nombre} unidad=${u} />`)}</div>
    <//>`}

    ${repo && html`<${Seccion} titulo="Código" nota=${repo.ruta}>
      <div class="hoja" style=${{ padding: "16px 18px" }}>
        <div class="separado">
          <div class="chips">
            <span class="chip chip--rama">${repo.rama || "sin rama"}</span>
            ${repo.cambios?.total ? html`<${Chip} tono="aviso">${plural(repo.cambios.total, "fichero", "ficheros")} sin commitear<//>` : html`<${Chip} tono="ok">limpio<//>`}
            ${repo.delante ? html`<${Chip} tono="aviso">${repo.delante} sin subir<//>` : null}
            ${repo.detras ? html`<${Chip} tono="info">${repo.detras} por bajar<//>` : null}
            ${remoto?.ci_principal?.estado && html`<${Chip} tono=${remoto.ci_principal.estado === "ok" ? "ok" : remoto.ci_principal.estado === "fallo" ? "critico" : "info"}>CI ${remoto.principal}: ${{ ok: "verde", fallo: "rojo", en_curso: "en curso" }[remoto.ci_principal.estado]}<//>`}
          </div>
          <a class="boton boton--pequeno" href=${conParametro("repo", repo.nombre)} onClick=${(e) => { e.preventDefault(); ir(conParametro("repo", repo.nombre)); }}><${Icono} nombre="codigo" />Ver repo</a>
        </div>
        ${repo.recientes?.[0] && html`<p class="seccion__nota" style=${{ marginTop: "10px" }}>Último commit ${hace(repo.recientes[0].ts)}: «${repo.recientes[0].asunto}»</p>`}
        ${app.despliegue && html`<p class="seccion__nota" style=${{ marginTop: "6px" }}>
          Desplegado: <code>${app.despliegue.revision.slice(0, 7)}</code>${app.despliegue.pendientes ? `, ${plural(app.despliegue.pendientes, "commit", "commits")} de ${app.despliegue.rama} por desplegar.` : `, al día con ${app.despliegue.rama}.`}
        </p>`}
      </div>
    <//>`}

    <${Seccion} titulo="Pendientes">
      <div class="pila">
        <${Anotador} app=${app.id} />
        <${ListaPendientes} app=${app.id} compacta />
      </div>
    <//>

    <${Seccion} titulo="Notas"><${Nota} app=${app.id} /><//>

    <${Seccion} titulo="Bitácora"><${BitacoraReciente} app=${app.id} limite=${15} /><//>
  <//>`;
}
