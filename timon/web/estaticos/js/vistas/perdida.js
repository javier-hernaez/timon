// Una dirección que no lleva a ninguna parte, dicho con una salida.
import { html } from "../preact.js";
import { Enlace } from "../rutas.js";
import { Cabecera } from "../componentes/comun.js";

export function Perdida({ titulo = "Aquí no hay nada", texto = "La dirección está mal escrita o es de algo que ya no existe.", a = "/", enlace = "Volver al inicio" }) {
  return html`<div class="pagina pagina--estrecha"><${Cabecera} titulo=${titulo}>${texto}<//><p><${Enlace} class="boton boton--principal" a=${a}>${enlace}<//></p></div>`;
}
