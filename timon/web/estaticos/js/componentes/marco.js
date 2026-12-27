// El marco de la web: la barra de arriba, las pestañas del móvil, el aviso de «sin conexión» y los atajos de teclado.
import { html, useEffect } from "../preact.js";
import { DIBUJO_SIMBOLO, Icono, Simbolo } from "../iconos.js";
import { avisar, cambiar, comprobarTodo, estado, useEstado } from "../almacen.js";
import { Enlace, ir } from "../rutas.js";
import { importantes } from "./atencion.js";
import { Dialogo } from "./comun.js";
import { SECCIONES, tituloDe } from "./secciones.js";
import { hora } from "../formato.js";

const MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const EN_PESTANAS = ["inicio", "apps", "pendientes", "servidor"];
const buscar = () => cambiar({ buscando: true });

function Cuenta({ vista }) {
  const { datos, claude } = useEstado();
  if (vista === "pendientes") {
    const n = importantes(datos?.atencion || []).length;
    return n ? html`<span class="cuenta" aria-label=${`${n} importantes`}>${n}</span>` : null;
  }
  if (vista === "claude" && claude?.trabajando) return html`<${Icono} nombre="actualizar" clase="girando" />`;
  return null;
}

function Barra() {
  const { ruta } = useEstado();
  return html`<header class="barra"><div class="barra__dentro">
    <${Enlace} class="marca" a="/"><${Simbolo} /><span>Timón</span><//>
    <nav class="secciones" aria-label="Secciones">
      ${SECCIONES.map((s) => html`<${Enlace} key=${s.vista} a=${s.a} aria-current=${ruta.vista === s.vista ? "page" : undefined}>
        <span data-texto=${s.texto}>${s.texto}</span><${Cuenta} vista=${s.vista} /><//>`)}
    </nav>
    <button type="button" class="buscar" onClick=${buscar} aria-keyshortcuts=${MAC ? "Meta+K" : "Control+K"} aria-label="Abrir o buscar"><${Icono} nombre="buscar" /><span>Abrir o buscar</span><kbd>${MAC ? "Cmd" : "Ctrl"} K</kbd></button>
    <${Enlace} class="boton boton--icono boton--plano barra__ajustes" a="/ajustes" aria-label="Ajustes" title="Ajustes" aria-current=${ruta.vista === "ajustes" ? "page" : undefined}><${Icono} nombre="ajustes" /><//>
  </div></header>`;
}

function Pestanas() {
  const { ruta, claude } = useEstado();
  const enMas = !EN_PESTANAS.includes(ruta.vista);
  return html`<nav class="pestanas" aria-label="Secciones">
    ${SECCIONES.filter((s) => EN_PESTANAS.includes(s.vista)).sort((a, b) => EN_PESTANAS.indexOf(a.vista) - EN_PESTANAS.indexOf(b.vista)).map((s) => html`<${Enlace} key=${s.vista} a=${s.a} aria-current=${ruta.vista === s.vista ? "page" : undefined}>
      <${Icono} nombre=${s.icono} />${s.texto}<${Cuenta} vista=${s.vista} /><//>`)}
    <button type="button" aria-current=${enMas ? "page" : undefined} aria-haspopup="dialog" onClick=${() => cambiar({ mas: true })}><${Icono} nombre=${claude?.trabajando ? "actualizar" : "mas"} clase=${claude?.trabajando ? "girando" : ""} />Más</button>
  </nav>`;
}

function MasSecciones() {
  const { mas } = useEstado();
  if (!mas) return null;
  const cerrar = () => cambiar({ mas: false });
  const resto = [...SECCIONES.filter((s) => !EN_PESTANAS.includes(s.vista)), { vista: "ajustes", a: "/ajustes", texto: "Ajustes", icono: "ajustes" }];
  return html`<${Dialogo} titulo="Más" clase="dialogo--hoja" alCerrar=${cerrar}>
    <nav class="mas-secciones" aria-label="Más secciones">${resto.map((s) => html`<${Enlace} key=${s.vista} a=${s.a} onClick=${cerrar}><${Icono} nombre=${s.icono} />${s.texto}<${Cuenta} vista=${s.vista} /><//>`)}</nav>
  <//>`;
}

function SinConexion() {
  const { conectado, sinConexionDesde, reloj } = useEstado();
  // Un corte de unos segundos (al reiniciar Timón, por ejemplo) no merece un aviso.
  useEffect(() => {
    if (conectado !== false) return undefined;
    const espera = setTimeout(() => cambiar({ reloj: Date.now() }), 8200);
    return () => clearTimeout(espera);
  }, [conectado, sinConexionDesde]);
  if (conectado !== false || !sinConexionDesde || reloj - sinConexionDesde < 8000) return null;
  return html`<p class="sin-conexion" role="status">Sin conexión con Timón desde las ${hora(sinConexionDesde / 1000)}. Lo que ves es lo último que se supo; se reconecta solo.</p>`;
}

function useTitulo() {
  const { ruta, datos } = useEstado();
  const graves = (datos?.atencion || []).filter((a) => a.nivel === "critico").length;
  const titulo = tituloDe(ruta, datos);
  useEffect(() => { document.title = `${graves ? `(${graves}) ` : ""}Timón${titulo ? `: ${titulo}` : ""}`; }, [titulo, graves]);
  useEffect(() => {
    const punto = graves ? `<circle cx="50" cy="14" r="12" fill="#e2392b" stroke="#fff" stroke-width="4"/>` : "";
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><clipPath id="f"><rect width="64" height="64" rx="15"/></clipPath><g clip-path="url(#f)">${DIBUJO_SIMBOLO}</g>${punto}</svg>`;
    document.querySelector("link[rel=icon]").href = `data:image/svg+xml,${encodeURIComponent(svg)}`;
  }, [graves > 0]);
}

function useAtajos() {
  useEffect(() => {
    let trasG = 0;
    const tecla = (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!document.querySelector("dialog[open]:not(.dialogo--buscar)")) cambiar({ buscando: !estado.buscando });
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input, textarea, select, dialog, [role=menu], [contenteditable]")) return;
      if (Date.now() - trasG < 1200) {
        trasG = 0;
        const seccion = SECCIONES.find((s) => s.tecla === e.key);
        if (seccion) { e.preventDefault(); ir(seccion.a); }
        return;
      }
      if (e.key === "g") trasG = Date.now();
      else if (e.key === "/") { e.preventDefault(); buscar(); }
      else if (e.key === "?") ir("/ajustes#teclado");
      else if (e.key === "r") comprobarTodo().catch((error) => avisar(error.message, { tono: "critico" }));
      else if (e.key === "n") { e.preventDefault(); ir("/pendientes#apuntar"); }
    };
    document.addEventListener("keydown", tecla);
    return () => document.removeEventListener("keydown", tecla);
  }, []);
}

export function Marco({ children }) {
  useTitulo();
  useAtajos();
  return html`<div class="marco">
    <a class="saltar" href="#contenido">Saltar al contenido</a>
    <${Barra} /><${SinConexion} />
    <main id="contenido">${children}</main>
    <${Pestanas} /><${MasSecciones} />
  </div>`;
}
