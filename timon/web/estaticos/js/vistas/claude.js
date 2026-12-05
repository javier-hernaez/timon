// Claude: los encargos a Claude Code de este equipo y la conversación de cada uno, en directo.
import { html, useEffect, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, cargarClaude, ir, useEstado } from "../almacen.js";
import { BotonAccion, Monograma, Tiempo, Vacio, appPorId, confirmar, useAccion } from "../componentes/comun.js";
import { AvisoClaveClaude, CampoClaveClaude, Formato, SelectorModo, pedirAClaude, puedeEncargar, trasEncargar } from "../componentes/claude.js";
import { duracion } from "../formato.js";

export const ESTADOS = {
  en_cola: { texto: "En cola", tono: "info" },
  trabajando: { texto: "Trabajando", tono: "info" },
  hecho: { texto: "Terminado", tono: "ok" },
  fallo: { texto: "No terminó", tono: "critico" },
  cancelado: { texto: "Parado", tono: "" },
  interrumpido: { texto: "Interrumpido", tono: "aviso" },
};

function EstadoEncargo({ estado }) {
  const e = ESTADOS[estado] || { texto: estado, tono: "" };
  return html`<span class=${`chip ${e.tono ? "chip--" + e.tono : ""}`}>
    ${estado === "trabajando" && html`<${Icono} nombre="actualizar" clase="girando" />`}${e.texto}</span>`;
}

function Lista({ encargos, actual }) {
  if (!encargos.length) {
    return html`<${Vacio} titulo="Aún no le has pedido nada">
      Usa «Pedir a Claude» en cualquier aviso, app o repo, o el botón de arriba.
    <//>`;
  }
  return html`<ul class="encargos" aria-label="Encargos">
    ${encargos.map((e) => {
      const app = appPorId(e.app);
      return html`<li key=${e.id}>
        <a class="encargo" href=${`/claude/${e.id}`} aria-current=${actual === e.id ? "true" : undefined}
          onClick=${(ev) => { ev.preventDefault(); ir(`/claude/${e.id}`); }}>
          <${Monograma} app=${app} tamano="s" />
          <span class="encargo__titulo">${e.titulo}</span>
          <span class="encargo__meta"><${EstadoEncargo} estado=${e.estado} /><${Tiempo} ts=${e.actualizado} /></span>
        </a>
      </li>`;
    })}
  </ul>`;
}

function Paso({ paso }) {
  const [abierto, setAbierto] = useState(false);
  const detalle = paso.detalle || {};
  switch (paso.tipo) {
    case "tu":
      return html`<div class="paso paso--tu">
        <div class="paso__burbuja">
          <${Formato} texto=${paso.texto} />
          ${detalle.contexto && html`<details class="paso__contexto"><summary>Lo que le pasó Timón</summary><${Formato} texto=${detalle.contexto} /></details>`}
        </div>
        ${detalle.modo && html`<span class="paso__modo">${detalle.modo === "mirar" ? "Solo mirar" : "Arreglar"}</span>`}
      </div>`;
    case "claude":
      return html`<div class="paso paso--claude"><span class="paso__autor"><${Icono} nombre="claude" /></span><${Formato} texto=${paso.texto} /></div>`;
    case "herramienta":
    case "fallo": {
      const extra = detalle.detalle;
      const fallo = paso.tipo === "fallo";
      return html`<div class=${`paso paso--herramienta ${fallo ? "paso--fallo" : ""}`}>
        <button type="button" class="paso__linea" aria-expanded=${extra ? (abierto ? "true" : "false") : undefined}
          disabled=${!extra} onClick=${() => setAbierto(!abierto)}>
          <${Icono} nombre=${fallo ? "aviso" : iconoHerramienta(detalle.herramienta)} />
          <span>${fallo ? `Falló: ${paso.texto}` : paso.texto}</span>
          ${extra && html`<${Icono} nombre="derecha" clase=${`paso__flecha ${abierto ? "paso__flecha--abierta" : ""}`} />`}
        </button>
        ${abierto && extra && html`<pre class="paso__detalle">${extra}</pre>`}
      </div>`;
    }
    case "denegado":
      return html`<div class="paso paso--nota paso--nota-aviso"><${Icono} nombre="aviso" />${paso.texto}</div>`;
    case "fin":
      return html`<div class="paso paso--nota paso--nota-ok"><${Icono} nombre="check" />${paso.texto}${detalle.turnos > 1 ? ` en ${detalle.turnos} pasos` : ""}</div>`;
    case "fin_fallo":
    case "fin_interrumpido":
    case "fin_cancelado":
    case "error":
      return html`<div class="paso paso--nota paso--nota-aviso"><${Icono} nombre="aviso" /><${Formato} texto=${paso.texto} /></div>`;
    default:
      return html`<div class="paso paso--nota"><${Icono} nombre="reloj" />${paso.texto}</div>`;
  }
}

