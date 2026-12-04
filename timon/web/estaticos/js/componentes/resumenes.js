// Bloques compactos que se usan en varias vistas: lanzador de apps, servidor y bitácora.
import { html, useEffect, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, cambiar, conParametro, estado, ir, useEstado } from "../almacen.js";
import { Monograma, Punto, TEXTO_ESTADO, Vacio } from "./comun.js";
import { bytes, dia, duracion, fecha, host, hora, porcentaje } from "../formato.js";

export function appsLanzables(apps) {
  return apps.filter((a) => a.url || (a.local && a.grupo !== "Infraestructura"));
}

export function esFavorita(app) {
  const favoritas = estado.preferencias.favoritas;
  if (Array.isArray(favoritas)) return favoritas.includes(app.id);
  return app.favorita ?? Boolean(app.url);
}

export async function alternarFavorita(app) {
  const actuales = (estado.datos?.apps || []).filter(esFavorita).map((a) => a.id);
  const nuevas = actuales.includes(app.id) ? actuales.filter((id) => id !== app.id) : [...actuales, app.id];
  cambiar({ preferencias: { ...estado.preferencias, favoritas: nuevas } });
  await api("/api/preferencias", { metodo: "PUT", cuerpo: { favoritas: nuevas } });
}

export function Ficha({ app }) {
  const destino = app.url || app.local;
  const verDetalles = (e) => {
    e.preventDefault();
    ir(conParametro("app", app.id));
  };
  return html`<div class="ficha">
    <a class="ficha__enlace" href=${destino} target="_blank" rel="noopener" title=${`Abrir ${app.nombre} (${host(destino)})`}>
      <span class="ficha__icono"><${Monograma} app=${app} /><${Punto} estado=${app.estado} etiqueta=${TEXTO_ESTADO[app.estado]} /></span>
      <span class="ficha__texto">
        <span class="ficha__nombre">${app.nombre}</span>
        <span class="ficha__host">${host(destino)}</span>
      </span>
    </a>
    <a class="ficha__mas boton boton--plano boton--pequeno boton--icono" href=${conParametro("app", app.id)} onClick=${verDetalles}
      aria-label=${`Detalles de ${app.nombre}`} title="Detalles"><${Icono} nombre="derecha" /></a>
  </div>`;
}

export function Lanzador({ soloFavoritas = false }) {
  const { datos } = useEstado();
  let apps = appsLanzables(datos.apps);
  if (soloFavoritas) {
    const favoritas = apps.filter(esFavorita);
    apps = favoritas.length ? favoritas : apps;
  }
  if (!apps.length) return html`<${Vacio} titulo="Aún no hay apps con dirección.">Añádelas en timon.toml con url o local.<//>`;
  return html`<div class="lanzador">${apps.map((app) => html`<${Ficha} key=${app.id} app=${app} />`)}</div>`;
}

function nivel(valor, aviso, critico) {
  if (valor == null) return "";
  return valor >= critico ? "critico" : valor >= aviso ? "aviso" : "";
}

export function ServidorCompacto() {
  const { metricas, datos } = useEstado();
  const m = metricas || {};
  const disco = m.discos?.[0];
  const copia = datos?.copias?.ultima;
  const cifras = [
    { nombre: "CPU", valor: m.cpu, texto: porcentaje(m.cpu), tono: nivel(m.cpu, 80, 95) },
    { nombre: "Memoria", valor: m.memoria?.uso, texto: porcentaje(m.memoria?.uso), tono: nivel(m.memoria?.uso, 85, 92) },
    { nombre: "Disco", valor: disco?.uso, texto: porcentaje(disco?.uso), tono: nivel(disco?.uso, 85, 95) },
    { nombre: "Temp.", valor: m.temperatura, texto: m.temperatura != null ? `${Math.round(m.temperatura)} °C` : "—", tono: nivel(m.temperatura, 80, 90), max: 100 },
  ];
  return html`<a class="hoja servidor-compacto" href="/servidor" style=${{ textDecoration: "none" }}
      onClick=${(e) => { e.preventDefault(); ir("/servidor"); }} aria-label="Ver el servidor">
    <div class="cifras">
      ${cifras.map((c) => html`<div class="cifra" key=${c.nombre}>
        <span class=${`cifra__valor ${c.tono ? "texto-" + c.tono : ""}`}>${c.texto}</span>
        <span class="cifra__nombre">${c.nombre}</span>
        <span class="medidor-barra"><i style=${{ width: `${Math.min(100, ((c.valor || 0) * 100) / (c.max || 100))}%`, background: c.tono ? `var(--${c.tono === "critico" ? "babor" : "ambar-vivo"})` : undefined }}></i></span>
      </div>`)}
    </div>
    <p class="seccion__nota">
      ${m.arranque ? `Encendido desde hace ${duracion(Date.now() / 1000 - m.arranque)}` : ""}
      ${copia ? `. Última copia ${fecha(copia.ts)}${copia.resultado === "ok" ? "" : " (falló)"}.` : "."}
    </p>
  </a>`;
}

