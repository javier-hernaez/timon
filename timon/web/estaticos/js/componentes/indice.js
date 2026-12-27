// El índice: todas las apps con su icono, a un toque. Se abren ya con la sesión iniciada.
// Clic derecho o pulsación larga para lo demás; se pueden ordenar y quitar.
import { html, useEffect, useLayoutEffect, useRef, useState } from "../preact.js";
import { Icono } from "../iconos.js";
import { api, avisar, cambiar, estado, useEstado } from "../almacen.js";
import { ir, rutaApp } from "../rutas.js";
import { abrirRegistros, piezasDe, registrosDe, reiniciarApp } from "./acciones.js";
import { pedirAClaude } from "./claude.js";
import { IconoApp, Vacio, abrirMenu, opcionesLimpias } from "./comun.js";

const SUAVE = "cubic-bezier(.2, .8, .2, 1)";
const quieto = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// --------------------------------------------------------------- qué sale y dónde
// Las que se pueden abrir, en el orden elegido, y las que se han quitado del inicio.
export function repartir(apps, { orden = [], ocultas } = {}) {
  const abribles = apps.filter((a) => a.se_abre && !a.es_timon);
  const quitadas = new Set(Array.isArray(ocultas) ? ocultas : abribles.filter((a) => a.favorita === false).map((a) => a.id));
  const puesto = (a) => { const i = orden.indexOf(a.id); return i < 0 ? orden.length : i; };
  const lista = [...abribles].sort((a, b) => puesto(a) - puesto(b)); // las nuevas, al final y por su orden de siempre
  return { dentro: lista.filter((a) => !quitadas.has(a.id)), fuera: lista.filter((a) => quitadas.has(a.id)) };
}

async function guardar(dentro, fuera) {
  const preferencias = { orden: [...dentro, ...fuera], ocultas: fuera };
  cambiar({ preferencias: { ...estado.preferencias, ...preferencias } });
  try {
    await api("/api/preferencias", { metodo: "PUT", cuerpo: preferencias });
  } catch (error) {
    avisar(`No se ha guardado el orden: ${error.message}`, { tono: "critico" });
  }
}

export function ponerEnInicio(app, poner) {
  const { dentro, fuera } = repartir(estado.datos.apps, estado.preferencias);
  const ids = (lista) => lista.map((a) => a.id).filter((id) => id !== app.id);
  const antes = [dentro.map((a) => a.id), fuera.map((a) => a.id)];
  guardar(poner ? [...ids(dentro), app.id] : ids(dentro), poner ? ids(fuera) : [...ids(fuera), app.id]);
  avisar(poner ? `${app.nombre} vuelve a estar en el inicio.` : `${app.nombre} ya no sale en el inicio.`, { accion: { texto: "Deshacer", funcion: () => guardar(...antes) } });
}

export const estaEnInicio = (app) => repartir(estado.datos.apps, estado.preferencias).dentro.some((a) => a.id === app.id);

// ---------------------------------------------------------------------- abrir
const instalado = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

// Una app que solo escucha en el servidor no se puede abrir desde fuera de él.
export const fueraDeAlcance = (app) => app.solo_aqui && !estado.sesion?.local;

export function EnlaceApp({ app, children, ...resto }) {
  const direccion = `/abrir/${encodeURIComponent(app.id)}`;
  if (fueraDeAlcance(app)) return html`<a ...${resto} href=${direccion} onClick=${(e) => { resto.onClick?.(e); if (!e.defaultPrevented) { e.preventDefault(); ir(direccion); } }}>${children}</a>`;
  // Instalado como app, otra pestaña saldría del marco: se abre en el mismo sitio y se vuelve con «atrás».
  const misma = estado.preferencias.abrir === "misma" || instalado();
  return html`<a ...${resto} href=${direccion} target=${misma ? undefined : "_blank"} rel=${misma ? undefined : "noopener"}>${children}</a>`;
}

export function abrirApp(app) {
  const direccion = `/abrir/${encodeURIComponent(app.id)}`;
  if (fueraDeAlcance(app)) ir(direccion);
  else if (estado.preferencias.abrir === "misma" || instalado()) location.assign(direccion);
  else window.open(direccion, "_blank", "noopener");
}

export const opcionesDeApp = (app, alOrdenar) => opcionesLimpias([
  { texto: "Detalles", icono: "detalles", hacer: () => ir(rutaApp(app.id)) },
  Boolean(registrosDe(app)) && { texto: "Registros", icono: "registros", hacer: () => abrirRegistros(registrosDe(app)) },
  piezasDe(app).length > 0 && { texto: "Reiniciar", icono: "reiniciar", hacer: () => reiniciarApp(app) },
  estado.claude?.disponible && { texto: "Pedir a Claude", icono: "claude", hacer: () => pedirAClaude({ app: app.id }) },
  null,
  alOrdenar && { texto: "Ordenar apps", icono: "ordenar", hacer: alOrdenar },
  app.se_abre && (estaEnInicio(app)
    ? { texto: "Quitar del inicio", icono: "quitar", hacer: () => ponerEnInicio(app, false) }
    : { texto: "Poner en el inicio", icono: "añadir", hacer: () => ponerEnInicio(app, true) }),
]);

