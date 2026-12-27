// Abrir o buscar (Ctrl+K): escribe tres letras de una app y pulsa Intro. También páginas, repos, registros y acciones.
import { html, useEffect, useMemo, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, cargarEstado, comprobarTodo, estado, useEstado } from "../almacen.js";
import { ir, rutaApp, rutaRepo } from "../rutas.js";
import { abrirRegistros } from "./acciones.js";
import { pedirAClaude } from "./claude.js";
import { Dialogo, IconoApp } from "./comun.js";
import { abrirApp, repartir } from "./indice.js";
import { RINCONES, SECCIONES } from "./secciones.js";
import { sinTildes } from "../formato.js";

// Letras de más, de menos, cambiadas o bailadas entre dos palabras.
function erratas(a, b) {
  let previa = [], fila = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const nueva = [i];
    for (let j = 1; j <= b.length; j++) {
      nueva[j] = Math.min(fila[j] + 1, nueva[j - 1] + 1, fila[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) nueva[j] = Math.min(nueva[j], previa[j - 2] + 1);
    }
    previa = fila;
    fila = nueva;
  }
  return fila[b.length];
}

function puntuar(texto, consulta) {
  const t = sinTildes(texto);
  if (t.startsWith(consulta)) return 100 - t.length / 100;
  const palabras = t.split(/[\s/._-]+/).filter(Boolean);
  if (palabras.some((p) => p.startsWith(consulta))) return 80;
  if (t.includes(consulta)) return 60;
  const n = consulta.length;
  const perdonadas = n >= 8 ? 2 : n >= 4 ? 1 : 0;
  return perdonadas && palabras.some((p) => [n - 1, n, n + 1].some((largo) => erratas(p.slice(0, largo), consulta) <= perdonadas)) ? 40 : 0;
}

function todasLasOpciones(datos, preferencias) {
  const { dentro, fuera } = repartir(datos.apps, preferencias);
  return [
    ...[...dentro, ...fuera].map((app) => ({ grupo: "Apps", texto: app.nombre, detalle: app.problema, mal: true, app, hacer: () => abrirApp(app) })),
    ...SECCIONES.map((s) => ({ grupo: "Páginas", texto: s.texto, icono: s.icono, hacer: () => ir(s.a) })),
    { grupo: "Páginas", texto: "Ajustes", icono: "ajustes", hacer: () => ir("/ajustes") },
    ...RINCONES.map((r) => ({ grupo: "Páginas", texto: r.texto, detalle: r.de, icono: r.icono, rincon: true, hacer: () => ir(r.a) })),
    ...datos.apps.map((app) => ({ grupo: "Detalles", texto: app.nombre, app, hacer: () => ir(rutaApp(app.id)) })),
    ...datos.repos.map((r) => ({ grupo: "Código", texto: r.nombre, detalle: r.rama, icono: "codigo", hacer: () => ir(rutaRepo(r.nombre)) })),
    ...datos.contenedores.map((c) => ({ grupo: "Registros", texto: c.nombre, icono: "registros", hacer: () => abrirRegistros({ contenedor: c.nombre }) })),
    ...datos.unidades.map((u) => ({ grupo: "Registros", texto: u.nombre, icono: "registros", hacer: () => abrirRegistros({ unidad: u.nombre, usuario: u.usuario }) })),
    { grupo: "Acciones", texto: "Comprobar todo ahora", icono: "actualizar", hacer: () => comprobarTodo().catch((e) => avisar(e.message, { tono: "critico" })) },
    ...(estado.claude?.disponible ? [{ grupo: "Acciones", texto: "Pedir algo a Claude", icono: "claude", hacer: () => pedirAClaude() }] : []),
  ];
}

// Mueve solo la lista; scrollIntoView movería también la página de detrás.
function aLaVista(lista, opcion) {
  const caja = lista.getBoundingClientRect(), o = opcion.getBoundingClientRect();
  if (o.top < caja.top + 8) lista.scrollTop -= caja.top + 8 - o.top;
  else if (o.bottom > caja.bottom - 8) lista.scrollTop += o.bottom - caja.bottom + 8;
}

