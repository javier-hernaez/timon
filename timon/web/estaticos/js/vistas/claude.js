// Claude: los encargos a Claude Code de este equipo y la conversación de cada uno, en directo.
import { html, useEffect, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, appPorId, cargarClaude, useEstado } from "../almacen.js";
import { Enlace } from "../rutas.js";
import { CampoClave, ElegirModo, Formato, MODOS, PorQueNo, pedirAClaude, puedeEncargar, trasEncargar } from "../componentes/claude.js";
import { BotonAccion, Cabecera, IconoApp, Senal, Situacion, Tiempo, Vacio, confirmar, useAccion } from "../componentes/comun.js";
import { duracion } from "../formato.js";

const ESTADOS = {
  en_cola: ["En cola"], trabajando: ["Trabajando"], hecho: ["Terminado", "ok"], fallo: ["No terminó", "critico"],
  cancelado: ["Lo paraste"], interrumpido: ["Se interrumpió", "aviso"],
};

function Estado({ estado }) {
  const [texto, nivel] = ESTADOS[estado] || [estado];
  if (estado === "trabajando") return html`<span class="situacion"><${Icono} nombre="actualizar" clase="girando" /><span>${texto}</span></span>`;
  return html`<${Situacion} nivel=${nivel}>${texto}<//>`;
}

function Encargos({ lista, actual }) {
  return html`<ul class="encargos">${lista.map((e) => html`<li key=${e.id}>
    <${Enlace} a=${`/claude/${e.id}`} aria-current=${actual === e.id ? "page" : undefined}>
      <${IconoApp} app=${appPorId(e.app)} tam="s" otro="claude" />
      <span class="encargos__titulo">${e.titulo}</span>
      <span class="nota"><${Estado} estado=${e.estado} /> <${Tiempo} ts=${e.actualizado} /></span>
    <//></li>`)}</ul>`;
}

const ICONO_HERRAMIENTA = { Bash: "registros", Read: "detalles", Grep: "buscar", Glob: "buscar", Edit: "nota", Write: "nota", MultiEdit: "nota", NotebookEdit: "nota", WebFetch: "globo", WebSearch: "globo", TodoWrite: "pendientes" };

function Paso({ paso }) {
  const d = paso.detalle || {};
  switch (paso.tipo) {
    case "tu":
      return html`<div class="paso paso--tu"><${Formato} texto=${paso.texto} />
        ${d.contexto && html`<details class="plegable"><summary>Lo que le pasó Timón</summary><${Formato} texto=${d.contexto} /></details>`}
        ${d.modo && html`<p class="nota">${MODOS[d.modo]?.texto}</p>`}</div>`;
    case "claude":
      return html`<div class="paso"><${Formato} texto=${paso.texto} /></div>`;
    case "herramienta":
    case "fallo": {
      const fallo = paso.tipo === "fallo";
      const cabeza = html`${fallo ? html`<${Senal} nivel="aviso" />` : html`<${Icono} nombre=${ICONO_HERRAMIENTA[d.herramienta] || "rayo"} />`}<span>${fallo ? `Falló: ${paso.texto}` : paso.texto}</span>`;
      return d.detalle ? html`<details class="paso paso--hecho"><summary>${cabeza}</summary><pre>${d.detalle}</pre></details>` : html`<div class="paso paso--hecho">${cabeza}</div>`;
    }
    case "fin":
      return html`<div class="paso paso--nota"><${Senal} nivel="ok" /><span>${paso.texto}${d.turnos > 1 ? ` en ${d.turnos} pasos` : ""}</span></div>`;
    case "denegado":
    case "error":
    case "fin_fallo":
    case "fin_interrumpido":
    case "fin_cancelado":
      return html`<div class="paso paso--nota"><${Senal} nivel="aviso" /><${Formato} texto=${paso.texto} /></div>`;
    default:
      return html`<div class="paso paso--nota"><${Senal} /><span>${paso.texto}</span></div>`;
  }
}

function Seguir({ encargo, alEnviar }) {
  const { claude } = useEstado();
  const [texto, setTexto] = useState("");
  const [modo, setModo] = useState(encargo.modo);
  const [clave, setClave] = useState("");
  const [ocupado, lanzar] = useAccion();
  if (!encargo.sesion) return null;
  const enviar = (e) => {
    e.preventDefault();
    if (!texto.trim() || !puedeEncargar(claude)) return;
    lanzar("seguir", async () => {
      await trasEncargar(api(`/api/claude/${encargo.id}/seguir`, { metodo: "POST", cuerpo: { texto: texto.trim(), modo, clave_claude: clave || undefined } }));
      setTexto("");
      setClave("");
      alEnviar();
    });
  };
  return html`<form class="formulario seguir" onSubmit=${enviar}>
    <label class="etiquetado"><span>${encargo.estado === "hecho" ? "¿Algo más?" : "Dile cómo seguir"}</span>
      <textarea class="campo" rows="3" value=${texto} onInput=${(e) => setTexto(e.target.value)} maxlength="8000" placeholder="Ahora súbelo y comprueba que el CI pasa"
        onKeyDown=${(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) enviar(e); }}></textarea></label>
    <${ElegirModo} modo=${modo} alElegir=${setModo} />
    <${CampoClave} claude=${claude} valor=${clave} alCambiar=${setClave} /><${PorQueNo} claude=${claude} />
    <div><${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${ocupado} deshabilitado=${!texto.trim() || !puedeEncargar(claude)}>Enviar<//></div>
  </form>`;
}

