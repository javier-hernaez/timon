// Pendientes: a un lado lo que Timón ha visto solo; al otro, lo que apuntas tú (con #app, ! y la fecha escrita como hablas).
import { html, useEffect, useMemo, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, appPorId, avisar, cambiar, cargarEstado, useEstado } from "../almacen.js";
import { completarPendiente } from "../componentes/acciones.js";
import { ListaAvisos, importantes } from "../componentes/atencion.js";
import { BotonAccion, BotonMenu, Cabecera, Dialogo, IconoApp, Vacio, confirmar, useAccion } from "../componentes/comun.js";
import { hoyIso, listaY, plural, vence } from "../formato.js";

function refrescar() {
  cambiar({ pendientesVersion: Date.now() });
  cargarEstado();
}

export function Anotador({ app = null }) {
  const { datos } = useEstado();
  const [texto, setTexto] = useState("");
  const [leido, setLeido] = useState(null);
  const [ocupado, lanzar] = useAccion();
  const id = app ? "apuntar-aqui" : "apuntar";

  useEffect(() => {
    if (!texto.trim()) { setLeido(null); return undefined; }
    const peticion = new AbortController();
    const espera = setTimeout(() => {
      api("/api/pendientes/analizar", { metodo: "POST", cuerpo: { texto }, señal: peticion.signal }).then(setLeido).catch(() => {});
    }, 160);
    return () => { clearTimeout(espera); peticion.abort(); };
  }, [texto]);

  const enviar = (e) => {
    e.preventDefault();
    if (!texto.trim()) return;
    lanzar("apuntar", async () => {
      await api("/api/pendientes", { metodo: "POST", cuerpo: { texto, ...(app && !leido?.app ? { app } : {}) } });
      setTexto("");
      refrescar();
      document.getElementById(id)?.focus();
    });
  };
  const de = appPorId(leido?.app);
  const partes = leido?.titulo && [de && `en ${de.nombre}`, leido.vence && `para ${vence(leido.vence)}`, leido.prioridad && "importante"].filter(Boolean);
  return html`<form class="anotador" onSubmit=${enviar}>
    <div class="anotador__fila"><input id=${id} class="campo" autocomplete="off" maxlength="500" value=${texto} onInput=${(e) => setTexto(e.target.value)} aria-label="Algo que hacer" aria-describedby=${id + "-nota"}
      placeholder=${app ? "Algo que hacer aquí" : "Algo que hacer"} /><${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${ocupado} deshabilitado=${!texto.trim()}>Apuntar<//></div>
    <p class="nota" id=${id + "-nota"} role="status">${partes
      ? html`«${leido.titulo}»${partes.length ? `, ${listaY(partes)}` : ""}`
      : app ? "Ponle fecha si quieres: mañana, el viernes, 15/3." : html`Vale <code>#${datos?.apps?.find((a) => a.se_abre)?.id || "app"}</code> para decir de qué app, <code>!</code> si es importante y la fecha como la dirías: mañana, el viernes, 15/3.`}</p>
  </form>`;
}

function Editar({ tarea, alCerrar }) {
  const { datos } = useEstado();
  const [b, setB] = useState(tarea);
  const [ocupado, lanzar] = useAccion();
  const guardar = (e) => {
    e.preventDefault();
    lanzar("guardar", async () => {
      await api(`/api/pendientes/${tarea.id}`, { metodo: "PATCH", cuerpo: { titulo: b.titulo, notas: b.notas, vence: b.vence || null, app: b.app || null, prioridad: b.prioridad ? 1 : 0 } });
      alCerrar();
      refrescar();
    }, { exito: "Guardado." });
  };
  return html`<${Dialogo} titulo="Editar pendiente" alCerrar=${alCerrar}><form class="formulario" onSubmit=${guardar}>
    <label class="etiquetado"><span>Qué hay que hacer</span><input class="campo" autofocus required maxlength="300" value=${b.titulo} onInput=${(e) => setB({ ...b, titulo: e.target.value })} /></label>
    <label class="etiquetado"><span>Notas</span><textarea class="campo" rows="3" value=${b.notas} onInput=${(e) => setB({ ...b, notas: e.target.value })}></textarea></label>
    <div class="formulario__par">
      <label class="etiquetado"><span>Para cuándo</span><input class="campo" type="date" value=${b.vence || ""} onInput=${(e) => setB({ ...b, vence: e.target.value })} /></label>
      <label class="etiquetado"><span>App</span><select class="campo" value=${b.app || ""} onChange=${(e) => setB({ ...b, app: e.target.value })}>
        <option value="">Ninguna</option>${datos.apps.map((a) => html`<option key=${a.id} value=${a.id}>${a.nombre}</option>`)}</select></label>
    </div>
    <label class="casilla-texto"><input type="checkbox" checked=${Boolean(b.prioridad)} onChange=${(e) => setB({ ...b, prioridad: e.target.checked })} /><span>Es importante</span></label>
    <div class="dialogo__pie"><button type="button" class="boton" onClick=${alCerrar}>Cancelar</button><${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${ocupado}>Guardar<//></div>
  </form><//>`;
}

function Tarea({ tarea, conApp }) {
  const [editando, setEditando] = useState(false);
  const [hecha, setHecha] = useState(Boolean(tarea.hecho));
  useEffect(() => setHecha(Boolean(tarea.hecho)), [tarea.hecho]);
  const app = conApp ? appPorId(tarea.app) : null;
  const vencida = !hecha && tarea.vence && tarea.vence < hoyIso();
  const intentar = (peticion) => peticion.catch((error) => {
    avisar(error.message, { tono: "critico" });
    setHecha(Boolean(tarea.hecho));
  });
  const pedir = (metodo, cuerpo) => intentar(api(`/api/pendientes/${tarea.id}`, { metodo, cuerpo }).then(refrescar));
  const alternar = () => {
    setHecha(!hecha);
    if (hecha) pedir("PATCH", { hecho: false });
    else setTimeout(() => intentar(completarPendiente(tarea.id)), 420); // que se vea la marca antes de irse
  };
  const borrar = async () => {
    if (await confirmar({ titulo: "¿Borrar este pendiente?", texto: `«${tarea.titulo}» no se podrá recuperar.`, boton: "Borrar", peligro: true })) pedir("DELETE");
  };
  return html`<li class=${`tarea ${hecha ? "tarea--hecha" : ""}`}>
    <input type="checkbox" checked=${hecha} onChange=${alternar} aria-label=${`Hecho: ${tarea.titulo}`} />
    <div class="tarea__texto"><p class="tarea__titulo">${tarea.titulo}</p>
      ${tarea.notas && html`<p class="nota tarea__notas">${tarea.notas}</p>`}
      ${(app || tarea.vence || tarea.prioridad) ? html`<p class="nota tarea__datos">
        ${app && html`<span><${IconoApp} app=${app} tam="xs" />${app.nombre}</span>`}
        ${tarea.vence && html`<span class=${vencida ? "texto-critico" : ""}>${vencida ? `venció ${vence(tarea.vence)}` : vence(tarea.vence)}</span>`}
        ${tarea.prioridad ? html`<span class="tarea__importante"><${Icono} nombre="bandera" />importante</span>` : null}</p>` : null}</div>
    <${BotonMenu} etiqueta=${`Opciones de «${tarea.titulo}»`} opciones=${() => [
      { texto: "Editar", icono: "nota", hacer: () => setEditando(true) },
      !hecha && tarea.vence !== hoyIso(1) && { texto: "Dejar para mañana", icono: "calendario", hacer: () => pedir("PATCH", { vence: hoyIso(1) }) },
      !hecha && { texto: tarea.prioridad ? "Ya no es importante" : "Marcar como importante", icono: "bandera", hacer: () => pedir("PATCH", { prioridad: tarea.prioridad ? 0 : 1 }) },
      null,
      { texto: "Borrar", icono: "papelera", peligro: true, hacer: borrar },
    ]} />
    ${editando && html`<${Editar} tarea=${tarea} alCerrar=${() => setEditando(false)} />`}
  </li>`;
}

function repartirPorFecha(lista) {
  const hoy = hoyIso(), semana = hoyIso(7);
  const abiertos = lista.filter((t) => !t.hecho);
  return [
    ["Vencidos", abiertos.filter((t) => t.vence && t.vence < hoy)],
    ["Hoy", abiertos.filter((t) => t.vence === hoy)],
    ["Esta semana", abiertos.filter((t) => t.vence > hoy && t.vence <= semana)],
    ["Más adelante", abiertos.filter((t) => t.vence > semana)],
    ["Sin fecha", abiertos.filter((t) => !t.vence).sort((a, b) => b.prioridad - a.prioridad || b.id - a.id)],
  ].filter(([, tareas]) => tareas.length);
}

export function Apuntados({ app = null }) {
  const { pendientesVersion } = useEstado();
  const [todos, setTodos] = useState(null);
  useEffect(() => {
    let vivo = true;
    api("/api/pendientes").then((d) => vivo && setTodos(d.pendientes)).catch(() => vivo && setTodos((antes) => antes || []));
    return () => { vivo = false; };
  }, [pendientesVersion]);
  const lista = useMemo(() => (todos || []).filter((t) => !app || t.app === app), [todos, app]);
  if (!todos) return html`<p class="cargando">Leyendo tus pendientes…</p>`;
  const grupos = repartirPorFecha(lista);
  const hechos = lista.filter((t) => t.hecho).sort((a, b) => b.hecho - a.hecho);
  const tareas = (t) => html`<ul class="lista">${t.map((x) => html`<${Tarea} key=${x.id} tarea=${x} conApp=${!app} />`)}</ul>`;
  if (app) return grupos.length ? tareas(grupos.flatMap(([, t]) => t)) : html`<p class="nota">Nada apuntado de esta app.</p>`;
  return html`${!grupos.length && html`<${Vacio} titulo="No tienes nada apuntado.">Lo que escribas arriba sale aquí, ordenado por fecha.<//>`}
    ${grupos.map(([titulo, t]) => html`<div class="grupo" key=${titulo}><h3 class=${titulo === "Vencidos" ? "texto-critico" : ""}>${titulo}</h3>${tareas(t)}</div>`)}
    ${hechos.length > 0 && html`<details class="plegable"><summary>Hechos en los últimos 30 días (${hechos.length})</summary>${tareas(hechos)}</details>`}`;
}

export function Pendientes() {
  const { datos } = useEstado();
  // Lo que apuntas tú con fecha también avisa en el inicio; aquí ya está en su columna.
  const detectados = datos.atencion.filter((a) => a.categoria !== "pendiente");
  const avisos = importantes(detectados);
  const menores = detectados.filter((a) => a.nivel === "info");
  const mudos = datos.silenciados.length;
  const { abiertos } = datos.pendientes;
  const cuantos = [avisos.length && plural(avisos.length, "aviso importante", "avisos importantes"), abiertos && `${plural(abiertos, "cosa apuntada", "cosas apuntadas")} por ti`];
  return html`<div class="pagina">
    <${Cabecera} titulo="Pendientes">${cuantos.some(Boolean) ? `${listaY(cuantos)}.` : "Todo hecho."}<//>
    <div class="dos">
      <section><h2>Detectados por Timón</h2>
        ${avisos.length ? html`<${ListaAvisos} avisos=${avisos} />` : html`<p class="nota">Nada importante ahora.</p>`}
        ${menores.length > 0 && html`<details class="plegable" open=${!avisos.length}><summary>Para cuando tengas un rato (${menores.length})</summary><${ListaAvisos} avisos=${menores} /></details>`}
        ${mudos > 0 && html`<p><button type="button" class="ver-mas" onClick=${() => cambiar({ verSilenciados: true })}>Ver ${plural(mudos, "aviso silenciado", "avisos silenciados")}</button></p>`}
      </section>
      <section><h2>Apuntados por ti</h2><${Anotador} /><${Apuntados} /></section>
    </div>
  </div>`;
}
