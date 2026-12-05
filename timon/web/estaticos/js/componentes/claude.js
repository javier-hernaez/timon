// «Pedir a Claude»: el diálogo para encargarle algo, el botón de los avisos y el texto con formato.
import { html, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, cargarClaude, ir, useEstado } from "../almacen.js";
import { BotonAccion, Dialogo, appPorId, useAccion } from "./comun.js";

export const MODOS = [
  { id: "arreglar", texto: "Arreglar", nota: "Investiga y cambia lo que haga falta. Antes de algo delicado o irreversible lo frena su propio control de permisos." },
  { id: "mirar", texto: "Solo mirar", nota: "Investiga y te explica la causa y cómo lo arreglaría, sin tocar nada." },
];

export function claudeDisponible() {
  const { claude } = useEstado();
  return Boolean(claude?.disponible);
}

// objetivo: { aviso, app, repo, titulo }
export function pedirAClaude(objetivo = {}) {
  cambiar({ pedirClaude: objetivo });
}

export function SelectorModo({ modo, setModo }) {
  return html`<div class="pila" style=${{ gap: "8px" }}>
    <div class="filtros" role="radiogroup" aria-label="Qué puede hacer Claude">
      ${MODOS.map((m) => html`<button key=${m.id} type="button" role="radio" class="filtro" aria-checked=${modo === m.id ? "true" : "false"}
        aria-pressed=${modo === m.id ? "true" : "false"} onClick=${() => setModo(m.id)}>${m.texto}</button>`)}
    </div>
    <p class="texto-2 claude-modo">${MODOS.find((m) => m.id === modo).nota}</p>
  </div>`;
}

export function BotonClaude({ aviso, app, repo, pequeno = true, plano = false, texto = "Pedir a Claude" }) {
  const { claude } = useEstado();
  if (!claude?.disponible) return null;
  return html`<button type="button" class=${`boton ${pequeno ? "boton--pequeno" : ""} ${plano ? "boton--plano" : ""} boton--claude`}
    onClick=${() => pedirAClaude({ aviso: aviso?.id, titulo: aviso?.titulo, app: app?.id || aviso?.app, repo })}>
    <${Icono} nombre="claude" />${texto}</button>`;
}

export function DialogoClaude() {
  const { pedirClaude: objetivo, claude } = useEstado();
  const [texto, setTexto] = useState("");
  const [modo, setModo] = useState("arreglar");
  const [ocupado, lanzar] = useAccion();
  if (!objetivo) return null;
  const app = appPorId(objetivo.app);
  const cerrar = () => { cambiar({ pedirClaude: null }); setTexto(""); setModo("arreglar"); };
  const sinContexto = !objetivo.aviso;
  const enviar = (e) => {
    e.preventDefault();
    lanzar("enviar", async () => {
      const encargo = await api("/api/claude", {
        metodo: "POST",
        cuerpo: { texto: texto.trim(), modo, aviso: objetivo.aviso, app: objetivo.aviso ? undefined : objetivo.app, repo: objetivo.repo },
      });
      cerrar();
      cargarClaude().catch(() => {});
      ir(`/claude/${encargo.id}`);
      return encargo;
    }, { exito: claude?.trabajando ? "Encargo en cola: Claude está con otro." : "Encargo enviado a Claude." });
  };
  const sobre = objetivo.titulo || (objetivo.repo ? `el repo ${objetivo.repo}` : app ? app.nombre : null);
  return html`<${Dialogo} alCerrar=${cerrar} etiqueta="Pedir a Claude">
    <form class="pila" style=${{ gap: "16px" }} onSubmit=${enviar}>
      <div>
        <h2 class="dialogo__titulo separado" style=${{ justifyContent: "flex-start", gap: "8px" }}><${Icono} nombre="claude" clase="texto-senal" />Pedir a Claude</h2>
        <p class="dialogo__texto">${sobre
          ? html`Sobre <strong>${sobre}</strong>. Claude Code recibe lo que Timón sabe de esto y trabaja en este equipo.`
          : "Claude Code trabaja en este equipo, en la carpeta de proyectos, con sus instrucciones y su memoria."}</p>
      </div>
      <label class="pila" style=${{ gap: "6px" }}>
        <strong>${sinContexto ? "¿Qué quieres que haga?" : "¿Algo que deba saber? (opcional)"}</strong>
        <textarea class="entrada claude-entrada" rows="4" value=${texto} onInput=${(e) => setTexto(e.target.value)} autofocus
          required=${sinContexto} maxlength="8000"
          placeholder=${sinContexto ? "Por ejemplo: el contenedor de Carrete se reinicia cada noche, mira por qué" : "Por ejemplo: no toques la base de datos"}
          onKeyDown=${(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) enviar(e); }}></textarea>
      </label>
      <${SelectorModo} modo=${modo} setModo=${setModo} />
      ${claude && claude.aqui === false && html`<p class="dialogo__alerta">Estás entrando desde Internet: por seguridad, los encargos solo se aceptan desde casa o por Tailscale.</p>`}
      <div class="dialogo__botones" style=${{ marginTop: "4px" }}>
        <button type="button" class="boton boton--plano" onClick=${cerrar}>Cancelar</button>
        <${BotonAccion} tipo="submit" clase="boton--primario" icono="claude" ocupado=${ocupado === "enviar"}>${modo === "mirar" ? "Que lo mire" : "Que lo arregle"}<//>
      </div>
    </form>
  <//>`;
}

