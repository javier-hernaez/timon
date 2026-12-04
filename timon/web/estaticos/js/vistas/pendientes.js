// Pendientes: escritura rápida con #app, !prioridad y fechas en castellano.
import { html, useEffect, useMemo, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, cargarEstado, useEstado } from "../almacen.js";
import { Chip, Menu, Monograma, OpcionMenu, Vacio, appPorId } from "../componentes/comun.js";
import { hoyIso, plural, vence } from "../formato.js";

export function usePendientes() {
  const { pendientesVersion } = useEstado();
  const [lista, setLista] = useState(null);
  useEffect(() => {
    let vivo = true;
    api("/api/pendientes").then((d) => vivo && setLista(d.pendientes)).catch(() => vivo && setLista([]));
    return () => { vivo = false; };
  }, [pendientesVersion]);
  return lista;
}

function refrescar() {
  cambiar({ pendientesVersion: Date.now() });
  cargarEstado();
}

export function Anotador({ app = null, autofoco = false }) {
  const { datos } = useEstado();
  const [texto, setTexto] = useState("");
  const [vista, setVista] = useState(null);
  const [enviando, setEnviando] = useState(false);
  const entrada = useRef(null);
  const appDatos = app ? appPorId(app) : null;

  useEffect(() => {
    if (!texto.trim()) { setVista(null); return; }
    const controlador = new AbortController();
    const espera = setTimeout(() => {
      api("/api/pendientes/analizar", { metodo: "POST", cuerpo: { texto }, señal: controlador.signal })
        .then(setVista).catch(() => {});
    }, 160);
    return () => { clearTimeout(espera); controlador.abort(); };
  }, [texto]);

  useEffect(() => {
    const enfocar = () => entrada.current?.focus();
    window.addEventListener("timon:nuevo-pendiente", enfocar);
    return () => window.removeEventListener("timon:nuevo-pendiente", enfocar);
  }, []);

  const enviar = async (e) => {
    e.preventDefault();
    if (!texto.trim()) return;
    setEnviando(true);
    try {
      const cuerpo = { texto };
      if (app && !(vista && vista.app)) cuerpo.app = app;
      await api("/api/pendientes", { metodo: "POST", cuerpo });
      setTexto("");
      setVista(null);
      refrescar();
    } catch (error) {
      avisar(error.message, { tono: "critico" });
    } finally {
      setEnviando(false);
      entrada.current?.focus();
    }
  };

  const appVista = vista?.app ? appPorId(vista.app) : appDatos;
  return html`<form class="hoja anotador" onSubmit=${enviar}>
    <div class="anotador__fila">
      <label class="oculto" for=${"anotador-" + (app || "general")}>Nuevo pendiente</label>
      <input id=${"anotador-" + (app || "general")} ref=${entrada} class="entrada" autocomplete="off" autofocus=${autofoco}
        placeholder=${app ? `Algo que hacer en ${appDatos?.nombre || app}…` : "Algo que hacer… #app !alta mañana"}
        value=${texto} onInput=${(e) => setTexto(e.target.value)} maxlength="500" />
      <button type="submit" class="boton boton--primario" disabled=${!texto.trim() || enviando}><${Icono} nombre="añadir" />Añadir</button>
    </div>
    <div class="anotador__pistas" aria-live="polite">
      ${vista && vista.titulo ? html`
        <span>Se guardará como</span> <strong style=${{ color: "var(--tinta)" }}>${vista.titulo}</strong>
        ${appVista && html`<${Chip}><${Monograma} app=${appVista} tamano="s" /> ${appVista.nombre}<//>`}
        ${vista.vence && html`<${Chip} icono="calendario" tono="info">${vence(vista.vence)}<//>`}
        ${vista.prioridad ? html`<${Chip} icono="bandera" tono="aviso">alta<//>` : null}`
      : html`<span>Escribe <code>#${(datos?.apps?.[0]?.id) || "app"}</code> para la app, <code>!</code> si es importante y una fecha: <code>mañana</code>, <code>el viernes</code>, <code>15/12</code>, <code>en 3 días</code>.</span>`}
    </div>
  </form>`;
}

function Tarea({ tarea, conApp = true }) {
  const [editando, setEditando] = useState(false);
  const [borrador, setBorrador] = useState(tarea);
  const [hecha, setHecha] = useState(Boolean(tarea.hecho));
  const app = tarea.app ? appPorId(tarea.app) : null;
  const vencida = !hecha && tarea.vence && tarea.vence < hoyIso();
  const { datos } = useEstado();

  useEffect(() => { setHecha(Boolean(tarea.hecho)); setBorrador(tarea); }, [tarea.hecho, tarea.titulo, tarea.vence, tarea.notas, tarea.app, tarea.prioridad]);

  const cambiarTarea = async (cuerpo, mensaje) => {
    try {
      await api(`/api/pendientes/${tarea.id}`, { metodo: "PATCH", cuerpo });
      if (mensaje) avisar(mensaje);
      refrescar();
    } catch (error) {
      avisar(error.message, { tono: "critico" });
    }
  };
  const alternar = () => {
    const nuevo = !hecha;
    setHecha(nuevo);
    setTimeout(() => cambiarTarea({ hecho: nuevo }), nuevo ? 380 : 0);
  };
  const borrar = async () => {
    try {
      await api(`/api/pendientes/${tarea.id}`, { metodo: "DELETE" });
      avisar("Pendiente borrado.");
      refrescar();
    } catch (error) {
      avisar(error.message, { tono: "critico" });
    }
  };
  const guardar = async (e) => {
    e.preventDefault();
    await cambiarTarea({ titulo: borrador.titulo, notas: borrador.notas, vence: borrador.vence || null, app: borrador.app || null, prioridad: borrador.prioridad });
    setEditando(false);
  };

  return html`<li class=${`tarea ${hecha ? "tarea--hecha" : ""} ${tarea.prioridad ? "tarea--alta" : ""}`}>
    <button type="button" class="casilla" role="checkbox" aria-checked=${hecha ? "true" : "false"} aria-label=${hecha ? "Marcar como pendiente" : "Marcar como hecho"} onClick=${alternar}>
      <${Icono} nombre="check" />
    </button>
    <div class="tarea__titulo">${tarea.titulo}</div>
    <${Menu} etiqueta="Opciones del pendiente">
      <${OpcionMenu} icono="nota" onClick=${() => setEditando(true)}>Editar<//>
      ${!hecha && html`<${OpcionMenu} icono="calendario" onClick=${() => cambiarTarea({ vence: hoyIso(1) }, "Para mañana.")}>Pasar a mañana<//>`}
      ${!hecha && html`<${OpcionMenu} icono="bandera" onClick=${() => cambiarTarea({ prioridad: tarea.prioridad ? 0 : 1 })}>${tarea.prioridad ? "Quitar prioridad" : "Marcar como importante"}<//>`}
      <${OpcionMenu} icono="papelera" peligro onClick=${borrar}>Borrar<//>
    <//>
    ${(conApp && app) || tarea.vence || tarea.prioridad ? html`<div class="tarea__meta">
      ${conApp && app && html`<${Chip}><${Monograma} app=${app} tamano="s" /> ${app.nombre}<//>`}
      ${tarea.vence && html`<${Chip} icono="calendario" tono=${vencida ? "critico" : tarea.vence === hoyIso() ? "aviso" : "info"}>${vencida ? "venció " : ""}${vence(tarea.vence)}<//>`}
      ${tarea.prioridad ? html`<${Chip} icono="bandera" tono="aviso">importante<//>` : null}
    </div>` : null}
    ${tarea.notas && !editando && html`<p class="tarea__notas">${tarea.notas}</p>`}
    ${editando && html`<form class="tarea__editor" onSubmit=${guardar}>
      <input class="entrada" value=${borrador.titulo} onInput=${(e) => setBorrador({ ...borrador, titulo: e.target.value })} aria-label="Título" required maxlength="300" />
      <textarea class="entrada" placeholder="Notas" value=${borrador.notas} onInput=${(e) => setBorrador({ ...borrador, notas: e.target.value })} aria-label="Notas"></textarea>
      <div class="fila-campos">
        <input class="entrada" type="date" value=${borrador.vence || ""} onInput=${(e) => setBorrador({ ...borrador, vence: e.target.value })} aria-label="Fecha" />
        <select class="selector" value=${borrador.app || ""} onChange=${(e) => setBorrador({ ...borrador, app: e.target.value || null })} aria-label="App">
          <option value="">Sin app</option>
          ${(datos?.apps || []).map((a) => html`<option value=${a.id}>${a.nombre}</option>`)}
        </select>
        <label class="separado" style=${{ gap: "6px" }}><input type="checkbox" checked=${Boolean(borrador.prioridad)} onChange=${(e) => setBorrador({ ...borrador, prioridad: e.target.checked ? 1 : 0 })} /> Importante</label>
        <span style=${{ flex: 1 }}></span>
        <button type="button" class="boton boton--plano" onClick=${() => { setEditando(false); setBorrador(tarea); }}>Cancelar</button>
        <button type="submit" class="boton boton--primario">Guardar</button>
      </div>
    </form>`}
  </li>`;
}

function agrupar(lista) {
  const hoy = hoyIso();
  const semana = hoyIso(7);
  const grupos = { vencidos: [], hoy: [], semana: [], despues: [], sin: [], hechos: [] };
  for (const t of lista) {
    if (t.hecho) grupos.hechos.push(t);
    else if (!t.vence) grupos.sin.push(t);
    else if (t.vence < hoy) grupos.vencidos.push(t);
    else if (t.vence === hoy) grupos.hoy.push(t);
    else if (t.vence <= semana) grupos.semana.push(t);
    else grupos.despues.push(t);
  }
  grupos.sin.sort((a, b) => b.prioridad - a.prioridad || b.id - a.id);
  grupos.hechos.sort((a, b) => b.hecho - a.hecho);
  return grupos;
}

const TITULOS = { vencidos: "Vencidos", hoy: "Para hoy", semana: "Esta semana", despues: "Más adelante", sin: "Sin fecha", hechos: "Hechos en los últimos 30 días" };

export function ListaPendientes({ app = null, compacta = false }) {
  const todos = usePendientes();
  const [verHechos, setVerHechos] = useState(false);
  const lista = useMemo(() => (todos || []).filter((t) => !app || t.app === app), [todos, app]);
  if (!todos) return html`<div class="hoja"><div class="vacio"><div class="esqueleto"></div></div></div>`;
  const grupos = agrupar(lista);
  const abiertos = lista.filter((t) => !t.hecho).length;
  if (compacta) {
    const abiertas = lista.filter((t) => !t.hecho);
    if (!abiertas.length) return html`<p class="texto-2">Nada pendiente en esta app.</p>`;
    return html`<ul class="hoja">${abiertas.map((t) => html`<${Tarea} key=${t.id} tarea=${t} conApp=${false} />`)}</ul>`;
  }
  return html`<div class="pila" style=${{ gap: "28px" }}>
    ${!abiertos && html`<div class="hoja"><${Vacio} titulo="Nada pendiente.">Lo que añadas arriba aparecerá aquí, ordenado por fecha.<//></div>`}
    ${Object.entries(grupos).filter(([g, l]) => l.length && g !== "hechos").map(([g, l]) => html`<section class="seccion" key=${g}>
      <div class="seccion__cabeza"><h2 class=${`seccion__titulo ${g === "vencidos" ? "texto-critico" : ""}`}>${TITULOS[g]}</h2><span class="seccion__nota">${l.length}</span></div>
      <ul class="hoja">${l.map((t) => html`<${Tarea} key=${t.id} tarea=${t} conApp=${!app} />`)}</ul>
    </section>`)}
    ${grupos.hechos.length > 0 && html`<section class="seccion">
      <button type="button" class="menores__boton" style=${{ padding: "0" }} aria-expanded=${verHechos ? "true" : "false"} onClick=${() => setVerHechos(!verHechos)}>
        <${Icono} nombre="derecha" />${TITULOS.hechos}: ${grupos.hechos.length}
      </button>
      ${verHechos && html`<ul class="hoja">${grupos.hechos.map((t) => html`<${Tarea} key=${t.id} tarea=${t} conApp=${!app} />`)}</ul>`}
    </section>`}
  </div>`;
}

export function Pendientes() {
  const { datos } = useEstado();
  const resumen = datos?.pendientes || { abiertos: 0, vencidos: 0 };
  return html`<div>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">Pendientes</h1>
        <p class="cabecera__texto">${resumen.abiertos ? `${plural(resumen.abiertos, "cosa por hacer", "cosas por hacer")}${resumen.vencidos ? `, ${plural(resumen.vencidos, "vencida", "vencidas")}` : ""}.` : "Tu lista de cosas por hacer, de todas las apps."}</p>
      </div>
    </header>
    <div class="pila" style=${{ gap: "32px" }}>
      <${Anotador} autofoco />
      <${ListaPendientes} />
    </div>
  </div>`;
}
