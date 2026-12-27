// Piezas que se usan en toda la web: icono de app, señales, botones, menú, diálogo y mensajes breves.
import { html, useCallback, useEffect, useLayoutEffect, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { avisar, cambiar, estado, quitarTostada, useEstado } from "../almacen.js";
import { Enlace } from "../rutas.js";
import { hace } from "../formato.js";

// ----------------------------------------------------------- icono y señales
// El icono que declara la propia app; si no tiene, sus iniciales sobre su color. Sin app, el dibujo de `otro`.
export function IconoApp({ app, tam = "m", otro = "detalles" }) {
  const clase = `icono-app icono-app--${tam}`;
  if (!app) return html`<span class=${`${clase} icono-app--sin`} aria-hidden="true"><${Icono} nombre=${otro} /></span>`;
  if (!app.icono) return html`<span class=${`${clase} icono-app--letras`} style=${{ "--color": app.color }} aria-hidden="true">${app.monograma}</span>`;
  return html`<span class=${`${clase} icono-app--${app.icono.forma}`} aria-hidden="true">
    <img src=${app.icono.url} alt="" decoding="async" draggable=${false} /></span>`;
}

// Lo que va bien no lleva señal: solo se marcan las excepciones, y siempre con forma además de color.
export function Senal({ nivel }) {
  if (nivel === "critico") {
    return html`<svg class="senal" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="8" fill="var(--rojo)" />
      <path d="M9 4.8v4.7" stroke="var(--papel)" stroke-width="2" stroke-linecap="round" /><circle cx="9" cy="12.7" r="1.2" fill="var(--papel)" /></svg>`;
  }
  if (nivel === "aviso") {
    return html`<svg class="senal" viewBox="0 0 18 18" aria-hidden="true"><path d="M9 1.9 16.9 16H1.1z" fill="var(--ambar-vivo)" stroke="var(--ambar)" stroke-width="1.3" stroke-linejoin="round" />
      <path d="M9 7v4" stroke="#0c2742" stroke-width="1.7" stroke-linecap="round" /><circle cx="9" cy="13.4" r="1" fill="#0c2742" /></svg>`;
  }
  if (nivel === "ok") {
    return html`<svg class="senal" viewBox="0 0 18 18" aria-hidden="true"><path d="m4 9.5 3.3 3.3L14 5.8" fill="none" stroke="var(--verde)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>`;
  }
  return html`<svg class="senal" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="3" fill="none" stroke="var(--tinta-2)" stroke-width="1.5" /></svg>`;
}

// Un estado escrito: con señal y color solo si hay algo que mirar.
export function Situacion({ nivel, children }) {
  return html`<span class=${`situacion ${nivel ? "situacion--" + nivel : ""}`}>${nivel && html`<${Senal} nivel=${nivel} />`}<span>${children}</span></span>`;
}

// Tiempo relativo que se refresca solo con el reloj general.
export function Tiempo({ ts }) {
  useEstado();
  if (!ts) return null;
  const fecha = new Date(ts * 1000);
  return html`<time datetime=${fecha.toISOString()} title=${fecha.toLocaleString("es-ES")}>${hace(ts)}</time>`;
}

// Lo alto de cada página: su título, una frase y lo que se puede hacer.
export function Cabecera({ titulo, icono, children, acciones }) {
  return html`<header class="cabecera">
    ${icono}
    <div class="cabecera__texto"><h1 tabindex="-1">${titulo}</h1>${children && html`<div class="cabecera__nota">${children}</div>`}</div>
    ${acciones && html`<div class="cabecera__acciones">${acciones}</div>`}
  </header>`;
}

export function Vacio({ titulo, children }) {
  return html`<div class="vacio"><p><strong>${titulo}</strong></p>${children && html`<p>${children}</p>`}</div>`;
}

// Botones que eligen una cosa entre varias: periodo, filtro, tema…
export function Opciones({ etiqueta, valor, opciones, alElegir }) {
  return html`<div class="opciones" role="group" aria-label=${etiqueta}>
    ${opciones.map(([v, texto]) => html`<button type="button" key=${v} aria-pressed=${valor === v ? "true" : "false"} onClick=${() => alElegir(v)}>${texto}</button>`)}
  </div>`;
}

// Las partes de una página, cada una con su dirección.
export function Partes({ etiqueta, partes }) {
  const nodo = useRef(null);
  const actual = partes.findIndex((p) => p.actual);
  // Si no caben todas, que se vea en cuál estás.
  useLayoutEffect(() => {
    const [caja, marca] = [nodo.current, nodo.current.children[actual]];
    if (marca) caja.scrollLeft += marca.getBoundingClientRect().left - caja.getBoundingClientRect().left - (caja.clientWidth - marca.offsetWidth) / 2;
  }, [actual]);
  return html`<nav class="partes" aria-label=${etiqueta} ref=${nodo}>
    ${partes.map((p) => html`<${Enlace} key=${p.a} a=${p.a} aria-current=${p.actual ? "page" : undefined}>
      <span data-texto=${p.texto}>${p.texto}</span>${p.cuenta ? html`<span class="cuenta">${p.cuenta}</span>` : null}<//>`)}
  </nav>`;
}

// ------------------------------------------------------------------ acciones
// Ejecuta algo que tarda: marca que está en marcha y avisa de cómo ha ido.
export function useAccion() {
  const [ocupado, setOcupado] = useState(null);
  const lanzar = useCallback(async (clave, funcion, { exito } = {}) => {
    setOcupado(clave);
    try {
      const resultado = await funcion();
      if (exito) avisar(typeof exito === "function" ? exito(resultado) : exito);
      return resultado;
    } catch (error) {
      if (error.name !== "AbortError") avisar(error.message || "No ha salido bien. Prueba otra vez.", { tono: "critico" });
      return undefined;
    } finally {
      setOcupado(null);
    }
  }, []);
  return [ocupado, lanzar];
}

export function BotonAccion({ icono, children, ocupado, clase = "", tipo = "button", deshabilitado, ...resto }) {
  return html`<button ...${resto} type=${tipo} class=${`boton ${clase}`} disabled=${ocupado || deshabilitado} aria-busy=${ocupado ? "true" : undefined}>
    ${(icono || ocupado) && html`<${Icono} nombre=${ocupado ? "actualizar" : icono} clase=${ocupado ? "girando" : ""} />`}${children}
  </button>`;
}

export async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    avisar("Copiado.");
  } catch {
    avisar("El navegador no deja copiar desde aquí. Selecciónalo a mano.", { tono: "critico" });
  }
}

// ---------------------------------------------------------------------- menú
// Solo hay un menú abierto a la vez. Sus opciones son datos: { texto, icono, hacer, peligro }, o null para separar.
let numeroMenu = 0;

export function abrirMenu(ancla, opciones, titulo) {
  const nodo = ancla instanceof Element ? ancla : null;
  if (nodo && estado.menu?.nodo === nodo) return cerrarMenu(true); // el mismo botón lo abre y lo cierra
  const sigue = nodo || document.elementFromPoint(ancla.x, ancla.y) || document.body;
  const { left, top } = sigue.getBoundingClientRect();
  const punto = nodo ? null : [ancla.x - left, ancla.y - top];
  cambiar({ menu: { clave: ++numeroMenu, nodo, sigue, punto, titulo, opciones, vuelta: nodo || document.activeElement } });
}

function cerrarMenu(devolverFoco) {
  const { menu } = estado;
  if (!menu) return;
  cambiar({ menu: null });
  if (devolverFoco) menu.vuelta?.focus?.({ preventScroll: true });
}

function Menu({ menu }) {
  const raiz = useRef(null);
  // Debajo del botón y alineado con su borde derecho; si no cabe, hacia donde quepa. Dice si el botón sigue a la vista.
  const colocar = () => {
    const caja = menu.sigue.getBoundingClientRect();
    const [izq, arriba, abajo] = menu.punto ? [caja.left + menu.punto[0], caja.top + menu.punto[1], caja.top + menu.punto[1]] : [caja.left, caja.top, caja.bottom];
    const { offsetWidth: ancho, offsetHeight: alto, style } = raiz.current;
    const x = menu.nodo ? caja.right - ancho : izq;
    const y = abajo + 6 + alto > innerHeight - 8 && arriba - 6 - alto > 8 ? arriba - 6 - alto : abajo + 6;
    style.left = `${Math.max(8, Math.min(x, innerWidth - ancho - 8))}px`;
    style.top = `${Math.max(8, Math.min(y, innerHeight - alto - 8))}px`;
    const tope = document.querySelector(".barra")?.getBoundingClientRect().bottom ?? 0;
    return menu.sigue.isConnected && abajo > tope && arriba < innerHeight;
  };
  useLayoutEffect(() => {
    colocar();
    raiz.current.querySelector("[role=menuitem]")?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    const dentro = (e) => e.target instanceof Node && raiz.current?.contains(e.target);
    const enSuBoton = (e) => menu.nodo?.matches("[aria-haspopup]") && menu.nodo.contains(e.target);
    const fuera = (e) => { if (!dentro(e) && !enSuBoton(e)) cerrarMenu(false); };
    // Si la página se mueve, el menú va con su botón: cerrarlo por unos píxeles de inercia es quitárselo de la mano a quien lo acaba de abrir.
    const mover = (e) => { if (raiz.current && !dentro(e) && !colocar()) cerrarMenu(false); };
    document.addEventListener("pointerdown", fuera, true);
    window.addEventListener("scroll", mover, true);
    window.addEventListener("resize", mover);
    return () => {
      document.removeEventListener("pointerdown", fuera, true);
      window.removeEventListener("scroll", mover, true);
      window.removeEventListener("resize", mover);
    };
  }, []);
  const tecla = (e) => {
    const lista = [...raiz.current.querySelectorAll("[role=menuitem]")];
    const actual = lista.indexOf(document.activeElement);
    const destino = { ArrowDown: actual + 1, ArrowUp: actual - 1 + (actual < 0 ? 1 : 0), Home: 0, End: lista.length - 1 }[e.key];
    if (destino !== undefined) {
      e.preventDefault();
      lista[(destino + lista.length) % lista.length].focus();
    } else if (e.key === "Escape" || e.key === "Tab") {
      e.preventDefault();
      cerrarMenu(true);
    } else if (e.key.length === 1) {
      const letra = e.key.toLowerCase();
      lista.find((n, i) => i > actual && n.textContent.trim().toLowerCase().startsWith(letra))?.focus();
    }
  };
  return html`<div class="menu" role="menu" aria-label=${menu.titulo || "Opciones"} ref=${raiz} onKeyDown=${tecla} onContextMenu=${(e) => e.preventDefault()}>
    ${menu.opciones.map((o, i) => o
      ? html`<button type="button" key=${i} role="menuitem" tabindex="-1" class=${o.peligro ? "menu__peligro" : undefined} onClick=${() => { cerrarMenu(true); o.hacer(); }}>
          <${Icono} nombre=${o.icono} />${o.texto}</button>`
      : html`<hr key=${i} />`)}
  </div>`;
}

export function MenuFlotante() {
  const { menu } = useEstado();
  return menu ? html`<${Menu} key=${menu.clave} menu=${menu} />` : null;
}

// Separadores solo entre dos opciones: ni al principio, ni al final, ni dobles.
export function opcionesLimpias(opciones) {
  return opciones.filter((o) => o !== false && o !== undefined)
    .filter((o, i, lista) => o || (lista.slice(0, i).some(Boolean) && lista[i + 1]));
}

export function BotonMenu({ etiqueta, opciones, clase = "" }) {
  const { menu } = useEstado();
  const nodo = useRef(null);
  return html`<button type="button" ref=${nodo} class=${`boton boton--icono boton--plano ${clase}`} aria-label=${etiqueta} title=${etiqueta}
    aria-haspopup="menu" aria-expanded=${menu && menu.nodo === nodo.current ? "true" : "false"}
    onClick=${(e) => { e.stopPropagation(); abrirMenu(nodo.current, opcionesLimpias(opciones()), etiqueta); }}><${Icono} nombre="mas" /></button>`;
}

// ------------------------------------------------------------------- diálogo
export function Dialogo({ titulo, children, alCerrar, clase = "", oculto = false }) {
  const nodo = useRef(null);
  const enFondo = useRef(false);
  useEffect(() => {
    const dialogo = nodo.current;
    dialogo.showModal();
    return () => dialogo.close(); // el navegador devuelve el foco a donde estaba
  }, []);
  return html`<dialog class=${`dialogo ${clase}`} ref=${nodo} aria-label=${titulo}
    onCancel=${(e) => { e.preventDefault(); alCerrar(); }}
    onPointerDown=${(e) => { enFondo.current = e.target === nodo.current; }}
    onClick=${(e) => { if (enFondo.current && e.target === nodo.current) alCerrar(); }}>
    <div class="dialogo__dentro">
      ${!oculto && html`<header class="dialogo__cabeza"><h2>${titulo}</h2>
        <button type="button" class="boton boton--icono boton--plano" aria-label="Cerrar" onClick=${alCerrar}><${Icono} nombre="cerrar" /></button></header>`}
      ${children}
    </div>
  </dialog>`;
}

let responder = null;

// Pregunta antes de hacer algo: devuelve una promesa con true o false.
export function confirmar(pregunta) {
  return new Promise((resolver) => {
    responder = resolver;
    cambiar({ pregunta });
  });
}

export function Confirmacion() {
  const { pregunta } = useEstado();
  if (!pregunta) return null;
  const contestar = (valor) => {
    cambiar({ pregunta: null });
    responder?.(valor);
    responder = null;
  };
  return html`<${Dialogo} titulo=${pregunta.titulo} alCerrar=${() => contestar(false)} clase="dialogo--pregunta">
    ${pregunta.texto && html`<p>${pregunta.texto}</p>`}
    ${pregunta.alerta && html`<p class="cuidado">${pregunta.alerta}</p>`}
    <div class="dialogo__pie">
      <button type="button" autofocus=${Boolean(pregunta.peligro)} class="boton" onClick=${() => contestar(false)}>Cancelar</button>
      <button type="button" autofocus=${!pregunta.peligro} class=${`boton ${pregunta.peligro ? "boton--peligro" : "boton--principal"}`} onClick=${() => contestar(true)}>${pregunta.boton}</button>
    </div>
  <//>`;
}

// ----------------------------------------------------------- mensajes breves
export function Tostadas() {
  const { tostadas } = useEstado();
  const nodo = useRef(null);
  useEffect(() => {
    // Encima de todo, también de un diálogo abierto: vuelve a entrar en la capa superior con cada mensaje.
    if (!nodo.current?.showPopover) return;
    if (nodo.current.matches(":popover-open")) nodo.current.hidePopover();
    if (tostadas.length) nodo.current.showPopover();
  }, [tostadas]);
  return html`<div class="tostadas" popover="manual" role="status" ref=${nodo}>
    ${tostadas.map((t) => html`<div key=${t.id} class=${`tostada ${t.tono === "critico" ? "tostada--critico" : ""}`}>
      <span>${t.texto}</span>
      ${t.accion && html`<button type="button" class="tostada__accion" onClick=${() => { t.accion.funcion(); quitarTostada(t.id); }}>${t.accion.texto}</button>`}
      <button type="button" class="tostada__cerrar" aria-label="Cerrar" onClick=${() => quitarTostada(t.id)}><${Icono} nombre="cerrar" /></button>
    </div>`)}
  </div>`;
}