function iconoHerramienta(nombre) {
  if (nombre === "Bash") return "registros";
  if (["Read", "Grep", "Glob"].includes(nombre)) return "buscar";
  if (["Edit", "Write", "MultiEdit", "NotebookEdit"].includes(nombre)) return "nota";
  if (["WebFetch", "WebSearch"].includes(nombre)) return "globo";
  if (nombre === "TodoWrite") return "pendientes";
  return "rayo";
}

function Seguir({ encargo, alEnviar }) {
  const { claude } = useEstado();
  const [texto, setTexto] = useState("");
  const [modo, setModo] = useState(encargo.modo);
  const [clave, setClave] = useState("");
  const [ocupado, lanzar] = useAccion();
  useEffect(() => setModo(encargo.modo), [encargo.id]);
  if (!encargo.sesion) return null;
  const enviar = (e) => {
    e.preventDefault();
    if (!texto.trim() || !puedeEncargar(claude)) return;
    lanzar("seguir", async () => {
      await trasEncargar(api(`/api/claude/${encargo.id}/seguir`, {
        metodo: "POST", cuerpo: { texto: texto.trim(), modo, clave_claude: clave || undefined },
      }));
      setTexto("");
      setClave("");
      alEnviar();
    });
  };
  return html`<form class="seguir" onSubmit=${enviar}>
    <textarea class="entrada claude-entrada" rows="2" value=${texto} onInput=${(e) => setTexto(e.target.value)} maxlength="8000"
      placeholder=${encargo.estado === "hecho" ? "¿Algo más? Por ejemplo: ahora súbelo y comprueba el CI" : "Dile cómo seguir"}
      aria-label="Mensaje para Claude" onKeyDown=${(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) enviar(e); }}></textarea>
    <${CampoClaveClaude} claude=${claude} valor=${clave} setValor=${setClave} />
    <${AvisoClaveClaude} claude=${claude} />
    <div class="seguir__pie">
      <${SelectorModo} modo=${modo} setModo=${setModo} />
      <${BotonAccion} tipo="submit" clase="boton--primario" icono="claude" ocupado=${ocupado === "seguir"} deshabilitado=${!texto.trim() || !puedeEncargar(claude)}>Enviar<//>
    </div>
  </form>`;
}

