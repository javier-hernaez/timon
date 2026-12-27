// «Pedir a Claude»: el diálogo para encargarle algo y el texto con formato de sus respuestas.
import { html, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, appPorId, cambiar, cargarClaude, useEstado } from "../almacen.js";
import { ir } from "../rutas.js";
import { BotonAccion, Dialogo, Opciones, useAccion } from "./comun.js";

export const MODOS = {
  arreglar: { texto: "Arreglar", nota: "Investiga y cambia lo que haga falta. Lo delicado o irreversible lo frena su propio control de permisos." },
  mirar: { texto: "Solo mirar", nota: "Busca la causa y te explica cómo lo arreglaría, sin tocar nada." },
};

// Los encargos piden una clave aparte, la que se crea en la terminal del equipo.
export function puedeEncargar(claude) {
  return Boolean(claude?.clave) && !claude?.bloqueado && claude?.aqui !== false;
}

export function PorQueNo({ claude }) {
  if (!claude || puedeEncargar(claude)) return null;
  if (claude.aqui === false) return html`<p class="cuidado">Estás entrando desde internet. Los encargos a Claude solo se aceptan desde casa o por Tailscale.</p>`;
  if (!claude.clave) return html`<p class="cuidado">Los encargos piden una clave propia, distinta de la contraseña de Timón. Créala en la terminal del equipo: <code>python3 -m timon clave-claude --generar</code></p>`;
  if (claude.bloqueado === "permanente") return html`<p class="cuidado">Los encargos están bloqueados por demasiados intentos con una clave mala. Pon una nueva en la terminal: <code>python3 -m timon clave-claude</code></p>`;
  return html`<p class="cuidado">Demasiados intentos con la clave de Claude. Prueba otra vez dentro de ${Math.max(1, Math.round(claude.bloqueado / 60))} min.</p>`;
}

// Pide la clave salvo que esta sesión la haya escrito hace poco.
export function CampoClave({ claude, valor, alCambiar }) {
  if (!puedeEncargar(claude) || claude.desbloqueo > 0) return null;
  return html`<label class="etiquetado"><span>Clave de Claude</span>
    <input type="text" name="usuario" autocomplete="username" value="claude" hidden readonly tabindex="-1" />
    <input class="campo" type="password" name="clave-claude" autocomplete="current-password" required maxlength="1024" value=${valor} onInput=${(e) => alCambiar(e.target.value)} />
    <small>Es la que se creó en la terminal, no la contraseña de Timón. Si te equivocas, se cierra la sesión.</small></label>`;
}

// Tras pedir algo (salga bien o mal) se vuelve a preguntar cómo está: cola, bloqueos, si sigue haciendo falta la clave.
export const trasEncargar = (promesa) => promesa.finally(() => cargarClaude().catch(() => {}));

// objetivo: { aviso, titulo, app, repo }
export const pedirAClaude = (objetivo = {}) => cambiar({ pedirClaude: objetivo });

export function ElegirModo({ modo, alElegir }) {
  return html`<div><${Opciones} etiqueta="Qué puede hacer" valor=${modo} alElegir=${alElegir} opciones=${Object.entries(MODOS).map(([id, m]) => [id, m.texto])} /><p class="nota">${MODOS[modo].nota}</p></div>`;
}

export function BotonClaude({ app, repo }) {
  const { claude } = useEstado();
  if (!claude?.disponible) return null;
  return html`<button type="button" class="boton" onClick=${() => pedirAClaude({ app: app?.id, repo })}><${Icono} nombre="claude" />Pedir a Claude</button>`;
}

