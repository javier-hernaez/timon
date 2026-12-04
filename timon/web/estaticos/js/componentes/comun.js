// Piezas reutilizables: indicadores, monogramas, gráficas, menús, diálogos y paneles.
import { html, useEffect, useRef, useState, useCallback } from "../preact.js";
import { Icono } from "../iconos.js";
import { estado, cambiar, avisar, quitarTostada, useEstado, ErrorApi } from "../almacen.js";
import { hace } from "../formato.js";

export const TEXTO_ESTADO = { ok: "Funciona", aviso: "Con avisos", caido: "Caída", sin_vigilar: "Sin vigilar", critico: "Problema" };

export function Punto({ estado: valor = "desconocido", etiqueta }) {
  return html`<span class=${`punto punto--${valor}`} role="img" aria-label=${etiqueta || TEXTO_ESTADO[valor] || valor}></span>`;
}

export function Monograma({ app, tamano = "" }) {
  if (!app) return html`<span class=${`monograma monograma--vacio ${tamano ? "monograma--" + tamano : ""}`} aria-hidden="true">·</span>`;
  return html`<span class=${`monograma ${tamano ? "monograma--" + tamano : ""}`} style=${{ "--color": app.color }} aria-hidden="true">${app.monograma}</span>`;
}

// Tiempo relativo que se refresca solo con el reloj global.
export function Tiempo({ ts, prefijo = "" }) {
  useEstado();
  if (!ts) return null;
  return html`<time datetime=${new Date(ts * 1000).toISOString()} title=${new Date(ts * 1000).toLocaleString("es-ES")}>${prefijo}${hace(ts)}</time>`;
}

export function Barras({ barras, fina = false }) {
  if (!barras) return null;
  const horas = Array.from({ length: 24 }, (_, i) => i);
  return html`<div class=${`barras ${fina ? "barras--fina" : ""}`} role="img" aria-label="Disponibilidad de las últimas 24 horas">
    ${horas.map((i) => {
      const b = barras[i];
      if (!b || !b.total) return html`<i key=${i} class="b-vacia" title="Sin datos"></i>`;
      const pct = (100 * b.ok) / b.total;
      const clase = pct >= 99.5 ? "" : pct >= 90 ? "b-media" : "b-mala";
      const hora = new Date(Date.now() - (23 - i) * 3600e3).getHours();
      return html`<i key=${i} class=${clase} title=${`${String(hora).padStart(2, "0")}:00 — ${pct.toFixed(pct === 100 ? 0 : 1)} %${b.ms ? `, ${b.ms} ms` : ""}`}></i>`;
    })}
  </div>`;
}

export function Grafica({ valores, max, color = "var(--info)", alto = 56, etiqueta }) {
  const limpios = (valores || []).map((v) => (v == null ? null : Number(v)));
  const presentes = limpios.filter((v) => v != null);
  if (presentes.length < 2) return html`<div class="medidor__vacio" style=${{ height: alto + "px" }}>La gráfica aparece cuando haya unos minutos de datos</div>`;
  const tope = max ?? (Math.max(...presentes) * 1.15 || 1);
  const ancho = 100;
  const paso = ancho / (limpios.length - 1);
  let d = "";
  let inicio = null;
  let ultimoX = 0;
  limpios.forEach((v, i) => {
    if (v == null) return;
    const x = i * paso;
    const y = alto - (Math.min(v, tope) / tope) * (alto - 2) - 1;
    d += `${inicio === null ? "M" : "L"}${x.toFixed(2)} ${y.toFixed(2)} `;
    if (inicio === null) inicio = x;
    ultimoX = x;
  });
  const area = `${d}L${ultimoX.toFixed(2)} ${alto} L${inicio.toFixed(2)} ${alto} Z`;
  return html`<svg class="grafica" viewBox=${`0 0 ${ancho} ${alto}`} preserveAspectRatio="none" style=${{ "--trazo": color, height: alto + "px" }}
    role="img" aria-label=${etiqueta || "Evolución"}>
    <path class="area" d=${area} /><path class="trazo" d=${d} />
  </svg>`;
}