// ------------------------------------------------ texto con formato (Markdown sencillo, sin HTML crudo)
function enLinea(texto) {
  const partes = [];
  const patron = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\((https?:\/\/[^)\s]+)\)|https?:\/\/[^\s)]+)/g;
  let ultimo = 0;
  let m;
  while ((m = patron.exec(texto))) {
    if (m.index > ultimo) partes.push(texto.slice(ultimo, m.index));
    const trozo = m[0];
    if (trozo.startsWith("`")) partes.push(html`<code>${trozo.slice(1, -1)}</code>`);
    else if (trozo.startsWith("**")) partes.push(html`<strong>${trozo.slice(2, -2)}</strong>`);
    else if (trozo.startsWith("[")) partes.push(html`<a href=${m[2]} target="_blank" rel="noopener noreferrer">${trozo.slice(1, trozo.indexOf("]"))}</a>`);
    else partes.push(html`<a href=${trozo} target="_blank" rel="noopener noreferrer">${trozo}</a>`);
    ultimo = m.index + trozo.length;
  }
  if (ultimo < texto.length) partes.push(texto.slice(ultimo));
  return partes;
}

export function Formato({ texto }) {
  const lineas = (texto || "").replace(/\r/g, "").split("\n");
  const bloques = [];
  let i = 0;
  while (i < lineas.length) {
    const linea = lineas[i];
    if (linea.startsWith("```")) {
      const codigo = [];
      i++;
      while (i < lineas.length && !lineas[i].startsWith("```")) codigo.push(lineas[i++]);
      i++;
      bloques.push(html`<pre class="claude-codigo"><code>${codigo.join("\n")}</code></pre>`);
    } else if (/^\s*([-*]|\d+[.)])\s+/.test(linea)) {
      const ordenada = /^\s*\d/.test(linea);
      const items = [];
      while (i < lineas.length && /^\s*([-*]|\d+[.)])\s+/.test(lineas[i])) items.push(lineas[i++].replace(/^\s*([-*]|\d+[.)])\s+/, ""));
      bloques.push(ordenada
        ? html`<ol>${items.map((t) => html`<li>${enLinea(t)}</li>`)}</ol>`
        : html`<ul>${items.map((t) => html`<li>${enLinea(t)}</li>`)}</ul>`);
    } else if (/^#{1,4}\s/.test(linea)) {
      bloques.push(html`<p class="claude-titulo">${enLinea(linea.replace(/^#+\s/, ""))}</p>`);
      i++;
    } else if (/^\s*\|.*\|\s*$/.test(linea)) {
      const filas = [];
      while (i < lineas.length && /^\s*\|.*\|\s*$/.test(lineas[i])) filas.push(lineas[i++]);
      const celdas = filas.filter((f) => !/^\s*\|[\s:|-]+\|\s*$/.test(f)).map((f) => f.trim().slice(1, -1).split("|").map((c) => c.trim()));
      bloques.push(html`<div class="claude-tabla"><table>${celdas.map((fila, n) => html`<tr>${fila.map((c) => n === 0 ? html`<th>${enLinea(c)}</th>` : html`<td>${enLinea(c)}</td>`)}</tr>`)}</table></div>`);
    } else if (!linea.trim()) {
      i++;
    } else {
      const parrafo = [lineas[i++]];
      while (i < lineas.length && lineas[i].trim() && !/^(```|#{1,4}\s|\s*([-*]|\d+[.)])\s+|\s*\|)/.test(lineas[i])) parrafo.push(lineas[i++]);
      bloques.push(html`<p>${parrafo.flatMap((l, n) => n ? [html`<br />`, ...enLinea(l)] : enLinea(l))}</p>`);
    }
  }
  return html`<div class="claude-texto">${bloques}</div>`;
}
