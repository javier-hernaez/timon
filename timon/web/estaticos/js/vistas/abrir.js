// /abrir/<app>: normalmente el servidor lleva directo a la app. Aquí se llega si no ha podido: se explica o se reintenta.
import { html, useEffect, useState } from "../preact.js";
import { appPorId, useEstado } from "../almacen.js";
import { rutaApp, Enlace } from "../rutas.js";
import { Cabecera, IconoApp } from "../componentes/comun.js";
import { fueraDeAlcance } from "../componentes/indice.js";
import { Perdida } from "./perdida.js";

const MARCA = "timon:abriendo";

// Recién escrita la contraseña, el servidor ya puede abrirla. Una sola vez, para no dar vueltas si algo falla.
export function seguirAbriendo() {
  try {
    const [direccion, cuando] = JSON.parse(sessionStorage.getItem(MARCA) || "[]");
    if (direccion === location.pathname && Date.now() - cuando < 10_000) return false;
    sessionStorage.setItem(MARCA, JSON.stringify([location.pathname, Date.now()]));
  } catch {
    return false; // sin sessionStorage no se puede saber si ya se ha probado
  }
  location.replace(location.pathname);
  return true;
}

export function Abrir({ id }) {
  useEstado();
  const app = appPorId(id);
  const puede = app?.se_abre && !fueraDeAlcance(app);
  const [yendo, setYendo] = useState(puede);
  useEffect(() => { if (puede && !seguirAbriendo()) setYendo(false); }, []);
  if (!app) return html`<${Perdida} titulo="Esa app no está" texto="Puede que se haya quitado o que ahora se llame de otra manera." a="/apps" enlace="Ver todas las apps" />`;
  if (yendo) return html`<p class="cargando cargando--pagina" role="status">Abriendo ${app.nombre}…</p>`;
  const icono = html`<${IconoApp} app=${app} tam="g" />`;
  const detalles = html`<${Enlace} class="boton" a=${rutaApp(app.id)}>Ver sus detalles<//>`;
  if (!app.se_abre) return html`<div class="pagina pagina--estrecha"><${Cabecera} titulo=${`${app.nombre} no tiene página`} icono=${icono}>No hay ninguna dirección que abrir: funciona por detrás.<//><p>${detalles}</p></div>`;
  if (!puede) {
    return html`<div class="pagina pagina--estrecha"><${Cabecera} titulo=${`${app.nombre} solo se abre en el servidor`} icono=${icono}>No tiene dirección pública, y estás entrando desde otro equipo.<//>
      <p>En el propio servidor está en <code>${app.local}</code>. Para abrirla desde cualquier sitio hay que darle un nombre en tu túnel o tu proxy y ponerlo como <code>url</code> en <code>timon.toml</code>.</p><p>${detalles}</p></div>`;
  }
  return html`<div class="pagina pagina--estrecha"><${Cabecera} titulo=${`${app.nombre} no se ha abierto`} icono=${icono}>Timón ha intentado llevarte y has vuelto aquí.<//>
    <p class="acciones"><a class="boton boton--principal" href=${app.url || app.local}>Ir directamente</a>${detalles}</p></div>`;
}
