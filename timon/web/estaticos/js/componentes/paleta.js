// Buscador global (Ctrl+K o /): saltar a cualquier app, repo, vista o acción.
import { html, useEffect, useMemo, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, cargarEstado, conParametro, estado, ir, useEstado } from "../almacen.js";
import { abrirRegistros } from "./acciones.js";
import { pedirAClaude } from "./claude.js";
import { Dialogo, Monograma } from "./comun.js";
import { host, sinTildes } from "../formato.js";

export const VISTAS = [
  { id: "inicio", texto: "Inicio", icono: "inicio", tecla: "i" },
  { id: "apps", texto: "Apps", icono: "apps", tecla: "a" },
  { id: "codigo", texto: "Código", icono: "codigo", tecla: "c" },
  { id: "servicios", texto: "Servicios", icono: "servicios", tecla: "s" },
  { id: "pendientes", texto: "Pendientes", icono: "pendientes", tecla: "p" },
  { id: "servidor", texto: "Servidor", icono: "servidor", tecla: "v" },
  { id: "bitacora", texto: "Bitácora", icono: "bitacora", tecla: "b" },
  { id: "claude", texto: "Claude", icono: "claude", tecla: "l" },
];

function puntuar(texto, consulta) {
  if (!consulta) return 1;
  const t = sinTildes(texto);
  if (t.startsWith(consulta)) return 100 - t.length / 100;
  if (t.split(/[\s/._-]+/).some((p) => p.startsWith(consulta))) return 80;
  if (t.includes(consulta)) return 60;
  let i = 0;
  for (const c of t) if (c === consulta[i]) i++;
  return i === consulta.length ? 20 : 0;
}

function opciones(datos) {
  const lista = [];
  for (const v of VISTAS) lista.push({ grupo: "Ir a", texto: v.texto, icono: v.icono, hacer: () => ir("/" + (v.id === "inicio" ? "" : v.id)) });
  for (const app of datos?.apps || []) {
    const destino = app.url || app.local;
    if (destino) lista.push({ grupo: "Abrir", texto: app.nombre, detalle: host(destino), app, hacer: () => window.open(destino, "_blank", "noopener") });
    lista.push({ grupo: "Detalles", texto: `Detalles de ${app.nombre}`, icono: "derecha", app, hacer: () => ir(conParametro("app", app.id)) });
  }
  for (const repo of datos?.repos || []) {
    lista.push({ grupo: "Repos", texto: repo.nombre, detalle: repo.rama, icono: "codigo", hacer: () => ir(`/codigo?repo=${encodeURIComponent(repo.nombre)}`) });
  }
  for (const c of datos?.contenedores || []) {
    lista.push({ grupo: "Registros", texto: `Registros de ${c.nombre}`, icono: "registros", hacer: () => abrirRegistros({ contenedor: c.nombre }) });
  }
  for (const u of datos?.unidades || []) {
    lista.push({ grupo: "Registros", texto: `Registros de ${u.nombre}`, icono: "registros", hacer: () => abrirRegistros({ unidad: u.nombre, usuario: u.usuario }) });
  }
  lista.push(
    { grupo: "Acciones", texto: "Volver a comprobarlo todo", icono: "actualizar", hacer: async () => { await api("/api/actualizar", { metodo: "POST", cuerpo: {} }); avisar("Comprobando todo de nuevo…"); } },
    { grupo: "Acciones", texto: "Traer de los remotos (git fetch en todos)", icono: "traer", hacer: async () => { avisar("Consultando los remotos…"); await api("/api/repos/fetch", { metodo: "POST" }); await cargarEstado(); avisar("Remotos consultados."); } },
    ...(estado.claude?.disponible ? [{ grupo: "Acciones", texto: "Pedir algo a Claude", icono: "claude", hacer: () => pedirAClaude({}) }] : []),
    { grupo: "Acciones", texto: "Ajustes", icono: "ajustes", hacer: () => cambiar({ ajustes: true }) },
    { grupo: "Acciones", texto: "Atajos de teclado", icono: "ayuda", hacer: () => cambiar({ ayuda: true }) },
  );
  return lista;
}