// Apuntar es lo que queda cuando no hay nada que se llame así, y un Intro de más también apunta: se puede deshacer.
async function pendiente(ruta, opciones) {
  try {
    const tarea = await api(`/api/pendientes${ruta}`, opciones);
    cambiar({ pendientesVersion: Date.now() });
    cargarEstado();
    return tarea;
  } catch (e) {
    avisar(e.message, { tono: "critico" });
    return null;
  }
}
async function apuntar(texto) {
  const tarea = await pendiente("", { metodo: "POST", cuerpo: { texto } });
  if (tarea) avisar(`Apuntado: ${tarea.titulo}`, { accion: { texto: "Deshacer", funcion: () => pendiente(`/${tarea.id}`, { metodo: "DELETE" }) } });
}

function Buscar({ alCerrar }) {
  const { datos, preferencias } = useEstado();
  const [consulta, setConsulta] = useState("");
  const [indice, setIndice] = useState(0);
  const lista = useRef(null);
  const todas = useMemo(() => todasLasOpciones(datos, preferencias), [datos, preferencias]);
  const q = sinTildes(consulta.trim());
  const resultados = useMemo(() => {
    if (!q) return todas.filter((o) => (o.grupo === "Apps" || o.grupo === "Páginas") && !o.rincon);
    const mejores = todas.map((o) => ({ ...o, puntos: puntuar(o.texto, q) + (o.grupo === "Apps" ? 5 : 0) })).filter((o) => o.puntos > 5).sort((a, b) => b.puntos - a.puntos).slice(0, 24);
    // Por grupos, y los grupos por su mejor resultado.
    const grupos = [...new Set(mejores.map((o) => o.grupo))];
    return [...grupos.flatMap((g) => mejores.filter((o) => o.grupo === g)),
      { grupo: "Pendientes", texto: `Apuntar «${consulta.trim()}»`, icono: "añadir", hacer: () => apuntar(consulta.trim()) }];
  }, [todas, q]);
  useEffect(() => setIndice(0), [q]);
  useEffect(() => { const elegida = lista.current.querySelector("[aria-selected=true]"); if (elegida) aLaVista(lista.current, elegida); }, [indice]);

  const elegir = (o) => { alCerrar(); o?.hacer(); };
  const teclas = (e) => {
    const paso = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (paso) setIndice((i) => (i + paso + resultados.length) % resultados.length);
    else if (e.key === "Enter") elegir(resultados[indice]);
    else if (e.key === "Escape") alCerrar(); // si no, el primer Escape solo vacía el campo
    else return;
    e.preventDefault();
  };
  return html`<${Dialogo} titulo="Abrir o buscar" clase="dialogo--buscar" oculto alCerrar=${alCerrar}>
    <div class="buscar__campo"><${Icono} nombre="buscar" />
      <input type="search" autofocus value=${consulta} onInput=${(e) => setConsulta(e.target.value)} onKeyDown=${teclas} placeholder="Una app, una página…"
        enterkeyhint="go" autocomplete="off" autocapitalize="off" spellcheck=${false} aria-label="Abrir o buscar" role="combobox" aria-expanded="true" aria-controls="resultados" aria-activedescendant=${`resultado-${indice}`} />
      <button type="button" class="boton boton--plano" onClick=${alCerrar}>Cerrar</button></div>
    <div class="buscar__lista" id="resultados" role="listbox" aria-label="Resultados" ref=${lista}>
      ${resultados.map((o, i) => html`${(i === 0 || resultados[i - 1].grupo !== o.grupo) && html`<p class="buscar__grupo" key=${"g" + o.grupo} role="presentation">${o.grupo}</p>`}
        <div key=${o.grupo + o.texto} id=${`resultado-${i}`} role="option" aria-selected=${i === indice ? "true" : "false"} class="buscar__opcion"
          onPointerMove=${() => i !== indice && setIndice(i)} onClick=${() => elegir(o)}>
          ${o.app ? html`<${IconoApp} app=${o.app} tam="s" />` : html`<${Icono} nombre=${o.icono} />`}<span>${o.texto}</span>
          ${o.detalle && html`<small class=${o.mal ? "texto-critico" : ""}>${o.detalle}</small>`}
        </div>`)}
    </div>
  <//>`;
}

export function Buscador() {
  const { buscando, datos } = useEstado();
  return buscando && datos ? html`<${Buscar} alCerrar=${() => cambiar({ buscando: false })} />` : null;
}
