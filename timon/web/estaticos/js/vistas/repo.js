// Un repo: ficheros cambiados con sus diferencias, commits, ramas y lo que hay en GitHub.
import { html, useEffect, useState } from "../preact.js";
import { api, useEstado } from "../almacen.js";
import { Enlace, rutaApp, rutaRepo } from "../rutas.js";
import { Diff } from "../componentes/acciones.js";
import { BotonClaude } from "../componentes/claude.js";
import { BotonAccion, Cabecera, IconoApp, Partes, Situacion, Vacio, useAccion } from "../componentes/comun.js";
import { frasePendiente, remotoDe, traer } from "./codigo.js";
import { Perdida } from "./perdida.js";
import { deFecha, fecha, hace, plural } from "../formato.js";

const NOMBRE_TIPO = { N: "nuevo", M: "modificado", A: "añadido", D: "borrado", R: "renombrado", C: "copiado", T: "cambiado de tipo", U: "en conflicto" };

function letraDe(f) {
  if (f.tipo === "nuevo") return "N";
  if (f.tipo === "conflicto") return "U";
  return f.y !== "." ? f.y : f.x;
}

// Algo que al abrirse pide su contenido al servidor una sola vez.
function Desplegable({ cabeza, direccion, children }) {
  const [abierto, setAbierto] = useState(false);
  const [contenido, setContenido] = useState(null);
  useEffect(() => {
    if (abierto && !contenido) api(direccion).then(setContenido).catch((e) => setContenido({ error: e.message }));
  }, [abierto]);
  return html`<li><details class="desplegable" onToggle=${(e) => setAbierto(e.currentTarget.open)}>
    <summary>${cabeza}</summary>
    ${abierto && html`<div class="desplegable__dentro">${!contenido ? html`<p class="cargando">Leyendo…</p>` : contenido.error ? html`<p class="texto-critico">${contenido.error}</p>` : children(contenido)}</div>`}
  </details></li>`;
}

function Fichero({ repo, fichero: f }) {
  const letra = letraDe(f);
  const p = new URLSearchParams({ ruta: f.ruta, preparado: f.preparado && !f.sin_preparar ? "1" : "0" });
  return html`<${Desplegable} direccion=${`/api/repos/${encodeURIComponent(repo)}/diff?${p}`}
    cabeza=${html`<span class=${`letra letra--${letra}`} title=${NOMBRE_TIPO[letra]}>${letra}</span><span class="mono ruta">${f.origen ? `${f.origen}, ahora ` : ""}${f.ruta}</span>`}>
    ${(c) => c.tipo === "binario" ? html`<p class="nota">Es un fichero binario nuevo.</p>`
      : c.tipo === "carpeta" ? html`<ul class="mono">${c.ficheros.map((x) => html`<li key=${x}>${x}</li>`)}${c.total > c.ficheros.length && html`<li>y ${c.total - c.ficheros.length} más</li>`}</ul>`
      : html`<${Diff} texto=${c.diff.replace(c.tipo === "texto" ? /^[^]*?^@@.*\n/m : /^[^]*?(?=^@@)/m, "")} />`}
  <//>`;
}

function Commits({ repo, commits }) {
  return html`<ul class="lista">${commits.map((c) => html`<${Desplegable} key=${c.sha} direccion=${`/api/repos/${encodeURIComponent(repo)}/commit/${c.sha}`}
    cabeza=${html`<span class="mono nota">${c.corto}</span><span class="ruta">${c.asunto}</span><span class="nota">${hace(c.ts)}</span>`}>
    ${(d) => html`<p class="nota">${d.autor}, ${fecha(d.ts)}</p><${Diff} texto=${d.diff} />`}<//>`)}</ul>`;
}

const GRUPOS = [
  ["En conflicto", (f) => f.tipo === "conflicto"],
  ["Preparados para el commit", (f) => f.preparado && f.tipo !== "conflicto"],
  ["Modificados", (f) => !f.preparado && f.tipo !== "nuevo" && f.tipo !== "conflicto"],
  ["Nuevos", (f) => f.tipo === "nuevo" && !f.preparado],
];

