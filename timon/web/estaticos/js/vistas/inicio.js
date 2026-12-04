// Inicio: cómo está todo en una frase, lo que te toca y tus apps a mano.
import { html } from "../preact.js";
import { ir, useEstado } from "../almacen.js";
import { ListaAtencion } from "../componentes/atencion.js";
import { BitacoraReciente, Lanzador, ServidorCompacto } from "../componentes/resumenes.js";
import { Vacio } from "../componentes/comun.js";
import { fechaLarga, hora, plural } from "../formato.js";

function EnlaceVista({ a, children }) {
  return html`<a class="seccion__nota" href=${a} onClick=${(e) => { e.preventDefault(); ir(a); }}>${children}</a>`;
}

export function Inicio() {
  const { datos, reloj } = useEstado();
  const { portada, atencion } = datos;
  const ahora = new Date(reloj);
  const importantes = atencion.filter((a) => a.nivel !== "info").length;

  return html`<div class="inicio">
    <div class="inicio__principal">
      <header class="portada">
        <p class="portada__fecha">${fechaLarga(ahora)}, ${hora(ahora.getTime() / 1000)}${datos.equipo ? ` en ${datos.equipo}` : ""}</p>
        <h1 class="titular">
          <span class=${`luz luz--${portada.tono}`} role="img" aria-label=${portada.tono === "critico" ? "Hay problemas" : portada.tono === "aviso" ? "Funciona, con avisos" : "Todo bien"}></span>
          <span class="titular__texto">${portada.titular}</span>
        </h1>
        <p class="subtitulo">${portada.subtitulo}</p>
      </header>

      <section class="seccion" aria-labelledby="titulo-toca">
        <div class="seccion__cabeza">
          <h2 class="seccion__titulo" id="titulo-toca">Lo que te toca</h2>
          <span class="seccion__nota">${importantes ? plural(importantes, "cosa importante", "cosas importantes") : "Nada urgente"}</span>
        </div>
        <${ListaAtencion} avisos=${atencion}
          vacio=${html`<${Vacio} titulo="Nada pendiente.">Todo funciona, todo está commiteado y subido.<//>`} />
      </section>
    </div>

    <aside class="inicio__lado" aria-label="Resumen">
      <section class="seccion">
        <div class="seccion__cabeza">
          <h2 class="seccion__titulo">Tus apps</h2>
          <${EnlaceVista} a="/apps">Ver todas<//>
        </div>
        <${Lanzador} soloFavoritas />
      </section>
      <section class="seccion">
        <div class="seccion__cabeza">
          <h2 class="seccion__titulo">Servidor</h2>
          <${EnlaceVista} a="/servidor">Detalles<//>
        </div>
        <${ServidorCompacto} />
      </section>
      <section class="seccion">
        <div class="seccion__cabeza">
          <h2 class="seccion__titulo">Bitácora</h2>
          <${EnlaceVista} a="/bitacora">Ver todo<//>
        </div>
        <${BitacoraReciente} limite=${8} />
      </section>
    </aside>
  </div>`;
}
