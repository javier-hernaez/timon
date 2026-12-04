// Bitácora: todo lo que ha pasado, día a día.
import { html, useState } from "../preact.js";
import { useEstado } from "../almacen.js";
import { ListaEventos, useBitacora } from "../componentes/resumenes.js";
import { BotonAccion, useAccion } from "../componentes/comun.js";

const NIVELES = [[null, "Todo"], ["critico", "Problemas"], ["aviso", "Avisos"], ["ok", "Buenas noticias"], ["info", "Información"]];

export function Bitacora() {
  const { datos } = useEstado();
  const [nivel, setNivel] = useState(null);
  const [app, setApp] = useState("");
  const { eventos, hayMas, cargarMas } = useBitacora({ app: app || null, nivel, limite: 80 });
  const [ocupado, lanzar] = useAccion();
  return html`<div>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">Bitácora</h1>
        <p class="cabecera__texto">Caídas y recuperaciones, despliegues, commits, copias y arranques, anotados solos.</p>
      </div>
      <div class="cabecera__acciones">
        <select class="selector" value=${app} onChange=${(e) => setApp(e.target.value)} aria-label="Filtrar por app">
          <option value="">Todas las apps</option>
          ${datos.apps.map((a) => html`<option value=${a.id}>${a.nombre}</option>`)}
        </select>
      </div>
    </header>
    <div class="filtros" role="group" aria-label="Filtrar por tipo" style=${{ marginBottom: "12px" }}>
      ${NIVELES.map(([valor, texto]) => html`<button type="button" class="filtro" aria-pressed=${nivel === valor ? "true" : "false"} onClick=${() => setNivel(valor)}>${texto}</button>`)}
    </div>
    <${ListaEventos} eventos=${eventos} />
    ${hayMas && html`<div style=${{ marginTop: "20px" }}><${BotonAccion} ocupado=${ocupado === "mas"} onClick=${() => lanzar("mas", cargarMas)}>Ver más antiguos<//></div>`}
  </div>`;
}