function Cambios({ repo }) {
  const ficheros = repo.cambios?.ficheros || [];
  if (!ficheros.length) return html`<${Vacio} titulo="Nada sin commitear." />`;
  return html`${repo.cambios.desde && html`<p class="nota">El cambio más antiguo es ${deFecha(repo.cambios.desde)}. Abre un fichero para ver qué ha cambiado.</p>`}
    ${GRUPOS.map(([titulo, prueba]) => [titulo, ficheros.filter(prueba)]).filter(([, l]) => l.length).map(([titulo, l]) => html`<section key=${titulo}><h2>${titulo}</h2><ul class="lista">${l.map((f) => html`<${Fichero} key=${f.ruta} repo=${repo.nombre} fichero=${f} />`)}</ul></section>`)}`;
}

function Historia({ repo }) {
  const partes = [["Sin subir", repo.commits_sin_subir], ["Por bajar", repo.commits_por_bajar], [`Últimos en ${repo.rama || "HEAD"}`, repo.recientes]].filter(([, c]) => c?.length);
  if (!partes.length) return html`<${Vacio} titulo="Todavía no hay commits." />`;
  return partes.map(([titulo, commits]) => html`<section key=${titulo}><h2>${titulo}</h2><${Commits} repo=${repo.nombre} commits=${commits} /></section>`);
}

function Ramas({ repo }) {
  const como = (r) => [r.delante > 0 && `${plural(r.delante, "commit")} sin subir`, r.detras > 0 && `${r.detras} por bajar`, r.desaparecida && "ya no existe en GitHub", !r.upstream && !r.desaparecida && "solo en este equipo"].filter(Boolean).join(", ");
  return html`<section><h2>Ramas</h2><ul class="lista">${repo.ramas.map((r) => html`<li key=${r.nombre} class="fila">
      <div class="fila__texto"><p class="fila__nombre mono">${r.nombre}</p><p class="nota">${r.asunto}, ${hace(r.ts)}</p></div>
      <p class="nota">${r.actual ? html`<strong>La actual</strong>${como(r) && ", "}` : ""}${como(r)}</p></li>`)}</ul></section>
    ${repo.worktrees?.length > 0 && html`<section><h2>Otras copias de trabajo</h2><ul class="lista">${repo.worktrees.map((w) => html`<li key=${w.ruta} class="fila"><div class="fila__texto"><p class="fila__nombre mono">${w.rama || "HEAD suelto"}</p><p class="nota mono">${w.ruta}</p></div>${w.prunable && html`<p class="nota">Ya no existe: <code>git worktree prune</code></p>`}</li>`)}</ul></section>`}
    ${repo.stash > 0 && html`<p class="nota">Y ${plural(repo.stash, "cambio guardado", "cambios guardados")} en stash: <code>git -C ${repo.ruta} stash list</code></p>`}`;
}

const CI = { ok: { texto: "En verde", nivel: "ok" }, fallo: { texto: "En rojo", nivel: "critico" }, en_curso: { texto: "En marcha" } };