function Pedir({ objetivo }) {
  const { claude } = useEstado();
  const [texto, setTexto] = useState("");
  const [modo, setModo] = useState("arreglar");
  const [clave, setClave] = useState("");
  const [ocupado, lanzar] = useAccion();
  const cerrar = () => cambiar({ pedirClaude: null });
  const sobre = objetivo.titulo || (objetivo.repo ? `el repo ${objetivo.repo}` : appPorId(objetivo.app)?.nombre);
  const enviar = (e) => {
    e.preventDefault();
    if (!puedeEncargar(claude)) return;
    lanzar("enviar", async () => {
      const encargo = await trasEncargar(api("/api/claude", { metodo: "POST", cuerpo: {
        texto: texto.trim(), modo, aviso: objetivo.aviso, app: objetivo.aviso ? undefined : objetivo.app, repo: objetivo.repo, clave_claude: clave || undefined } }));
      cerrar();
      ir(`/claude/${encargo.id}`);
    }, { exito: claude?.trabajando ? "En cola: Claude está con otro encargo." : "Encargo enviado." });
  };
  return html`<${Dialogo} titulo="Pedir a Claude" alCerrar=${cerrar}>
    <form class="formulario" onSubmit=${enviar}>
      <p>${sobre ? html`Sobre <strong>${sobre}</strong>. Claude Code recibe lo que Timón sabe de esto y trabaja en este equipo.` : "Claude Code trabaja en este equipo, en la carpeta de proyectos."}</p>
      <label class="etiquetado"><span>${objetivo.aviso ? "¿Algo que deba saber? (opcional)" : "¿Qué quieres que haga?"}</span>
        <textarea class="campo" rows="4" value=${texto} onInput=${(e) => setTexto(e.target.value)} autofocus required=${!objetivo.aviso} maxlength="8000"
          placeholder=${objetivo.aviso ? "No toques la base de datos" : "Se reinicia cada noche: mira por qué"} onKeyDown=${(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) e.currentTarget.form.requestSubmit(); }}></textarea></label>
      <${ElegirModo} modo=${modo} alElegir=${setModo} />
      <${CampoClave} claude=${claude} valor=${clave} alCambiar=${setClave} /><${PorQueNo} claude=${claude} />
      <div class="dialogo__pie"><button type="button" class="boton" onClick=${cerrar}>Cancelar</button>
        <${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${ocupado} deshabilitado=${!puedeEncargar(claude)}>Enviar encargo<//></div>
    </form>
  <//>`;
}

export function DialogoClaude() {
  const { pedirClaude } = useEstado();
  return pedirClaude ? html`<${Pedir} objetivo=${pedirClaude} />` : null;
}

// ------------------------------------------------ texto con formato (Markdown sencillo, sin HTML crudo)
const TROZOS = /`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\)|https?:\/\/[^\s)]+/g;

function enLinea(texto) {
  const partes = [];
  let ultimo = 0;
  for (const m of texto.matchAll(TROZOS)) {
    const trozo = m[0];
    partes.push(texto.slice(ultimo, m.index));
    if (trozo[0] === "`") partes.push(html`<code>${trozo.slice(1, -1)}</code>`);
    else if (trozo[0] === "*") partes.push(html`<strong>${trozo.slice(2, -2)}</strong>`);
    else {
      const [, nombre, destino] = trozo.match(/^\[([^\]]+)\]\((.+)\)$/) || [null, trozo, trozo];
      partes.push(html`<a href=${destino} target="_blank" rel="noopener noreferrer">${nombre}</a>`);
    }
    ultimo = m.index + trozo.length;
  }
  partes.push(texto.slice(ultimo));
  return partes;
}

const ES_LISTA = /^\s*([-*]|\d+[.)])\s+/;
const ES_TABLA = /^\s*\|.*\|\s*$/;
const ES_TITULO = /^#{1,4}\s/;

export function Formato({ texto }) {
  const lineas = (texto || "").replace(/\r/g, "").split("\n");
  const bloques = [];
  let i = 0;
  const mientras = (prueba) => { const trozo = []; while (i < lineas.length && prueba(lineas[i])) trozo.push(lineas[i++]); return trozo; };
  while (i < lineas.length) {
    const linea = lineas[i];
    if (linea.startsWith("```")) {
      i++;
      bloques.push(html`<pre><code>${mientras((l) => !l.startsWith("```")).join("\n")}</code></pre>`);
      i++;
    } else if (ES_LISTA.test(linea)) {
      const puntos = mientras((l) => ES_LISTA.test(l)).map((l) => html`<li>${enLinea(l.replace(ES_LISTA, ""))}</li>`);
      bloques.push(/^\s*\d/.test(linea) ? html`<ol>${puntos}</ol>` : html`<ul>${puntos}</ul>`);
    } else if (ES_TITULO.test(linea)) {
      bloques.push(html`<p><strong>${enLinea(linea.replace(ES_TITULO, ""))}</strong></p>`);
      i++;
    } else if (ES_TABLA.test(linea)) {
      const filas = mientras((l) => ES_TABLA.test(l)).filter((f) => !/^\s*\|[\s:|-]+\|\s*$/.test(f)).map((f) => f.trim().slice(1, -1).split("|"));
      bloques.push(html`<div class="ancho"><table>${filas.map((fila, n) => html`<tr>${fila.map((c) => n ? html`<td>${enLinea(c.trim())}</td>` : html`<th>${enLinea(c.trim())}</th>`)}</tr>`)}</table></div>`);
    } else if (!linea.trim()) {
      i++;
    } else {
      const parrafo = [lineas[i++], ...mientras((l) => l.trim() && !l.startsWith("```") && !ES_LISTA.test(l) && !ES_TABLA.test(l) && !ES_TITULO.test(l))];
      bloques.push(html`<p>${parrafo.flatMap((l, n) => (n ? [html`<br />`, ...enLinea(l)] : enLinea(l)))}</p>`);
    }
  }
  return html`<div class="prosa">${bloques}</div>`;
}