export function Chip({ tono = "", icono, children, titulo, href }) {
  const contenido = html`${icono && html`<${Icono} nombre=${icono} />`}${children}`;
  if (href) return html`<a class=${`chip ${tono ? "chip--" + tono : ""}`} href=${href} target="_blank" rel="noopener" title=${titulo}>${contenido}</a>`;
  return html`<span class=${`chip ${tono ? "chip--" + tono : ""}`} title=${titulo}>${contenido}</span>`;
}

export function Vacio({ titulo, children }) {
  return html`<div class="vacio"><strong>${titulo}</strong>${children}</div>`;
}

// -------------------------------------------------------------- acciones
// Ejecuta una acción asíncrona mostrando que está en marcha y avisando del resultado.
export function useAccion() {
  const [ocupado, setOcupado] = useState(null);
  const lanzar = useCallback(async (clave, funcion, { exito, error: textoError } = {}) => {
    setOcupado(clave);
    try {
      const resultado = await funcion();
      if (exito) avisar(typeof exito === "function" ? exito(resultado) : exito);
      return resultado;
    } catch (error) {
      if (error.name !== "AbortError") avisar(textoError || error.message || "Algo ha fallado.", { tono: "critico" });
      return undefined;
    } finally {
      setOcupado(null);
    }
  }, []);
  return [ocupado, lanzar];
}

export function BotonAccion({ icono, children, ocupado, onClick, clase = "", titulo, tipo = "button", deshabilitado }) {
  return html`<button type=${tipo} class=${`boton ${clase}`} onClick=${onClick} disabled=${ocupado || deshabilitado} aria-busy=${ocupado ? "true" : undefined} title=${titulo}>
    ${icono && html`<${Icono} nombre=${ocupado ? "actualizar" : icono} clase=${ocupado ? "girando" : ""} />`}
    ${children}
  </button>`;
}

export async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    avisar("Copiado al portapapeles.");
  } catch {
    avisar("El navegador no deja copiar aquí; selecciónalo a mano.", { tono: "critico" });
  }
}

// ------------------------------------------------------------------ menú
export function Menu({ etiqueta = "Más acciones", icono = "mas", children, clase = "boton boton--plano boton--pequeno boton--icono" }) {
  const [abierto, setAbierto] = useState(false);
  const raiz = useRef(null);
  useEffect(() => {
    if (!abierto) return;
    const fuera = (e) => { if (!raiz.current?.contains(e.target)) setAbierto(false); };
    const tecla = (e) => { if (e.key === "Escape") { setAbierto(false); raiz.current?.querySelector("button")?.focus(); } };
    document.addEventListener("pointerdown", fuera);
    document.addEventListener("keydown", tecla);
    raiz.current?.querySelector(".menu__opcion")?.focus();
    return () => {
      document.removeEventListener("pointerdown", fuera);
      document.removeEventListener("keydown", tecla);
    };
  }, [abierto]);
  return html`<div class="menu-contenedor" ref=${raiz}>
    <button type="button" class=${clase} aria-haspopup="menu" aria-expanded=${abierto ? "true" : "false"} aria-label=${etiqueta} title=${etiqueta}
      onClick=${(e) => { e.stopPropagation(); setAbierto(!abierto); }}>
      <${Icono} nombre=${icono} />
    </button>
    ${abierto && html`<div class="menu" role="menu" onClick=${(e) => { e.stopPropagation(); setAbierto(false); }}>${children}</div>`}
  </div>`;
}

export function OpcionMenu({ icono, children, onClick, peligro = false }) {
  return html`<button type="button" role="menuitem" class=${`menu__opcion ${peligro ? "menu__opcion--peligro" : ""}`} onClick=${onClick}>
    ${icono && html`<${Icono} nombre=${icono} />`}${children}
  </button>`;
}

// ------------------------------------------------------ foco atrapado
const ENFOCABLES = 'a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';

export function useFocoAtrapado(activo, alCerrar) {
  const ref = useRef(null);
  useEffect(() => {
    if (!activo) return;
    const anterior = document.activeElement;
    const nodo = ref.current;
    // Si nada pide el foco, se lo damos al propio diálogo: así Tab empieza dentro sin pintar un anillo.
    const primero = nodo?.querySelector("[autofocus]");
    if (primero) primero.focus();
    else nodo?.focus({ preventScroll: true });
    const tecla = (e) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        alCerrar?.();
      } else if (e.key === "Tab" && nodo) {
        const lista = [...nodo.querySelectorAll(ENFOCABLES)].filter((n) => n.offsetParent !== null);
        if (!lista.length) return;
        const [a, z] = [lista[0], lista[lista.length - 1]];
        if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
        else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
      }
    };
    nodo?.addEventListener("keydown", tecla);
    document.body.style.overflow = "hidden";
    return () => {
      nodo?.removeEventListener("keydown", tecla);
      document.body.style.overflow = "";
      if (anterior && anterior.focus) anterior.focus();
    };
  }, [activo]);
  return ref;
}

