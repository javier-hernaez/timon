// Arranque de la web: la sesión, qué página toca y lo que puede abrirse encima de cualquiera.
import { html, render } from "./preact.js";
import { api, aplicarTema, avisar, cambiar, cargarClaude, cargarEstado, cargarMetricas, conectar, estado, preferenciasLocales, useEstado } from "./almacen.js";
import { direccionNueva, leerRuta } from "./rutas.js";
import { VisorRegistros } from "./componentes/acciones.js";
import { Silenciados } from "./componentes/atencion.js";
import { Buscador } from "./componentes/buscador.js";
import { DialogoClaude } from "./componentes/claude.js";
import { Confirmacion, MenuFlotante, Tostadas } from "./componentes/comun.js";
import { ConfirmarIdentidad } from "./componentes/llaves.js";
import { Marco } from "./componentes/marco.js";
import { Abrir } from "./vistas/abrir.js";
import { Ajustes } from "./vistas/ajustes.js";
import { App } from "./vistas/app.js";
import { Apps } from "./vistas/apps.js";
import { Bitacora } from "./vistas/bitacora.js";
import { Claude } from "./vistas/claude.js";
import { Codigo } from "./vistas/codigo.js";
import { Entrar } from "./vistas/entrar.js";
import { Inicio } from "./vistas/inicio.js";
import { Pendientes } from "./vistas/pendientes.js";
import { Perdida } from "./vistas/perdida.js";
import { Repo } from "./vistas/repo.js";
import { Seguridad } from "./vistas/seguridad.js";
import { Servidor } from "./vistas/servidor.js";

const VISTAS = {
  inicio: () => html`<${Inicio} />`,
  apps: ({ id }) => (id ? html`<${App} key=${id} id=${id} />` : html`<${Apps} />`),
  codigo: ({ id, sub }) => (id ? html`<${Repo} key=${id} nombre=${id} sub=${sub} />` : html`<${Codigo} />`),
  servidor: ({ id }) => html`<${Servidor} parte=${id} />`,
  seguridad: () => html`<${Seguridad} />`,
  pendientes: () => html`<${Pendientes} />`,
  bitacora: () => html`<${Bitacora} />`,
  claude: ({ id }) => html`<${Claude} id=${id} />`,
  ajustes: () => html`<${Ajustes} />`,
  abrir: ({ id }) => html`<${Abrir} key=${id} id=${id} />`,
  perdida: () => html`<${Perdida} />`,
};

const espera = (ms) => new Promise((listo) => setTimeout(listo, ms));

async function alEntrar() {
  const preferencias = api("/api/preferencias").then((p) => cambiar({ preferencias: { ...estado.preferencias, ...p } })).catch(() => {}); // sin ellas, el orden de siempre
  const medidas = cargarMetricas().catch(() => {});
  cargarClaude().catch(() => {});
  await cargarEstado();
  // Se pinta todo de una vez: si el orden de las apps o las medidas llegan después, la página se recoloca bajo el dedo de
  // quien va a pulsar algo, y la pulsación se pierde o cae en otro sitio. Se piden a la vez, así que casi nunca hay que esperar.
  await Promise.race([Promise.all([preferencias, medidas]), espera(2000)]);
  cambiar({ listo: true });
  conectar();
}

function Raiz() {
  const { sesion, ruta, datos, listo } = useEstado();
  if (!sesion) return null;
  return html`${sesion.autenticado
    ? html`<${Marco}>${datos && listo ? VISTAS[ruta.vista](ruta) : html`<p class="cargando cargando--pagina" role="status">Leyendo cómo está todo…</p>`}<//>
      <${VisorRegistros} /><${DialogoClaude} /><${Buscador} /><${Silenciados} /><${Confirmacion} /><${ConfirmarIdentidad} /><${MenuFlotante} />`
    : html`<${Entrar} alEntrar=${alEntrar} />`}<${Tostadas} />`;
}

// Con la letra de reserva las líneas no miden lo mismo y todo salta al llegar la buena. Medio segundo de espera como mucho.
const letraLista = () => Promise.race([
  Promise.all(["400 1em B612", "700 1em B612"].map((letra) => document.fonts.load(letra))).catch(() => {}),
  espera(500),
]);

async function arrancar() {
  const locales = preferenciasLocales();
  const nueva = direccionNueva();
  if (nueva) history.replaceState({}, "", nueva);
  aplicarTema(locales.tema);
  cambiar({ preferencias: locales, ruta: leerRuta() });
  render(html`<${Raiz} />`, document.getElementById("timon"));
  try {
    const [sesion] = await Promise.all([api("/api/sesion"), letraLista()]);
    cambiar({ sesion });
    if (sesion.autenticado) await alEntrar();
  } catch (error) {
    cambiar({ sesion: { autenticado: false, tiene_clave: true } });
    avisar(error.message, { tono: "critico" });
  }
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
}

arrancar();