// ------------------------------------------------------------- bitácora
export function useBitacora({ app = null, limite = 12, nivel = null } = {}) {
  const { ultimoEvento } = useEstado();
  const [eventos, setEventos] = useState(null);
  const [masAntiguo, setMasAntiguo] = useState(null);
  const [hayMas, setHayMas] = useState(false);
  const consulta = (antes) => {
    const p = new URLSearchParams({ limite });
    if (app) p.set("app", app);
    if (nivel) p.set("nivel", nivel);
    if (antes) p.set("antes", antes);
    return api(`/api/bitacora?${p}`);
  };
  useEffect(() => {
    let vivo = true;
    consulta().then((d) => {
      if (!vivo) return;
      setEventos(d.eventos);
      setHayMas(d.eventos.length >= limite);
      setMasAntiguo(d.eventos.at(-1)?.id ?? null);
    }).catch(() => vivo && setEventos([]));
    return () => { vivo = false; };
  }, [app, nivel, limite, ultimoEvento?.id]);
  const cargarMas = async () => {
    const d = await consulta(masAntiguo);
    setEventos((previos) => [...(previos || []), ...d.eventos]);
    setHayMas(d.eventos.length >= limite);
    setMasAntiguo(d.eventos.at(-1)?.id ?? masAntiguo);
  };
  return { eventos, hayMas, cargarMas };
}

function Extra({ evento }) {
  const d = evento.detalle;
  if (!d) return null;
  if (d.asunto) return html`<span class="evento__extra">«${d.asunto}»</span>`;
  if (d.error) return html`<span class="evento__extra">${d.error}</span>`;
  if (d.prs) return html`<span class="evento__extra">${d.prs.slice(0, 3).join(", ")}</span>`;
  return null;
}

export function ListaEventos({ eventos, conDias = true }) {
  if (!eventos) return html`<div class="pila">${[1, 2, 3].map((i) => html`<div key=${i} class="esqueleto"></div>`)}</div>`;
  if (!eventos.length) return html`<p class="texto-2">Todavía no ha pasado nada que contar.</p>`;
  const bloques = [];
  let diaActual = null;
  for (const evento of eventos) {
    const d = dia(evento.ts);
    if (conDias && d !== diaActual) {
      bloques.push(html`<h3 class="bitacora__dia" key=${"d" + evento.id}>${d}</h3>`);
      diaActual = d;
    }
    bloques.push(html`<div class=${`evento evento--${evento.nivel}`} key=${evento.id}>
      <span class="evento__hora">${hora(evento.ts)}</span>
      <span class="evento__marca" aria-hidden="true"></span>
      <span class="evento__texto">${evento.texto}<${Extra} evento=${evento} /></span>
    </div>`);
  }
  return html`<div class="bitacora">${bloques}</div>`;
}

export function BitacoraReciente({ app = null, limite = 10 }) {
  const { eventos } = useBitacora({ app, limite });
  return html`<${ListaEventos} eventos=${eventos} />`;
}

export function EspacioDocker({ datos }) {
  if (!datos) return html`<p class="texto-2">Calculando…</p>`;
  const partes = [
    { nombre: "Imágenes", total: datos.imagenes.bytes, libre: datos.imagenes.recuperable, color: "var(--info)" },
    { nombre: "Volúmenes", total: datos.volumenes.bytes, libre: datos.volumenes.recuperable, color: "var(--estribor)" },
    { nombre: "Caché de compilación", total: datos.cache.bytes, libre: datos.cache.recuperable, color: "var(--ambar-vivo)" },
    { nombre: "Contenedores", total: datos.contenedores.bytes, libre: datos.contenedores.recuperable, color: "var(--tinta-3)" },
  ];
  const total = partes.reduce((s, p) => s + p.total, 0) || 1;
  return html`<div class="pila">
    <div class="franja" role="img" aria-label="Reparto del espacio de Docker">
      ${partes.map((p) => html`<i key=${p.nombre} style=${{ width: `${(100 * p.total) / total}%`, background: p.color }}></i>`)}
    </div>
    <dl class="datos">
      ${partes.map((p) => html`<dt key=${p.nombre + "t"}><span style=${{ display: "inline-block", width: "10px", height: "10px", borderRadius: "3px", background: p.color, marginRight: "8px" }}></span>${p.nombre}</dt>
        <dd key=${p.nombre + "d"} class="numeros">${bytes(p.total)}${p.libre > 0 ? html` <span class="texto-2">(${bytes(p.libre)} recuperables)</span>` : ""}</dd>`)}
    </dl>
    <p class="seccion__nota">${datos.imagenes.total} imágenes, ${datos.imagenes.sin_usar} sin usar; ${datos.volumenes.total} volúmenes, ${datos.volumenes.sin_usar} sin usar. Para liberar espacio sin tocar lo que está en marcha: <code>docker image prune -a</code> y <code>docker builder prune</code>.</p>
  </div>`;
}