function Detalle({ id }) {
  const { claudeEvento } = useEstado();
  const [encargo, setEncargo] = useState(null);
  const [error, setError] = useState(null);
  const [ocupado, lanzar] = useAccion();
  const ultimo = useRef(0);
  const final = useRef(null);
  const pegado = useRef(true);

  const cargar = async (completo = false) => {
    try {
      const desde = completo ? "" : `?desde=${ultimo.current}`;
      const datos = await api(`/api/claude/${id}${desde}`);
      setError(null);
      setEncargo((previo) => {
        // Dos peticiones a la vez (el evento en directo y el envío) pueden traer los mismos pasos: se cuentan una vez.
        const vistos = new Set(datos.parcial && previo?.id === id ? previo.pasos.map((p) => p.id) : []);
        const pasos = datos.parcial && previo?.id === id ? [...previo.pasos, ...datos.pasos.filter((p) => !vistos.has(p.id))] : datos.pasos;
        if (pasos.length) ultimo.current = pasos[pasos.length - 1].id;
        return { ...datos, pasos };
      });
    } catch (e) {
      setError(e.message);
    }
  };

  useEffect(() => { ultimo.current = 0; setEncargo(null); cargar(true); }, [id]);
  useEffect(() => { if (claudeEvento?.id === id && encargo) cargar(); }, [claudeEvento]);
  useEffect(() => {
    const seguirAbajo = () => { pegado.current = window.innerHeight + window.scrollY >= document.body.scrollHeight - 160; };
    window.addEventListener("scroll", seguirAbajo, { passive: true });
    return () => window.removeEventListener("scroll", seguirAbajo);
  }, []);
  useEffect(() => { if (pegado.current) final.current?.scrollIntoView({ block: "end" }); }, [encargo?.pasos?.length]);

  if (error && !encargo) return html`<${Vacio} titulo="No se pudo abrir el encargo">${error}<//>`;
  if (!encargo) return html`<div class="cargando">Abriendo…</div>`;
  const app = appPorId(encargo.app);
  const abierto = encargo.estado === "trabajando" || encargo.estado === "en_cola";
  const parar = async () => {
    const ok = await confirmar({
      titulo: "Parar a Claude",
      texto: "Deja lo que esté haciendo a medias. Luego puedes pedirle que siga.",
      boton: "Parar", peligro: true,
    });
    if (ok) lanzar("parar", () => api(`/api/claude/${id}/cancelar`, { metodo: "POST" }).then(() => cargar()));
  };
  return html`<article class="conversacion" aria-label=${encargo.titulo}>
    <header class="conversacion__cabeza">
      <button type="button" class="boton boton--plano boton--pequeno solo-movil" onClick=${() => ir("/claude")}><${Icono} nombre="derecha" clase="girar-180" />Encargos</button>
      <div class="separado" style=${{ justifyContent: "flex-start", gap: "10px", flexWrap: "wrap" }}>
        ${app && html`<${Monograma} app=${app} tamano="s" />`}
        <h2 class="conversacion__titulo">${encargo.titulo}</h2>
      </div>
      <p class="conversacion__meta">
        <${EstadoEncargo} estado=${encargo.estado} />
        <span>${encargo.modo === "mirar" ? "Solo mirar" : "Arreglar"}</span>
        <span>Pedido <${Tiempo} ts=${encargo.creado} /></span>
        ${encargo.duracion > 0 && html`<span>${duracion(encargo.duracion)} trabajando</span>`}
        ${encargo.sesion && html`<span class="mono" title="Para seguir en la terminal: claude --resume ${encargo.sesion}">sesión ${encargo.sesion.slice(0, 8)}</span>`}
      </p>
    </header>
    <div class="pasos">
      ${encargo.pasos.map((p) => html`<${Paso} key=${p.id} paso=${p} />`)}
      ${abierto && html`<div class="paso paso--nota paso--trabajando">
        <${Icono} nombre="actualizar" clase="girando" />${encargo.estado === "en_cola" ? "Esperando a que Claude termine otro encargo…" : "Claude está trabajando…"}
        <${BotonAccion} clase="boton--pequeno" icono="parar" ocupado=${ocupado === "parar"} onClick=${parar}>Parar<//>
      </div>`}
      <div ref=${final}></div>
    </div>
    ${!abierto && html`<${Seguir} encargo=${encargo} alEnviar=${() => { cargar(); cargarClaude().catch(() => {}); }} />`}
  </article>`;
}

export function Claude() {
  const { ruta, encargos, claude, claudeEvento } = useEstado();
  useEffect(() => { cargarClaude().catch(() => {}); }, [claudeEvento?.estado, claudeEvento?.id]);
  const lista = encargos || [];
  const actual = ruta.encargo || null;
  return html`<div class=${`vista-claude ${actual ? "vista-claude--detalle" : ""}`}>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">Claude</h1>
        <p class="cabecera__texto">Encargos a Claude Code en este equipo: mira o arregla lo que falla y te cuenta qué ha hecho.</p>
      </div>
      <div class="cabecera__acciones">
        ${claude?.desbloqueo > 0 && html`<button type="button" class="boton boton--plano boton--pequeno" title="Pedir otra vez la clave de Claude en el próximo encargo"
          onClick=${() => api("/api/claude/bloquear", { metodo: "POST" }).then(() => cargarClaude())}><${Icono} nombre="candado" />Bloquear encargos</button>`}
        ${claude?.disponible
          ? html`<button type="button" class="boton boton--primario" onClick=${() => pedirAClaude({})}><${Icono} nombre="claude" />Nuevo encargo</button>`
          : claude && html`<span class="chip chip--aviso">No encuentro la orden claude en este equipo</span>`}
      </div>
    </header>
    <div class="claude-columnas">
      <aside class="claude-lista hoja"><${Lista} encargos=${lista} actual=${actual} /></aside>
      <section class="claude-detalle">
        ${actual ? html`<${Detalle} key=${actual} id=${actual} />` : html`<div class="hoja"><${Vacio} titulo="Elige un encargo">
          O pulsa «Pedir a Claude» en un aviso de Inicio: Claude recibe lo que Timón sabe del problema.<//></div>`}
      </section>
    </div>
  </div>`;
}
