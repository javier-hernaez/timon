// Código: qué repos tienen algo a medias (sin commitear, sin subir, por bajar) y cuáles están al día.
import { html, useMemo } from "../preact.js";
import { api, cargarEstado, useEstado } from "../almacen.js";
import { Enlace, rutaRepo } from "../rutas.js";
import { BotonAccion, Cabecera, IconoApp, Situacion, Tiempo, Vacio, useAccion } from "../componentes/comun.js";
import { hace, listaY, plural } from "../formato.js";

export const remotoDe = (repo, datos) => datos.github?.repos?.find((r) => r.slug === repo?.github);

// Lo que hay a medias en un repo, de más a menos importante: [nivel, texto].
function aMedias(repo, remoto) {
  if (repo.error) return [["critico", repo.error]];
  const c = repo.cambios || {};
  const viejo = c.desde && Date.now() / 1000 - c.desde > 86400;
  return [
    repo.operacion && ["critico", repo.operacion],
    remoto?.ci_principal?.estado === "fallo" && ["critico", "CI en rojo"],
    c.total > 0 && [viejo ? "aviso" : null, `${plural(c.total, "fichero")} sin commitear`],
    repo.delante > 0 && ["aviso", `${plural(repo.delante, "commit")} sin subir`],
    repo.sin_subir && ["aviso", "la rama solo está en este equipo"],
    repo.detras > 0 && [null, `${plural(repo.detras, "commit")} por bajar`],
    repo.sin_publicar > 0 && [null, `${plural(repo.sin_publicar, "commit")} de develop sin publicar`],
    repo.stash > 0 && [null, plural(repo.stash, "cambio guardado en stash", "cambios guardados en stash")],
    repo.sin_remoto && [null, "no está en GitHub"],
    remoto?.prs?.length > 0 && [null, plural(remoto.prs.length, "PR abierto", "PR abiertos")],
  ].filter(Boolean);
}

export function frasePendiente(repo, remoto) {
  const cosas = aMedias(repo, remoto);
  if (!cosas.length) return html`<span class="nota">Al día</span>`;
  const nivel = cosas.some(([n]) => n === "critico") ? "critico" : cosas.some(([n]) => n === "aviso") ? "aviso" : null;
  const texto = listaY(cosas.map(([, t]) => t));
  return html`<${Situacion} nivel=${nivel}>${texto[0].toUpperCase() + texto.slice(1)}<//>`;
}

function Fila({ repo }) {
  const { datos } = useEstado();
  const app = datos.apps.find((a) => a.repo === repo.nombre);
  const ultimo = repo.recientes?.[0];
  return html`<li class="fila fila--repo">
    <${IconoApp} app=${app} tam="s" otro="codigo" />
    <div class="fila__texto"><p class="fila__nombre"><${Enlace} a=${rutaRepo(repo.nombre)} class="fila__enlace">${repo.nombre}<//></p><p class="mono nota nota--una">${repo.rama || "sin rama"}</p></div>
    <div class="fila__estado">${frasePendiente(repo, remotoDe(repo, datos))}</div>
    <p class="nota fila__ultimo">${ultimo ? html`<${Tiempo} ts=${ultimo.ts} />: ${ultimo.asunto}` : "Sin commits"}</p>
  </li>`;
}

export async function traer(nombre) {
  const r = await api(nombre ? `/api/repos/${encodeURIComponent(nombre)}/fetch` : "/api/repos/fetch", { metodo: "POST" });
  await cargarEstado();
  const fallos = Object.entries(r.errores).filter(([, e]) => e);
  if (nombre && fallos.length) throw new Error(fallos[0][1]);
  return fallos.length ? `Traído, menos ${listaY(fallos.map(([n]) => n))}.` : "Traído lo último de GitHub.";
}

export function Codigo() {
  const { datos } = useEstado();
  const [ocupado, lanzar] = useAccion();
  const [pendientes, alDia] = useMemo(() => {
    const peso = (r) => aMedias(r, remotoDe(r, datos)).reduce((s, [n]) => s + ({ critico: 100, aviso: 10 }[n] || 1), 0);
    const orden = datos.repos.map((r) => [r, peso(r)]).sort(([a, x], [b, y]) => y - x || a.nombre.localeCompare(b.nombre));
    return [orden.filter(([, p]) => p).map(([r]) => r), orden.filter(([, p]) => !p).map(([r]) => r)];
  }, [datos.repos, datos.github]);
  const consultado = Math.max(0, ...datos.repos.map((r) => r.ultimo_fetch || 0));
  return html`<div class="pagina">
    <${Cabecera} titulo="Código" acciones=${html`<${BotonAccion} icono="traer" ocupado=${ocupado} onClick=${() => lanzar("traer", () => traer(), { exito: (t) => t })} title="git fetch en todos: no toca tus ficheros">Traer de GitHub<//>`}>
      ${plural(datos.repos.length, "repo")}, ${pendientes.length ? `${pendientes.length} con algo a medias` : "todos al día"}.${consultado ? ` GitHub consultado ${hace(consultado)}.` : ""}<//>
    ${!datos.repos.length && html`<${Vacio} titulo="No hay repos.">Timón mira los que encuentra en la carpeta <code>proyectos</code> de <code>timon.toml</code>.<//>`}
    ${pendientes.length > 0 && html`<section><h2>Con algo a medias</h2><ul class="lista">${pendientes.map((r) => html`<${Fila} key=${r.nombre} repo=${r} />`)}</ul></section>`}
    ${alDia.length > 0 && html`<section><h2>Al día</h2><ul class="lista">${alDia.map((r) => html`<${Fila} key=${r.nombre} repo=${r} />`)}</ul></section>`}
  </div>`;
}
