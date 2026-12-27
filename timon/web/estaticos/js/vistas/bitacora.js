// Bitácora: todo lo que ha pasado, día a día, anotado por Timón según pasa.
import { html, useState } from "../preact.js";
import { useEstado } from "../almacen.js";
import { ListaEventos, useBitacora } from "../componentes/bitacora.js";
import { BotonAccion, Cabecera, Opciones, useAccion } from "../componentes/comun.js";

const NIVELES = [[null, "Todo"], ["critico", "Fallos"], ["aviso", "Avisos"], ["ok", "Novedades"], ["info", "Lo demás"]];

export function Bitacora() {
  const { datos } = useEstado();
  const [nivel, setNivel] = useState(null);
  const [app, setApp] = useState("");
  const { eventos, hayMas, cargarMas } = useBitacora({ app: app || null, nivel, limite: 80 });
  const [ocupado, lanzar] = useAccion();
  return html`<div class="pagina">
    <${Cabecera} titulo="Bitácora">Caídas, actualizaciones, commits, copias y arranques, anotados según pasan.<//>
    <div class="filtros">
      <${Opciones} etiqueta="Qué mostrar" valor=${nivel} alElegir=${setNivel} opciones=${NIVELES} />
      <select class="campo" value=${app} onChange=${(e) => setApp(e.target.value)} aria-label="De qué app">
        <option value="">De todas las apps</option>${datos.apps.map((a) => html`<option key=${a.id} value=${a.id}>${a.nombre}</option>`)}
      </select>
    </div>
    <div class="una"><${ListaEventos} eventos=${eventos} vacio=${nivel || app ? "Nada con ese filtro." : undefined} /></div>
    ${hayMas && html`<p><${BotonAccion} ocupado=${ocupado} onClick=${() => lanzar("mas", cargarMas)}>Ver más antiguos<//></p>`}
  </div>`;
}