function GitHub({ remoto }) {
  const ramas = [[remoto.principal, remoto.ci_principal], ["develop", remoto.ci_develop]].filter(([, ci]) => ci);
  return html`<section><h2>Integración continua</h2>${ramas.length ? html`<ul class="lista">${ramas.map(([rama, ci]) => html`<li key=${rama} class="fila">
      <div class="fila__texto"><p class="fila__nombre mono">${rama}</p><p class="nota mono">${ci.sha?.slice(0, 7)}</p></div>
      <${Situacion} nivel=${CI[ci.estado]?.nivel}>${CI[ci.estado]?.texto || "Sin CI"}${ci.estado === "fallo" ? `: ${ci.fallos.map((f) => f.nombre).join(", ")}` : ""}<//>
      <div class="fila__acciones"><a class="boton" href=${ci.fallos?.[0]?.url || `${remoto.url}/actions`} target="_blank" rel="noopener">${ci.estado === "fallo" ? "Ver el fallo" : "Abrir"}</a></div></li>`)}</ul>` : html`<p class="nota">Este repo no tiene.</p>`}</section>
    <section><h2>PR abiertos</h2>${remoto.prs.length ? html`<ul class="lista">${remoto.prs.map((pr) => {
      const estado = [pr.borrador && "borrador", pr.revision === "APPROVED" && "aprobado"].filter(Boolean).join(", ");
      return html`<li key=${pr.numero} class="fila">
        <div class="fila__texto"><p class="fila__nombre"><a href=${pr.url} target="_blank" rel="noopener">${pr.titulo}</a></p><p class="nota">#${pr.numero} de ${pr.autor.replace("app/", "")}, ${hace(new Date(pr.creado).getTime() / 1000)}, de <span class="mono">${pr.rama}</span> a <span class="mono">${pr.base}</span>${estado && `, ${estado}`}</p></div>
        <${Situacion} nivel=${pr.conflictos ? "critico" : CI[pr.ci]?.nivel}>${pr.conflictos ? "Con conflictos" : pr.ci ? `CI ${CI[pr.ci].texto.toLowerCase()}` : "Sin CI"}<//></li>`; })}</ul>` : html`<p class="nota">Ninguno.</p>`}</section>`;
}

const PARTES = { cambios: Cambios, commits: Historia, ramas: Ramas, github: GitHub };

export function Repo({ nombre, sub }) {
  const { datos } = useEstado();
  const [ocupado, lanzar] = useAccion();
  const repo = datos.repos.find((r) => r.nombre === nombre);
  if (!repo) return html`<${Perdida} titulo="Ese repo no está" texto="Ya no lo encuentro en la carpeta de proyectos." a="/codigo" enlace="Ver todos los repos" />`;
  const app = datos.apps.find((a) => a.repo === repo.nombre);
  const remoto = remotoDe(repo, datos);
  const actual = PARTES[sub] && (sub !== "github" || remoto) ? sub : "cambios";
  const Parte = PARTES[actual];
  const partes = [["cambios", "Cambios", repo.cambios?.total], ["commits", "Commits", (repo.delante || 0) + (repo.detras || 0)], ["ramas", "Ramas", repo.ramas?.length], remoto && ["github", "GitHub", remoto.prs.length]].filter(Boolean);
  return html`<div class="pagina">
    <${Cabecera} titulo=${repo.nombre} icono=${app && html`<${IconoApp} app=${app} tam="g" />`} acciones=${html`
      ${!repo.sin_remoto && html`<${BotonAccion} icono="traer" ocupado=${ocupado} title="git fetch: no toca tus ficheros" onClick=${() => lanzar("traer", () => traer(repo.nombre), { exito: "Traído lo último de GitHub." })}>Traer de GitHub<//>`}
      ${repo.github && html`<a class="boton" href=${`https://github.com/${repo.github}`} target="_blank" rel="noopener">Ver en GitHub</a>`}
      <${BotonClaude} repo=${repo.nombre} />`}>
      <p>${frasePendiente(repo, remoto)}</p>
      <p class="nota">En <span class="mono">${repo.rama || "HEAD suelto"}</span>${app ? html`, de <${Enlace} a=${rutaApp(app.id)}>${app.nombre}<//>` : ""}. Está en <span class="mono">${repo.ruta}</span></p>
    <//>
    <${Partes} etiqueta=${`Partes de ${repo.nombre}`} partes=${partes.map(([id, texto, cuenta]) => ({ a: rutaRepo(repo.nombre, id === "cambios" ? null : id), texto, cuenta, actual: id === actual }))} />
    <div class="una"><${Parte} repo=${repo} remoto=${remoto} /></div>
  </div>`;
}
