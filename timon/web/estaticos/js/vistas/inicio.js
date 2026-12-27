// Inicio. Encima de la línea de agua, las apps y lo que pide atención; debajo, cómo está la máquina.
import { html } from "../preact.js";
import { useEstado } from "../almacen.js";
import { Enlace, rutaApp } from "../rutas.js";
import { LineaDeAgua } from "../componentes/agua.js";
import { ListaAvisos, importantes } from "../componentes/atencion.js";
import { ListaEventos, useBitacora } from "../componentes/bitacora.js";
import { Senal } from "../componentes/comun.js";
import { Medidor } from "../componentes/graficas.js";
import { Indice } from "../componentes/indice.js";
import { FIJO, bytes, hace, listaY, plural, porcentaje } from "../formato.js";

const CABEN = 3; // con más, en un portátil la línea de agua se queda fuera de la primera pantalla

function Nota() {
  const { datos, metricas } = useEstado();
  if (datos.portada.tono !== "ok") return datos.portada.detalle ? html`<p>${datos.portada.detalle}</p>` : null;
  const vigiladas = datos.apps.filter((a) => a.comprobaciones).length;
  if (!vigiladas) return null;
  const cuando = metricas?.revisado ? ` ${vigiladas === 1 ? "revisada" : "revisadas"} ${hace(metricas.revisado)}` : "";
  return html`<p>${plural(vigiladas, "app")}${cuando}.</p>`;
}

function Atencion() {
  const { datos } = useEstado();
  const avisos = importantes(datos.atencion);
  const visibles = avisos.slice(0, CABEN);
  const { abiertos } = datos.pendientes;
  const menores = datos.atencion.length - avisos.length;
  const resto = listaY([avisos.length > CABEN && `${avisos.length - CABEN} más`, menores && plural(menores, "menor", "menores"), abiertos && `${plural(abiertos, "apuntado", "apuntados")} por ti`]);
  return html`<section class="inicio__pendientes" aria-labelledby="pendientes">
    <h2 id="pendientes">Pendientes</h2>
    ${visibles.length ? html`<${ListaAvisos} avisos=${visibles} breve />` : html`<p class="nota">Nada importante ahora.</p>`}
    ${resto && html`<${Enlace} a="/pendientes" class="ver-mas">${visibles.length ? "Ver" : "Hay"} ${resto}<//>`}
  </section>`;
}

function Cifras() {
  const { metricas: m } = useEstado();
  if (!m) return null;
  const disco = m.discos?.[0];
  const cifras = [
    ["CPU", porcentaje(m.cpu), m.nucleos && `${m.nucleos} núcleos`, m.cpu >= 95],
    ["Memoria", porcentaje(m.memoria?.uso), m.memoria && `${bytes(m.memoria.disponible)} libres`, m.memoria?.uso >= 92],
    ["Disco", porcentaje(disco?.uso), disco && `${bytes(disco.libre)} libres`, disco?.uso >= 85],
    ["Temperatura", m.temperatura != null ? `${Math.round(m.temperatura)}${FIJO}°C` : "—", null, m.temperatura >= 85],
  ];
  return html`<dl class="cifras">${cifras.map(([nombre, valor, nota, alta]) => html`<div key=${nombre}>
    <dt>${nombre}</dt><dd><span class="cifra">${alta && html`<${Senal} nivel="aviso" />`}${valor}</span>${nota && html`<small>${nota}</small>`}</dd></div>`)}</dl>`;
}

// Cuánta memoria gasta cada app sumando sus contenedores.
function Memoria() {
  const { datos, metricas } = useEstado();
  const gastos = datos.apps.map((app) => ({ app, memoria: app.contenedores.reduce((s, c) => s + (metricas?.contenedores?.[c]?.memoria || 0), 0) }))
    .filter((g) => g.memoria).sort((a, b) => b.memoria - a.memoria).slice(0, 5);
  if (!gastos.length) return html`<p class="nota">Aparecerá en un minuto.</p>`;
  return html`<ul class="gastos">${gastos.map(({ app, memoria }) => html`<li key=${app.id}>
    <${Enlace} a=${rutaApp(app.id)}>${app.nombre}<//><span class="numeros">${bytes(memoria)}</span><${Medidor} valor=${(100 * memoria) / gastos[0].memoria} /></li>`)}</ul>`;
}

function Reciente() {
  const { eventos } = useBitacora({ limite: 6 });
  return html`<${ListaEventos} eventos=${eventos} conDias=${false} />`;
}

export function Inicio() {
  const { datos } = useEstado();
  return html`<div class="inicio">
      <section class="inicio__apps">
        <div class=${`inicio__estado ${datos.portada.tono === "critico" ? "inicio__estado--mal" : ""}`}><h1 tabindex="-1">${datos.portada.titular}</h1><${Nota} /></div>
        <${Indice} />
      </section>
      <${Atencion} />
    </div>
    <${LineaDeAgua} />
    <div class="mar"><div class="mar__dentro mar__dentro--tres">
      <section><h2><${Enlace} a="/servidor">Servidor<//></h2><${Cifras} /></section>
      <section><h2><${Enlace} a="/servidor/contenedores">Lo que más memoria usa<//></h2><${Memoria} /></section>
      <section><h2><${Enlace} a="/bitacora">Bitácora<//></h2><${Reciente} /></section>
    </div></div>`;
}
