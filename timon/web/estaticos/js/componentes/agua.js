// La línea de flotación: el uso de CPU de las últimas 24 horas, dibujado como el nivel del agua.
// Encima quedan las apps; debajo, la máquina.
import { html, useEffect, useMemo } from "../preact.js";
import { useEstado } from "../almacen.js";
import { rutaApp, Enlace } from "../rutas.js";
import { duracion, hora, listaY, porcentaje } from "../formato.js";
import { DIA, curva, marcasDeTiempo, masCerca, useLectura, useMedida } from "./graficas.js";

const PASO = 300;    // una medida cada cinco minutos
const HUECO = 900;   // sin medidas más tiempo que esto: el equipo o Timón estaban parados

// La marea solo sube al cargar Timón, no cada vez que se vuelve a Inicio.
let haSubido = false;

function suavizar(valores, radio) {
  return valores.map((_, i) => {
    const cerca = valores.slice(Math.max(0, i - radio), i + radio + 1);
    return cerca.reduce((s, v) => s + v, 0) / cerca.length;
  });
}

// Las medidas del día, con los huecos a nivel cero y sin más puntos de los que caben en pantalla.
function nivelDelDia(historial, ahora, vivo, ancho) {
  const desde = ahora - DIA;
  const medidas = (historial || []).filter((m) => m.cpu != null && m.ts + PASO > desde && m.ts <= ahora).map((m) => ({ ts: Math.max(desde, m.ts + PASO / 2), v: m.cpu }));
  const juntar = Math.max(1, Math.ceil((4 * DIA) / PASO / Math.max(ancho, 1)));
  const puntos = [], huecos = [];
  const callar = (a, b) => { huecos.push({ desde: a, hasta: b }); puntos.push({ ts: a + 1, v: 0, hueco: true }, { ts: b - 1, v: 0, hueco: true }); };
  if (medidas.length && medidas[0].ts - desde > HUECO) callar(desde, medidas[0].ts - PASO / 2);
  for (let i = 0; i < medidas.length;) {
    const grupo = [medidas[i++]];
    while (grupo.length < juntar && i < medidas.length && medidas[i].ts - grupo.at(-1).ts <= HUECO) grupo.push(medidas[i++]);
    puntos.push({ ts: grupo.reduce((s, m) => s + m.ts, 0) / grupo.length, v: grupo.reduce((s, m) => s + m.v, 0) / grupo.length });
    if (i < medidas.length && medidas[i].ts - grupo.at(-1).ts > HUECO) callar(grupo.at(-1).ts + PASO / 2, medidas[i].ts - PASO / 2);
  }
  if (puntos.length && puntos[0].ts > desde) puntos.unshift({ ...puntos[0], ts: desde }); // que llegue hasta el borde
  if (vivo != null) {
    if (puntos.length && ahora - puntos.at(-1).ts < PASO / 2) puntos.pop();
    puntos.push({ ts: ahora, v: vivo, ahora: true });
  }
  return { puntos, huecos };
}

// Cada momento del día en que algo dejó de responder, juntando lo que falló a la vez.
function boyasDelDia(incidentes, apps, desde, ahora, x, ancho) {
  const boyas = [];
  for (const incidente of [...(incidentes || [])].sort((a, b) => a.inicio - b.inicio)) {
    if ((incidente.fin || ahora) < desde) continue;
    const [id] = incidente.clave.split("/");
    const app = apps.find((a) => (a.centinela || a.id) === id);
    const sitio = Math.max(12, Math.min(x(Math.max(incidente.inicio, desde)), ancho - 24)); // sin tapar el punto de ahora
    const cual = { app, nombre: app?.nombre || id, incidente };
    if (boyas.length && sitio - boyas.at(-1).x < 26) boyas.at(-1).fallos.push(cual);
    else boyas.push({ x: sitio, fallos: [cual] });
  }
  return boyas;
}

function textoBoya({ fallos }, ahora) {
  const nombres = [...new Set(fallos.map((f) => f.nombre))];
  const { inicio, fin } = fallos[0].incidente;
  const siguen = fallos.some((f) => !f.incidente.fin);
  return `${listaY(nombres.slice(0, 3))}${nombres.length > 3 ? ` y ${nombres.length - 3} más` : ""}: `
    + `${siguen ? "sin responder" : "falló"} desde las ${hora(inicio)}${siguen ? "" : `, ${duracion((fin || ahora) - inicio)}`}`;
}