function Conversacion({ id }) {
  const { claudeEvento } = useEstado();
  const [encargo, setEncargo] = useState(null);
  const [error, setError] = useState(null);
  const [ocupado, lanzar] = useAccion();
  const ultimo = useRef(0);
  const final = useRef(null);
  const abajo = useRef(false);

  const cargar = async (completo = false) => {
    try {
      const datos = await api(`/api/claude/${id}${completo ? "" : `?desde=${ultimo.current}`}`);
      setError(null);
      setEncargo((previo) => {
        // El evento en directo y el envío pueden traer los mismos pasos a la vez: se cuentan una vez.
        const vistos = new Set(datos.parcial && previo ? previo.pasos.map((p) => p.id) : []);
        const pasos = datos.parcial && previo ? [...previo.pasos, ...datos.pasos.filter((p) => !vistos.has(p.id))] : datos.pasos;
        ultimo.current = pasos.at(-1)?.id ?? 0;
        return { ...datos, pasos };
      });
    } catch (e) {
      setError(e.message);
    }
  };
  useEffect(() => { cargar(true); }, []);
  useEffect(() => { if (claudeEvento?.id === id && encargo) cargar(); }, [claudeEvento]);
  const abierto = encargo?.estado === "trabajando" || encargo?.estado === "en_cola";
  // Mientras trabaja se sigue lo último, salvo que se haya subido a leer.
  useEffect(() => {
    const mirar = () => { abajo.current = innerHeight + scrollY >= document.documentElement.scrollHeight - 180; };
    addEventListener("scroll", mirar, { passive: true });
    return () => removeEventListener("scroll", mirar);
  }, []);
  useEffect(() => { if (abierto && abajo.current) final.current?.scrollIntoView({ block: "end" }); }, [encargo?.pasos?.length]);

  if (error && !encargo) return html`<${Vacio} titulo="No se puede abrir este encargo.">${error}<//>`;
  if (!encargo) return html`<p class="cargando">Abriendo el encargo…</p>`;
  const parar = async () => {
    if (await confirmar({ titulo: "¿Parar a Claude?", texto: "Deja a medias lo que esté haciendo. Después puedes pedirle que siga.", boton: "Parar", peligro: true })) {
      lanzar("parar", () => api(`/api/claude/${id}/cancelar`, { metodo: "POST" }).then(() => cargar()));
    }
  };
  return html`<article>
    <header class="conversacion__cabeza">
      <h2>${encargo.titulo}</h2>
      <p class="nota"><${Estado} estado=${encargo.estado} />. Pedido <${Tiempo} ts=${encargo.creado} /> para ${encargo.modo === "mirar" ? "mirar sin tocar nada" : "arreglarlo"}${encargo.duracion > 0 ? `; ${duracion(encargo.duracion)} de trabajo` : ""}.</p>
      ${encargo.sesion && html`<p class="nota">En la terminal se sigue con <code>claude --resume ${encargo.sesion}</code></p>`}
    </header>
    <div class="pasos">${encargo.pasos.map((p) => html`<${Paso} key=${p.id} paso=${p} />`)}
      ${abierto && html`<div class="paso paso--nota"><${Icono} nombre="actualizar" clase="girando" /><span>${encargo.estado === "en_cola" ? "Espera a que Claude termine otro encargo…" : "Claude está trabajando…"}</span>
        <${BotonAccion} ocupado=${ocupado} onClick=${parar}>Parar<//></div>`}
      <div ref=${final}></div></div>
    ${!abierto && html`<${Seguir} encargo=${encargo} alEnviar=${() => cargar()} />`}
  </article>`;
}

export function Claude({ id }) {
  const { encargos, claude, claudeEvento } = useEstado();
  const actual = /^\d+$/.test(id || "") ? Number(id) : null;
  useEffect(() => { cargarClaude().catch(() => {}); }, [claudeEvento?.estado, claudeEvento?.id]);
  return html`<div class=${`pagina ${actual ? "pagina--conversacion" : ""}`}>
    <${Cabecera} titulo="Claude" acciones=${claude?.disponible && html`
      ${claude.desbloqueo > 0 && html`<${BotonAccion} icono="candado" title="Pedirá otra vez la clave de Claude" onClick=${() => api("/api/claude/bloquear", { metodo: "POST" }).then(cargarClaude)}>Bloquear encargos<//>`}
      <button type="button" class="boton boton--principal" onClick=${() => pedirAClaude()}>Nuevo encargo</button>`}>
      ${claude && !claude.disponible ? "No encuentro la orden claude en este equipo, así que no se le puede pedir nada." : "Mira o arregla lo que falla en este equipo y te cuenta qué ha hecho."}<//>
    ${!actual && !encargos?.length ? html`<section>${encargos ? html`<${Vacio} titulo="Aún no le has pedido nada.">Está en el menú de cualquier aviso, app o repo, y arriba en «Nuevo encargo».<//>` : html`<p class="cargando">Leyendo los encargos…</p>`}</section>`
    : html`<div class="conversaciones">
      <nav aria-label="Encargos"><${Encargos} lista=${encargos || []} actual=${actual} /></nav>
      <div class="conversacion">
        ${actual ? html`<${Enlace} a="/claude" class="ver-mas conversacion__volver"><${Icono} nombre="izquierda" />Todos los encargos<//><${Conversacion} key=${actual} id=${actual} />`
          : html`<p class="nota conversacion__elige">Elige un encargo para leerlo entero.</p>`}
      </div>
    </div>`}
  </div>`;
}