export function Panel({ titulo, subtitulo, cabecera, enlaces, pestanas, children, alCerrar, etiqueta }) {
  const ref = useFocoAtrapado(true, alCerrar);
  return html`
    <div class="velo" onClick=${alCerrar}></div>
    <aside class="panel" role="dialog" aria-modal="true" aria-label=${etiqueta || titulo} ref=${ref} tabindex="-1" style=${{ outline: "none" }}>
      <header class="panel__cabeza">
        ${cabecera}
        <div class="panel__titulos">
          <h2 class="panel__titulo">${titulo}</h2>
          ${subtitulo && html`<p class="panel__sub">${subtitulo}</p>`}
          ${enlaces && html`<div class="panel__enlaces">${enlaces}</div>`}
        </div>
        <button type="button" class="boton boton--plano boton--icono" onClick=${alCerrar} aria-label="Cerrar"><${Icono} nombre="cerrar" /></button>
      </header>
      ${pestanas}
      <div class="panel__cuerpo">${children}</div>
    </aside>`;
}

export function Dialogo({ children, alCerrar, ancho = false, etiqueta, clase = "" }) {
  const ref = useFocoAtrapado(true, alCerrar);
  return html`
    <div class="velo velo--dialogo" onClick=${alCerrar}></div>
    <div class=${`dialogo ${ancho ? "dialogo--ancho" : ""} ${clase}`} role="dialog" aria-modal="true" aria-label=${etiqueta} ref=${ref} tabindex="-1" style=${{ outline: "none" }}>${children}</div>`;
}

// ------------------------------------------------------ confirmaciones
let resolverConfirmacion = null;
export function confirmar(opciones) {
  return new Promise((resolver) => {
    resolverConfirmacion = resolver;
    cambiar({ confirmacion: opciones });
  });
}

export function Confirmacion() {
  const { confirmacion } = useEstado();
  if (!confirmacion) return null;
  const responder = (valor) => {
    cambiar({ confirmacion: null });
    resolverConfirmacion?.(valor);
    resolverConfirmacion = null;
  };
  return html`<${Dialogo} alCerrar=${() => responder(false)} etiqueta=${confirmacion.titulo}>
    <h2 class="dialogo__titulo">${confirmacion.titulo}</h2>
    ${confirmacion.texto && html`<p class="dialogo__texto">${confirmacion.texto}</p>`}
    ${confirmacion.alerta && html`<p class="dialogo__alerta">${confirmacion.alerta}</p>`}
    <div class="dialogo__botones">
      <button type="button" class="boton boton--plano" onClick=${() => responder(false)}>Cancelar</button>
      <button type="button" autofocus class=${`boton ${confirmacion.peligro ? "boton--peligro" : "boton--primario"}`} onClick=${() => responder(true)}>${confirmacion.boton || "Aceptar"}</button>
    </div>
  <//>`;
}

export function Tostadas() {
  const { tostadas } = useEstado();
  return html`<div class="tostadas" role="status" aria-live="polite">
    ${tostadas.map((t) => html`<div key=${t.id} class=${`tostada ${t.tono === "critico" ? "tostada--critico" : ""}`}>
      <span>${t.texto}</span>
      ${t.accion && html`<button type="button" class="boton boton--pequeno" onClick=${() => { t.accion.funcion(); quitarTostada(t.id); }}>${t.accion.texto}</button>`}
      <button type="button" aria-label="Cerrar aviso" onClick=${() => quitarTostada(t.id)}><${Icono} nombre="cerrar" /></button>
    </div>`)}
  </div>`;
}

export function appPorId(id) {
  return estado.datos?.apps?.find((a) => a.id === id) || null;
}

export function esErrorDeSesion(error) {
  return error instanceof ErrorApi && error.estado === 401;
}