function Olas({ capas, alto, sube }) {
  return html`${capas.map((c, i) => html`<g key=${i}>
    <rect x="0" y=${c.base - 0.5} width="100%" height=${alto - c.base + 1} fill=${`var(--mar-${i + 1})`} />
    <g class=${sube ? "agua__sube" : ""} style=${{ transformOrigin: `0 ${c.base}px` }}>
      <path d=${c.relleno} fill=${`var(--mar-${i + 1})`} />
      ${i === 0 && html`<path d=${c.linea} class="agua__linea" />`}
    </g>
  </g>`)}`;
}

// Mar en calma, sin datos: la pantalla de entrada.
export function AguaEnCalma() {
  const [nodo, { ancho, alto }] = useMedida();
  const ola = (base, altura, largo, fase) => {
    const puntos = Array.from({ length: Math.ceil(ancho / 24) + 2 }, (_, i) => [i * 24, base - altura * (1 + Math.sin(i * 24 * 6.283 / largo + fase))]);
    const linea = curva(puntos);
    return { base, linea, relleno: `${linea}V${base}H0Z` };
  };
  return html`<div class="agua" ref=${nodo} aria-hidden="true">
    ${ancho > 0 && html`<svg width=${ancho} height=${alto}><${Olas} alto=${alto} capas=${[ola(alto * 0.5, 7, 620, 0.4), ola(alto * 0.72, 6, 840, 2.1), ola(alto * 0.94, 5, 1100, 4)]} /></svg>`}
  </div>`;
}