// -------------------------------------------------------------------- fichas
function Ficha({ app, alOrdenar }) {
  const espera = useRef(null);
  const desde = useRef([0, 0]);
  const mantenida = useRef(false);
  const ficha = useRef(null);
  const menu = (ancla) => abrirMenu(ancla, opcionesDeApp(app, alOrdenar), app.nombre);
  const soltar = () => clearTimeout(espera.current);
  useEffect(() => soltar, []);
  const gestos = {
    onPointerDown: (e) => {
      mantenida.current = false;
      if (e.pointerType === "mouse") return;
      desde.current = [e.clientX, e.clientY];
      soltar();
      espera.current = setTimeout(() => { mantenida.current = true; navigator.vibrate?.(8); menu(ficha.current); }, 480);
    },
    onPointerMove: (e) => { if (Math.hypot(e.clientX - desde.current[0], e.clientY - desde.current[1]) > 9) soltar(); },
    onPointerUp: soltar,
    onPointerCancel: soltar,
    onContextMenu: (e) => {
      e.preventDefault();
      soltar();
      if (mantenida.current) return; // ya lo ha abierto la pulsación larga
      if (e.pointerType === "touch") mantenida.current = true;
      menu(e.pointerType === "mouse" && e.clientX ? { x: e.clientX, y: e.clientY } : ficha.current);
    },
    onClick: (e) => { if (mantenida.current) { e.preventDefault(); mantenida.current = false; } },
  };
  const lejos = fueraDeAlcance(app);
  return html`<li class=${`ficha ${app.problema ? "ficha--mal" : ""}`} ref=${ficha}>
    <${EnlaceApp} app=${app} class="ficha__enlace" title=${app.descripcion || undefined} ...${gestos}>
      <${IconoApp} app=${app} tam="g" />
      <span class="ficha__nombre">${app.nombre}</span>
      ${app.problema ? html`<span class=${`ficha__estado ${app.estado === "cerrada" ? "ficha__estado--aviso" : ""}`}>${app.problema}</span>` : lejos ? html`<span class="ficha__estado ficha__estado--leve">solo en el servidor</span>` : null}
    <//>
    <button type="button" class="ficha__mas" aria-label=${`Opciones de ${app.nombre}`} aria-haspopup="menu" onClick=${(e) => menu(e.currentTarget)}><${Icono} nombre="mas" /></button>
  </li>`;
}