export function Paleta() {
  const { paleta, datos } = useEstado();
  const [consulta, setConsulta] = useState("");
  const [indice, setIndice] = useState(0);
  const lista = useRef(null);
  const todas = useMemo(() => opciones(datos), [datos]);
  const q = sinTildes(consulta.trim());
  const resultados = useMemo(() => {
    if (!q) return todas.filter((o) => o.grupo === "Ir a" || o.grupo === "Abrir" || o.grupo === "Acciones");
    const mejores = todas.map((o) => ({ o, p: Math.max(puntuar(o.texto, q), puntuar(o.detalle || "", q) * 0.5) }))
      .filter((x) => x.p > 0).sort((a, b) => b.p - a.p).slice(0, 30);
    // Agrupados, con los grupos ordenados por su mejor resultado.
    const grupos = new Map();
    for (const x of mejores) {
      if (!grupos.has(x.o.grupo)) grupos.set(x.o.grupo, []);
      grupos.get(x.o.grupo).push(x.o);
    }
    const puntuadas = [...grupos.values()].flat();
    puntuadas.push({ grupo: "Crear", texto: `Nuevo pendiente: ${consulta.trim()}`, icono: "añadir", hacer: async () => {
      try {
        await api("/api/pendientes", { metodo: "POST", cuerpo: { texto: consulta.trim() } });
        avisar("Añadido a pendientes.");
        cambiar({ pendientesVersion: Date.now() });
        cargarEstado();
      } catch (e) { avisar(e.message, { tono: "critico" }); }
    } });
    return puntuadas;
  }, [todas, q]);

  useEffect(() => { setIndice(0); }, [q]);
  useEffect(() => { if (!paleta) setConsulta(""); }, [paleta]);
  useEffect(() => {
    lista.current?.querySelector(`[data-indice="${indice}"]`)?.scrollIntoView({ block: "nearest" });
  }, [indice]);
  if (!paleta) return null;

  const cerrar = () => cambiar({ paleta: false });
  const elegir = (opcion) => { cerrar(); opcion?.hacer(); };
  const tecla = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setIndice((i) => Math.min(i + 1, resultados.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setIndice((i) => Math.max(i - 1, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); elegir(resultados[indice]); }
  };

  let grupoAnterior = null;
  return html`<${Dialogo} alCerrar=${cerrar} etiqueta="Buscar" clase="paleta">
    <div class="paleta__entrada">
      <${Icono} nombre="buscar" />
      <input autofocus value=${consulta} onInput=${(e) => setConsulta(e.target.value)} onKeyDown=${tecla}
        placeholder="Buscar apps, repos, registros o acciones…" aria-label="Buscar" role="combobox" aria-expanded="true"
        aria-controls="paleta-lista" aria-activedescendant=${`paleta-${indice}`} />
      <span class="tecla">Esc</span>
    </div>
    <div class="paleta__lista" id="paleta-lista" role="listbox" ref=${lista}>
      ${resultados.map((o, i) => {
        const cabecera = o.grupo !== grupoAnterior ? html`<div class="paleta__grupo" key=${"g" + o.grupo}>${o.grupo}</div>` : null;
        grupoAnterior = o.grupo;
        return html`${cabecera}<button type="button" key=${o.grupo + o.texto + i} id=${`paleta-${i}`} data-indice=${i} class="paleta__opcion" role="option"
          aria-selected=${i === indice ? "true" : "false"} onMouseMove=${() => i !== indice && setIndice(i)} onClick=${() => elegir(o)}>
          ${o.app && o.grupo !== "Detalles" ? html`<${Monograma} app=${o.app} tamano="s" />` : html`<${Icono} nombre=${o.icono || "derecha"} />`}
          <span class="paleta__texto">${o.texto}</span>
          ${o.detalle && html`<small>${o.detalle}</small>`}
        </button>`;
      })}
    </div>
    <div class="paleta__pie"><span><span class="tecla">↑</span> <span class="tecla">↓</span> moverse</span><span><span class="tecla">Intro</span> elegir</span></div>
  <//>`;
}
