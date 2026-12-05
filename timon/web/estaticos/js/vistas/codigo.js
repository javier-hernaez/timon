// Código: qué falta por commitear, subir, bajar o publicar en cada repo, y su detalle.
import { html, useEffect, useMemo, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cargarEstado, conParametro, ir, useEstado } from "../almacen.js";
import { BotonAccion, Chip, Monograma, Panel, Punto, Tiempo, Vacio, useAccion } from "../componentes/comun.js";
import { Diff } from "../componentes/acciones.js";
import { BotonClaude } from "../componentes/claude.js";
import { fecha, hace, plural } from "../formato.js";

function pendienteDe(repo) {
  if (repo.error) return 3;
  let p = 0;
  if (repo.cambios?.total) p += 2;
  if (repo.delante || repo.sin_subir) p += 2;
  if (repo.operacion) p += 3;
  if (repo.detras || repo.stash || repo.sin_publicar || repo.sin_remoto) p += 1;
  return p;
}

function ChipsRepo({ repo, remoto }) {
  const c = repo.cambios || {};
  const viejo = c.desde && Date.now() / 1000 - c.desde > 86400;
  return html`<div class="chips">
    ${repo.operacion && html`<${Chip} tono="critico">${repo.operacion}<//>`}
    ${c.total ? html`<${Chip} tono=${viejo ? "aviso" : "info"} titulo=${c.desde ? `El cambio más antiguo es de ${fecha(c.desde)}` : ""}>${plural(c.total, "fichero", "ficheros")} sin commitear<//>` : null}
    ${repo.delante ? html`<${Chip} tono="aviso" icono="subir">${plural(repo.delante, "commit", "commits")} sin subir<//>` : null}
    ${repo.sin_subir ? html`<${Chip} tono="aviso">rama solo local<//>` : null}
    ${repo.detras ? html`<${Chip} tono="info" icono="traer">${repo.detras} por bajar<//>` : null}
    ${repo.sin_publicar ? html`<${Chip} titulo="Commits en develop que aún no están en la rama principal">develop +${repo.sin_publicar}<//>` : null}
    ${repo.stash ? html`<${Chip}>stash ${repo.stash}<//>` : null}
    ${repo.sin_remoto ? html`<${Chip}>sin remoto<//>` : null}
    ${remoto?.ci_principal?.estado === "fallo" && html`<${Chip} tono="critico">CI en rojo<//>`}
    ${remoto?.prs?.length ? html`<${Chip} icono="pr">${remoto.prs.length} PR<//>` : null}
    ${!pendienteDe(repo) && !remoto?.prs?.length && html`<${Chip} tono="ok" icono="check">al día<//>`}
  </div>`;
}

function FilaRepo({ repo, app, remoto }) {
  const abrir = () => ir(conParametro("repo", repo.nombre));
  const ultimo = repo.recientes?.[0];
  return html`<div class="fila fila-repo fila--pulsable" onClick=${abrir}>
    <div class="fila__principal">
      <${Monograma} app=${app} tamano="s" />
      <div style=${{ minWidth: 0 }}>
        <div class="fila__nombre"><a href=${conParametro("repo", repo.nombre)} onClick=${(e) => { e.preventDefault(); e.stopPropagation(); abrir(); }}>${repo.nombre}</a></div>
        <div class="fila__sub"><span class="mono">${repo.rama || "sin rama"}</span></div>
      </div>
    </div>
    <div class="apilable"><${ChipsRepo} repo=${repo} remoto=${remoto} /></div>
    <div class="fila__sub ocultable" title=${ultimo?.asunto}>${ultimo ? html`<${Tiempo} ts=${ultimo.ts} />: ${ultimo.asunto}` : "Sin commits"}</div>
    <div class="fila__fin"><${Icono} nombre="derecha" clase="texto-3" /></div>
  </div>`;
}

export function Codigo() {
  const { datos } = useEstado();
  const [ocupado, lanzar] = useAccion();
  const [soloPendiente, setSoloPendiente] = useState(false);
  const repos = useMemo(() => [...datos.repos].sort((a, b) => pendienteDe(b) - pendienteDe(a) || a.nombre.localeCompare(b.nombre)), [datos.repos]);
  const visibles = soloPendiente ? repos.filter((r) => pendienteDe(r)) : repos;
  const sucios = repos.filter((r) => r.cambios?.total).length;
  const sinSubir = repos.filter((r) => r.delante || r.sin_subir).length;
  const ultimoFetch = Math.max(0, ...repos.map((r) => r.ultimo_fetch || 0));

  const fetchTodos = () => lanzar("fetch", async () => {
    const r = await api("/api/repos/fetch", { metodo: "POST" });
    const fallos = Object.entries(r.errores).filter(([, e]) => e);
    await cargarEstado();
    return fallos;
  }, { exito: (fallos) => fallos.length ? `Traído, salvo ${fallos.map(([n]) => n).join(", ")}.` : "Todo al día con los remotos." });

  return html`<div>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">Código</h1>
        <p class="cabecera__texto">
          ${plural(repos.length, "repo", "repos")}: ${sucios ? `${sucios} con cambios sin commitear` : "nada sin commitear"}${sinSubir ? `, ${sinSubir} con commits sin subir` : ""}.
          ${ultimoFetch ? ` Remotos consultados ${hace(ultimoFetch)}.` : ""}
        </p>
      </div>
      <div class="cabecera__acciones">
        <button type="button" class="filtro" aria-pressed=${soloPendiente ? "true" : "false"} onClick=${() => setSoloPendiente(!soloPendiente)}>Solo con algo pendiente</button>
        <${BotonAccion} icono="traer" ocupado=${ocupado === "fetch"} onClick=${fetchTodos} titulo="git fetch en todos los repos (no toca tus ficheros)">Traer de los remotos<//>
      </div>
    </header>
    <div class="hoja lista">
      ${!visibles.length && html`<${Vacio} titulo="Todo al día.">Ningún repo tiene nada pendiente.<//>`}
      ${visibles.map((repo) => html`<${FilaRepo} key=${repo.nombre} repo=${repo}
        app=${datos.apps.find((a) => a.repo === repo.nombre)} remoto=${datos.github?.repos?.find((r) => r.slug === repo.github)} />`)}
    </div>
  </div>`;
}

// ---------------------------------------------------------------- panel
function Fichero({ repo, fichero }) {
  const [abierto, setAbierto] = useState(false);
  const [contenido, setContenido] = useState(null);
  const letra = fichero.tipo === "nuevo" ? "N" : fichero.tipo === "conflicto" ? "U" : (fichero.y !== "." ? fichero.y : fichero.x);
  useEffect(() => {
    if (!abierto) return;
    const p = new URLSearchParams({ ruta: fichero.ruta, preparado: fichero.preparado && !fichero.sin_preparar ? "1" : "0" });
    api(`/api/repos/${encodeURIComponent(repo)}/diff?${p}`).then(setContenido).catch((e) => setContenido({ error: e.message }));
  }, [abierto]);
  return html`<li class="fichero">
    <button type="button" class="fichero__boton" aria-expanded=${abierto ? "true" : "false"} onClick=${() => setAbierto(!abierto)}>
      <span class=${`fichero__letra letra-${letra}`} title=${fichero.tipo}>${letra}</span>
      <span class="fichero__ruta" title=${fichero.ruta}><bdi>${fichero.origen ? `${fichero.origen} → ` : ""}${fichero.ruta}</bdi></span>
      ${fichero.preparado && html`<${Chip} tono="ok">preparado<//>`}
    </button>
    ${abierto && html`<div class="fichero__contenido">
      ${!contenido && html`<div class="esqueleto"></div>`}
      ${contenido?.error && html`<p class="texto-critico">${contenido.error}</p>`}
      ${(contenido?.tipo === "diff" || contenido?.tipo === "texto") && html`<${Diff} texto=${contenido.diff} />`}
      ${contenido?.tipo === "binario" && html`<p class="texto-2">Fichero binario nuevo.</p>`}
      ${contenido?.tipo === "carpeta" && html`<ul class="pila mono" style=${{ gap: "2px" }}>${contenido.ficheros.map((f) => html`<li key=${f}>${f}</li>`)}${contenido.total > contenido.ficheros.length ? html`<li class="texto-2">y ${contenido.total - contenido.ficheros.length} más</li>` : null}</ul>`}
    </div>`}
  </li>`;
}

function Commit({ repo, commit, marca }) {
  const [abierto, setAbierto] = useState(false);
  const [detalle, setDetalle] = useState(null);
  useEffect(() => {
    if (abierto && !detalle) api(`/api/repos/${encodeURIComponent(repo)}/commit/${commit.sha}`).then(setDetalle).catch((e) => setDetalle({ error: e.message }));
  }, [abierto]);
  return html`<li class="fichero">
    <button type="button" class="fichero__boton" style=${{ fontFamily: "var(--fuente)", fontSize: "0.9rem" }} aria-expanded=${abierto ? "true" : "false"} onClick=${() => setAbierto(!abierto)}>
      <span class="mono texto-3">${commit.corto}</span>
      <span style=${{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>${commit.asunto}</span>
      ${marca && html`<${Chip} tono="aviso">${marca}<//>`}
      <span class="texto-3" style=${{ fontSize: "0.8rem", whiteSpace: "nowrap" }}>${hace(commit.ts)}</span>
    </button>
    ${abierto && html`<div class="fichero__contenido">
      ${!detalle && html`<div class="esqueleto"></div>`}
      ${detalle?.error && html`<p class="texto-critico">${detalle.error}</p>`}
      ${detalle?.diff !== undefined && html`<p class="seccion__nota" style=${{ margin: "4px 0 8px" }}>${detalle.autor}, ${fecha(detalle.ts)}</p><${Diff} texto=${detalle.diff} />`}
    </div>`}
  </li>`;
}

const GRUPOS_FICHEROS = [
  { id: "conflicto", titulo: "Con conflicto", prueba: (f) => f.tipo === "conflicto" },
  { id: "preparados", titulo: "Preparados para el commit", prueba: (f) => f.preparado && f.tipo !== "conflicto" },
  { id: "modificados", titulo: "Modificados", prueba: (f) => !f.preparado && f.tipo !== "nuevo" && f.tipo !== "conflicto" },
  { id: "nuevos", titulo: "Nuevos, sin seguimiento", prueba: (f) => f.tipo === "nuevo" },
];

export function PanelRepo({ nombre }) {
  const { datos } = useEstado();
  const [pestana, setPestana] = useState("cambios");
  const [ocupado, lanzar] = useAccion();
  const repo = datos.repos.find((r) => r.nombre === nombre);
  const cerrar = () => ir(conParametro("repo", null));
  if (!repo) return html`<${Panel} titulo="Repo no encontrado" alCerrar=${cerrar}><p class="texto-2">Ya no está en la carpeta de proyectos.</p><//>`;
  const app = datos.apps.find((a) => a.repo === repo.nombre);
  const remoto = datos.github?.repos?.find((r) => r.slug === repo.github);
  const ficheros = repo.cambios?.ficheros || [];

  const pestanas = [
    { id: "cambios", texto: `Cambios${ficheros.length ? ` (${ficheros.length})` : ""}` },
    { id: "commits", texto: "Commits" },
    { id: "ramas", texto: `Ramas (${repo.ramas?.length || 0})` },
    ...(remoto ? [{ id: "github", texto: `GitHub${remoto.prs.length ? ` (${remoto.prs.length})` : ""}` }] : []),
  ];

  const fetch = () => lanzar("fetch", async () => {
    const r = await api(`/api/repos/${encodeURIComponent(repo.nombre)}/fetch`, { metodo: "POST" });
    if (r.errores[repo.nombre]) throw new Error(r.errores[repo.nombre]);
    await cargarEstado();
  }, { exito: "Remoto consultado." });

  const enlaces = html`
    ${repo.github && html`<a class="boton boton--pequeno" href=${`https://github.com/${repo.github}`} target="_blank" rel="noopener"><${Icono} nombre="pr" />${repo.github}</a>`}
    ${!repo.sin_remoto && html`<${BotonAccion} clase="boton--pequeno" icono="traer" ocupado=${ocupado === "fetch"} onClick=${fetch}>git fetch<//>`}
    ${app && html`<a class="boton boton--pequeno" href=${conParametro("app", app.id)} onClick=${(e) => { e.preventDefault(); ir(conParametro("app", app.id)); }}>App ${app.nombre}</a>`}
    <${BotonClaude} repo=${repo.nombre} />`;

  return html`<${Panel} titulo=${repo.nombre} etiqueta=${`Repo ${repo.nombre}`} alCerrar=${cerrar}
    cabecera=${html`<${Monograma} app=${app} tamano="l" />`}
    subtitulo=${html`<span class="mono">${repo.rama || "HEAD suelto"}</span>${repo.upstream ? html` <span class="texto-3">↔ ${repo.upstream}</span>` : ""}`}
    enlaces=${enlaces}
    pestanas=${html`<div class="pestanas-panel" role="tablist">
      ${pestanas.map((p) => html`<button type="button" role="tab" aria-selected=${pestana === p.id ? "true" : "false"} onClick=${() => setPestana(p.id)}>${p.texto}</button>`)}
    </div>`}>
    ${repo.error && html`<p class="texto-critico">${repo.error}</p>`}
    <div style=${{ marginBottom: "20px" }}><${ChipsRepo} repo=${repo} remoto=${remoto} /></div>

    ${pestana === "cambios" && html`
      ${!ficheros.length && html`<div class="hoja"><${Vacio} titulo="Nada sin commitear.">El árbol de trabajo está limpio.<//></div>`}
      ${repo.cambios?.desde && html`<p class="seccion__nota" style=${{ marginBottom: "16px" }}>El cambio más antiguo es de ${fecha(repo.cambios.desde)}. Pulsa un fichero para ver qué ha cambiado.</p>`}
      ${GRUPOS_FICHEROS.map((g) => {
        const lista = ficheros.filter(g.prueba);
        if (!lista.length) return null;
        return html`<section class="seccion" key=${g.id}>
          <div class="seccion__cabeza"><h3 class="seccion__titulo">${g.titulo}</h3><span class="seccion__nota">${lista.length}</span></div>
          <ul class="hoja ficheros">${lista.map((f) => html`<${Fichero} key=${f.ruta} repo=${repo.nombre} fichero=${f} />`)}</ul>
        </section>`;
      })}`}

    ${pestana === "commits" && html`
      ${repo.commits_sin_subir?.length > 0 && html`<section class="seccion">
        <div class="seccion__cabeza"><h3 class="seccion__titulo">Sin subir</h3><span class="seccion__nota">${repo.delante}</span></div>
        <ul class="hoja ficheros">${repo.commits_sin_subir.map((c) => html`<${Commit} key=${c.sha} repo=${repo.nombre} commit=${c} />`)}</ul>
      </section>`}
      ${repo.commits_por_bajar?.length > 0 && html`<section class="seccion">
        <div class="seccion__cabeza"><h3 class="seccion__titulo">Por bajar del remoto</h3><span class="seccion__nota">${repo.detras}</span></div>
        <ul class="hoja ficheros">${repo.commits_por_bajar.map((c) => html`<${Commit} key=${c.sha} repo=${repo.nombre} commit=${c} />`)}</ul>
      </section>`}
      <section class="seccion">
        <div class="seccion__cabeza"><h3 class="seccion__titulo">Últimos en ${repo.rama || "HEAD"}</h3></div>
        ${repo.recientes?.length ? html`<ul class="hoja ficheros">${repo.recientes.map((c) => html`<${Commit} key=${c.sha} repo=${repo.nombre} commit=${c} />`)}</ul>` : html`<p class="texto-2">Todavía no hay commits.</p>`}
      </section>`}

    ${pestana === "ramas" && html`
      <section class="seccion">
        <div class="hoja lista">
          ${repo.ramas.map((r) => html`<div class="fila" key=${r.nombre} style=${{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
            <div class="fila__principal">
              <${Punto} estado=${r.actual ? "ok" : "sin_vigilar"} etiqueta=${r.actual ? "Rama actual" : "Rama"} />
              <div style=${{ minWidth: 0 }}>
                <div class="fila__nombre mono">${r.nombre}</div>
                <div class="fila__sub">${r.asunto} <span class="texto-3">(${hace(r.ts)})</span></div>
              </div>
            </div>
            <div class="chips">
              ${r.actual && html`<${Chip} tono="info">actual<//>`}
              ${r.delante ? html`<${Chip} tono="aviso">+${r.delante} sin subir<//>` : null}
              ${r.detras ? html`<${Chip}>−${r.detras} por bajar<//>` : null}
              ${r.desaparecida ? html`<${Chip} titulo="Su rama en el remoto ya no existe">remoto borrado<//>` : null}
              ${!r.upstream && !r.desaparecida ? html`<${Chip}>solo local<//>` : null}
            </div>
          </div>`)}
        </div>
      </section>
      ${repo.worktrees?.length > 0 && html`<section class="seccion">
        <div class="seccion__cabeza"><h3 class="seccion__titulo">Worktrees</h3></div>
        <ul class="hoja lista">${repo.worktrees.map((w) => html`<li class="fila" key=${w.ruta}><div><div class="fila__nombre mono">${w.rama || "HEAD suelto"}</div><div class="fila__sub">${w.ruta}${w.prunable ? " (ya no existe: git worktree prune)" : ""}</div></div></li>`)}</ul>
      </section>`}
      ${repo.stash > 0 && html`<p class="seccion__nota">${plural(repo.stash, "cambio guardado", "cambios guardados")} en stash: <code>git -C ${repo.ruta} stash list</code></p>`}`}

    ${pestana === "github" && remoto && html`
      <section class="seccion">
        <div class="seccion__cabeza"><h3 class="seccion__titulo">Integración continua</h3><a class="seccion__nota" href=${`${remoto.url}/actions`} target="_blank" rel="noopener">Abrir Actions</a></div>
        <div class="hoja lista">
          ${[[remoto.principal, remoto.ci_principal], ["develop", remoto.ci_develop]].filter(([, ci]) => ci).map(([rama, ci]) => html`<div class="fila" key=${rama} style=${{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
            <div class="fila__principal">
              <${Punto} estado=${ci.estado === "ok" ? "ok" : ci.estado === "fallo" ? "caido" : ci.estado === "en_curso" ? "aviso" : "sin_vigilar"} />
              <div style=${{ minWidth: 0 }}>
                <div class="fila__nombre mono">${rama}</div>
                <div class="fila__sub">${ci.estado === "fallo" ? "Falla: " + ci.fallos.map((f) => f.nombre).join(", ") : ci.estado === "ok" ? "En verde" : ci.estado === "en_curso" ? `En curso (${ci.en_curso})` : "Sin CI"} <span class="texto-3">${ci.sha?.slice(0, 7)}</span></div>
              </div>
            </div>
            ${ci.fallos?.[0]?.url && html`<a class="boton boton--pequeno" href=${ci.fallos[0].url} target="_blank" rel="noopener">Ver fallo</a>`}
          </div>`)}
        </div>
      </section>
      <section class="seccion">
        <div class="seccion__cabeza"><h3 class="seccion__titulo">PR abiertos</h3><a class="seccion__nota" href=${`${remoto.url}/pulls`} target="_blank" rel="noopener">Abrir en GitHub</a></div>
        ${!remoto.prs.length && html`<p class="texto-2">No hay ninguno.</p>`}
        ${remoto.prs.length > 0 && html`<ul class="hoja lista">${remoto.prs.map((pr) => html`<li class="fila" key=${pr.numero} style=${{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
          <div style=${{ minWidth: 0 }}>
            <a class="fila__nombre" style=${{ display: "block", whiteSpace: "normal" }} href=${pr.url} target="_blank" rel="noopener">#${pr.numero} ${pr.titulo}</a>
            <div class="fila__sub">${pr.autor.replace("app/", "")}, ${hace(new Date(pr.creado).getTime() / 1000)}, <span class="mono">${pr.rama} → ${pr.base}</span></div>
          </div>
          <div class="chips">
            ${pr.borrador && html`<${Chip}>borrador<//>`}
            ${pr.conflictos && html`<${Chip} tono="critico">conflictos<//>`}
            ${pr.ci && html`<${Chip} tono=${pr.ci === "ok" ? "ok" : pr.ci === "fallo" ? "critico" : "info"}>CI ${{ ok: "verde", fallo: "rojo", en_curso: "en curso" }[pr.ci]}<//>`}
            ${pr.revision === "APPROVED" && html`<${Chip} tono="ok">aprobado<//>`}
          </div>
        </li>`)}</ul>`}
      </section>`}
  <//>`;
}