export function LineaDeAgua({ escala = false }) {
  const { historial, metricas, datos } = useEstado();
  const [nodo, { ancho, alto }] = useMedida();
  const sube = !haSubido && Boolean(historial);
  useEffect(() => { if (sube) setTimeout(() => { haSubido = true; }, 1300); }, [sube]);

  const ahora = metricas?.ts || Date.now() / 1000;
  const desde = ahora - DIA;
  const x = (ts) => ((ts - desde) / DIA) * ancho;
  const { puntos, huecos } = useMemo(() => nivelDelDia(historial, ahora, metricas?.cpu, ancho), [historial, metricas, ancho]);
  const [bases, amplitud, encoge] = escala ? [[0.72, 0.87, 0.985], alto * 0.62, [1, 0.42, 0.26]] : [[0.64, 0.81, 0.985], alto * 0.54, [1, 0.62, 0.4]];
  const y = (v) => alto * bases[0] - (v / 100) * amplitud;
  const margen = ancho < 860 ? 18 : Math.max(40, (ancho - 1360) / 2); // el mismo que deja el CSS a los lados
  const xs = puntos.map((p) => x(p.ts));
  const [indice, escuchas] = useLectura(xs, ancho);

  const capas = useMemo(() => [0, 4, 10].map((radio, i) => {
    const valores = radio ? suavizar(puntos.map((p) => p.v), radio) : puntos.map((p) => p.v);
    const base = alto * bases[i];
    const linea = curva(valores.map((v, j) => [xs[j], base - (v / 100) * amplitud * encoge[i]]));
    return { base, linea, relleno: linea && `${linea}V${base}H${xs[0].toFixed(1)}Z` };
  }), [puntos, ancho, alto]);

  // Las horas van debajo de la línea, a la altura que deje libre todo el ancho del rótulo.
  const alturaEn = (px) => (puntos.length ? y(puntos[masCerca(xs, px)].v) : y(0));
  const marcas = marcasDeTiempo(desde, ahora, ancho).filter((m) => x(m.ts) > 26 && x(m.ts) < ancho - 74).map((m) => {
    const alrededor = puntos.filter((_, i) => Math.abs(xs[i] - x(m.ts)) < 22).map((p) => y(p.v));
    return { ...m, y: alturaEn(x(m.ts)), texto_y: Math.max(y(0) - 30, ...alrededor) + 19 };
  });
  const boyas = ancho ? boyasDelDia(datos?.incidentes, datos?.apps || [], desde, ahora, x, ancho) : [];

  const leido = puntos[indice ?? puntos.length - 1];
  const reales = puntos.filter((p) => !p.hueco);
  const pico = reales.reduce((mayor, p) => (p.v > (mayor?.v ?? -1) ? p : mayor), null);
  const resumen = reales.length
    ? `Uso de CPU en las últimas 24 horas: ahora ${porcentaje(reales.at(-1).v)}, media ${porcentaje(reales.reduce((s, p) => s + p.v, 0) / reales.length)}, máximo ${porcentaje(pico.v)} a las ${hora(pico.ts)}.`
    : "Uso de CPU: todavía sin medidas.";

  return html`<div class=${`agua ${escala ? "agua--escala" : ""}`} ref=${nodo}>
    <div class="agua__lamina" role="img" aria-label=${resumen} tabindex=${escala ? "0" : undefined} ...${escuchas}>
      ${ancho > 0 && html`<svg width=${ancho} height=${alto} aria-hidden="true">
        ${escala && [50, 100].map((v) => html`<path key=${v} d=${`M0 ${y(v).toFixed(1)}H${ancho}`} class="agua__escala" />`)}
        ${puntos.length > 1 ? html`<${Olas} capas=${capas} alto=${alto} sube=${sube} />` : html`<rect y=${alto * bases[0]} width=${ancho} height=${alto} fill="var(--mar-3)" />`}
        <g class=${sube ? "agua__luego" : ""}>
          ${marcas.map((m) => html`<g key=${m.ts}><path d=${`M${x(m.ts).toFixed(1)} ${m.y.toFixed(1)}v6`} class="agua__marca" /><text x=${x(m.ts)} y=${m.texto_y} class="agua__hora">${m.texto}</text></g>`)}
          ${huecos.filter((h) => h.hasta - h.desde >= 1800 && x(h.hasta) - x(h.desde) > 90).map((h) => {
            const apagado = (datos?.encendidos || []).some((e) => e.apagado != null && e.inicio > h.desde && e.inicio - e.apagado < h.hasta);
            return html`<text key=${h.desde} x=${(x(h.desde) + x(h.hasta)) / 2} y=${y(0) - 9} class="agua__hora">${apagado ? "apagado" : "sin datos"}</text>`;
          })}
          ${escala && [50, 100].map((v) => html`<text key=${v} x=${margen} y=${y(v) - 6} class="agua__valor">${v} %</text>`)}
        </g>
        ${leido && html`<g class=${sube ? "agua__luego" : ""}>
          ${indice !== null && html`<path d=${`M${xs[indice].toFixed(1)} 0V${alto}`} class="agua__guia" />`}
          <circle cx=${Math.min(x(leido.ts), ancho - 5)} cy=${y(leido.v)} r="4.5" class="agua__punto" /></g>`}
      </svg>`}
      ${leido && ancho > 0 && html`<span class=${`lectura ${sube ? "agua__luego" : ""}`} aria-hidden="true"
        style=${indice === null ? { right: `${margen}px`, left: "auto", top: `${Math.max(2, y(leido.v) - 34)}px`, transform: "none" }
          : { left: `${Math.max(76, Math.min(x(leido.ts), ancho - 76))}px`, top: `${Math.max(2, y(leido.v) - 40)}px` }}>
        ${leido.hueco ? hora(leido.ts) : html`CPU <strong>${porcentaje(leido.v)}</strong> ${leido.ahora ? "ahora" : hora(leido.ts)}`}</span>`}
    </div>
    ${boyas.map((b) => html`<${Enlace} key=${b.fallos[0].incidente.id} a=${b.fallos[0].app ? rutaApp(b.fallos[0].app.id) : "/bitacora"}
      class=${`boya ${sube ? "agua__luego" : ""}`} style=${{ left: `${b.x}px`, top: `${alturaEn(b.x)}px` }} title=${textoBoya(b, ahora)} aria-label=${textoBoya(b, ahora)}>
      <svg viewBox="0 0 18 24" aria-hidden="true"><path d="M9 1v5" stroke="var(--rojo)" stroke-width="2" stroke-linecap="round" /><path d="m9 5 5.4 12.5H3.6z" fill="var(--rojo)" /><path d="M5.3 13.2h7.4" stroke="#fff" stroke-width="2.2" /></svg>
    <//>`)}
  </div>`;
}