// ----------------------------------------------------------------- ordenarlas
function Ordenar({ apps, dentro, fuera, alTerminar }) {
  const [orden, setOrden] = useState(dentro.map((a) => a.id));
  const [quitadas, setQuitadas] = useState(fuera.map((a) => a.id));
  const [enMano, setEnMano] = useState(null);
  const [dicho, setDicho] = useState("");
  const raiz = useRef(null);
  const arrastre = useRef(null);
  const sitios = useRef(new Map());
  const enfocar = useRef(null);
  const app = (id) => apps.find((a) => a.id === id);
  const fichas = () => [...raiz.current.children];

  const cambiarOrden = (nuevo, nuevasQuitadas = quitadas) => {
    setOrden(nuevo);
    setQuitadas(nuevasQuitadas);
    if (!arrastre.current) guardar(nuevo, nuevasQuitadas);
  };
  const llevar = (id, destino) => {
    const resto = orden.filter((x) => x !== id);
    cambiarOrden([...resto.slice(0, destino), id, ...resto.slice(destino)]);
  };

  // Las demás se apartan con un movimiento corto; la que se lleva en la mano sigue al puntero.
  useLayoutEffect(() => {
    for (const li of fichas()) {
      const { id } = li.dataset;
      const antes = sitios.current.get(id);
      const ahora = [li.offsetLeft, li.offsetTop];
      if (antes && arrastre.current?.id !== id && !quieto() && (antes[0] !== ahora[0] || antes[1] !== ahora[1])) {
        li.animate([{ transform: `translate(${antes[0] - ahora[0]}px, ${antes[1] - ahora[1]}px)` }, { transform: "none" }], { duration: 240, easing: SUAVE });
      }
      sitios.current.set(id, ahora);
    }
    if (arrastre.current) seguir();
    if (enfocar.current) raiz.current.querySelector(`[data-id="${CSS.escape(enfocar.current)}"] button`)?.focus();
    enfocar.current = null;
  }, [orden]);

  const seguir = () => {
    const a = arrastre.current;
    const caja = raiz.current.getBoundingClientRect();
    a.izq = a.x - caja.left - a.dx;
    a.arriba = a.y - caja.top - a.dy;
    a.li.style.transform = `translate(${a.izq - a.li.offsetLeft}px, ${a.arriba - a.li.offsetTop}px) scale(1.06)`;
  };
  const coger = (e, id) => {
    if (e.button || !e.isPrimary) return;
    const li = e.currentTarget.closest("li");
    const caja = li.getBoundingClientRect();
    arrastre.current = { id, li, x: e.clientX, y: e.clientY, dx: e.clientX - caja.left, dy: e.clientY - caja.top };
    li.setPointerCapture(e.pointerId);
    setEnMano(id);
  };
  const mover = (e) => {
    const a = arrastre.current;
    if (!a) return;
    a.x = e.clientX;
    a.y = e.clientY;
    seguir();
    const distancia = (li) => Math.hypot(li.offsetLeft - a.izq, li.offsetTop - a.arriba);
    const lista = fichas();
    const destino = lista.reduce((mejor, li, i) => (distancia(li) < distancia(lista[mejor]) ? i : mejor), 0);
    if (destino !== orden.indexOf(a.id)) llevar(a.id, destino);
  };
  const dejar = () => {
    const a = arrastre.current;
    if (!a) return;
    arrastre.current = null;
    const { transform } = a.li.style;
    a.li.style.transform = "";
    if (!quieto()) a.li.animate([{ transform }, { transform: "none" }], { duration: 200, easing: SUAVE });
    setEnMano(null);
    guardar(orden, quitadas);
  };
  const teclas = (e, id) => {
    const lista = fichas();
    const columnas = lista.filter((li) => li.offsetTop === lista[0].offsetTop).length;
    const paso = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columnas, ArrowDown: columnas }[e.key];
    if (e.key === "Escape") return alTerminar();
    if (!paso) return undefined;
    e.preventDefault();
    const destino = Math.max(0, Math.min(orden.length - 1, orden.indexOf(id) + paso));
    enfocar.current = id;
    llevar(id, destino);
    setDicho(`${app(id).nombre}, puesto ${destino + 1} de ${orden.length}`);
    return undefined;
  };

  return html`<div>
    <div class="ordenar__barra"><p>Arrastra las apps para ordenarlas.</p><button type="button" class="boton boton--principal" onClick=${alTerminar}>Listo</button></div>
    <ul class="indice indice--ordenar" ref=${raiz}>
      ${orden.map((id, i) => html`<li key=${id} data-id=${id} class=${`ficha ${enMano === id ? "ficha--en-mano" : ""}`} onPointerMove=${mover} onPointerUp=${dejar} onPointerCancel=${dejar}>
        <button type="button" class="ficha__enlace" aria-label=${`${app(id).nombre}, puesto ${i + 1} de ${orden.length}. Muévela con las flechas.`}
          onPointerDown=${(e) => coger(e, id)} onKeyDown=${(e) => teclas(e, id)}>
          <${IconoApp} app=${app(id)} tam="g" /><span class="ficha__nombre">${app(id).nombre}</span>
        </button>
        <button type="button" class="ficha__quitar" aria-label=${`Quitar ${app(id).nombre} del inicio`} onClick=${() => cambiarOrden(orden.filter((x) => x !== id), [...quitadas, id])}><${Icono} nombre="quitar" /></button>
      </li>`)}
    </ul>
    ${quitadas.length > 0 && html`<div class="ordenar__fuera"><h2>Fuera del inicio</h2><ul>
      ${quitadas.map((id) => html`<li key=${id}><button type="button" class="boton" aria-label=${`Poner ${app(id).nombre} en el inicio`} onClick=${() => cambiarOrden([...orden, id], quitadas.filter((x) => x !== id))}>
        <${IconoApp} app=${app(id)} tam="xs" />${app(id).nombre}<${Icono} nombre="añadir" /></button></li>`)}
    </ul></div>`}
    <span class="oculto" role="status">${dicho}</span>
  </div>`;
}

export function Indice() {
  const { datos, preferencias } = useEstado();
  const [ordenando, setOrdenando] = useState(false);
  const { dentro, fuera } = repartir(datos.apps, preferencias);
  if (ordenando) return html`<${Ordenar} apps=${datos.apps} dentro=${dentro} fuera=${fuera} alTerminar=${() => setOrdenando(false)} />`;
  if (!dentro.length) {
    return fuera.length
      ? html`<${Vacio} titulo="Has quitado todas las apps del inicio."><button type="button" class="boton" onClick=${() => setOrdenando(true)}>Volver a poner alguna</button><//>`
      : html`<${Vacio} titulo="Todavía no hay apps que abrir.">Ponles su dirección en <code>~/.config/timon/timon.toml</code>, con <code>url</code> o <code>local</code>.<//>`;
  }
  return html`<ul class="indice">${dentro.map((app) => html`<${Ficha} key=${app.id} app=${app} alOrdenar=${() => setOrdenando(true)} />`)}</ul>`;
}
