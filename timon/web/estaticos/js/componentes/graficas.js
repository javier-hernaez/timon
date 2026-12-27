// Gráficas pequeñas: una sola serie, en píxeles reales, con lectura al pasar el ratón, el dedo o las flechas.
import { html, useLayoutEffect, useMemo, useRef, useState } from "../preact.js";
import { hora, listaY } from "../formato.js";

export const DIA = 86400;

// Tamaño en pantalla de un nodo, al día aunque cambie la ventana.
export function useMedida() {
  const nodo = useRef(null);
  const [medida, setMedida] = useState({ ancho: 0, alto: 0 });
  useLayoutEffect(() => {
    const medir = () => {
      const { clientWidth: ancho, clientHeight: alto } = nodo.current;
      setMedida((m) => (m.ancho === ancho && m.alto === alto ? m : { ancho, alto }));
    };
    medir();
    let cuadro = 0; // en el cuadro siguiente: medir y pintar en el mismo hace protestar a Safari
    const observador = new ResizeObserver(() => { cancelAnimationFrame(cuadro); cuadro = requestAnimationFrame(medir); });
    observador.observe(nodo.current);
    return () => { cancelAnimationFrame(cuadro); observador.disconnect(); };
  }, []);
  return [nodo, medida];
}

// Curva que pasa por todos los puntos sin inventar picos entre ellos (cúbica monótona).
export function curva(puntos) {
  if (puntos.length < 2) return "";
  const n = puntos.length;
  const ancho = [], cuesta = [];
  for (let i = 0; i < n - 1; i++) {
    ancho[i] = puntos[i + 1][0] - puntos[i][0] || 1e-6;
    cuesta[i] = (puntos[i + 1][1] - puntos[i][1]) / ancho[i];
  }
  const tangente = (i) => {
    if (i === 0) return cuesta[0];
    if (i === n - 1) return cuesta[n - 2];
    const [a, b, ha, hb] = [cuesta[i - 1], cuesta[i], ancho[i - 1], ancho[i]];
    return a * b <= 0 ? 0 : (3 * (ha + hb)) / ((2 * hb + ha) / a + (hb + 2 * ha) / b);
  };
  let d = `M${puntos[0][0].toFixed(1)} ${puntos[0][1].toFixed(1)}`;
  let t = tangente(0);
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = puntos[i], [x1, y1] = puntos[i + 1];
    const siguiente = tangente(i + 1), h = ancho[i] / 3;
    d += `C${(x0 + h).toFixed(1)} ${(y0 + t * h).toFixed(1)} ${(x1 - h).toFixed(1)} ${(y1 - siguiente * h).toFixed(1)} ${x1.toFixed(1)} ${y1.toFixed(1)}`;
    t = siguiente;
  }
  return d;
}

// Las horas (o los días) que se rotulan debajo, a distancias redondas y en hora local.
export function marcasDeTiempo(desde, hasta, ancho) {
  const marcas = [];
  const d = new Date(desde * 1000);
  if (hasta - desde > 2 * DIA) {
    d.setHours(0, 0, 0, 0);
    for (d.setDate(d.getDate() + 1); d / 1000 < hasta; d.setDate(d.getDate() + 1)) {
      marcas.push({ ts: d / 1000, texto: d.toLocaleDateString("es-ES", { weekday: ancho > 420 ? "long" : "short" }) });
    }
    return marcas;
  }
  const dosDias = hasta - desde > 1.5 * DIA; // las horas salen dos veces: la medianoche lleva el nombre del día que empieza
  const cada = (ancho >= 700 ? 3 : 6) * (dosDias ? 2 : 1);
  d.setMinutes(0, 0, 0);
  for (d.setHours(d.getHours() + 1); d / 1000 < hasta; d.setHours(d.getHours() + 1)) {
    if (d.getHours() % cada) continue;
    marcas.push({ ts: d / 1000, texto: dosDias && !d.getHours() ? d.toLocaleDateString("es-ES", { weekday: "long" }) : `${d.getHours()} h` });
  }
  return marcas;
}

export const cuando = (ts, largo) => largo
  ? new Date(ts * 1000).toLocaleString("es-ES", { weekday: "short", hour: "2-digit", minute: "2-digit" })
  : hora(ts);

export const masCerca = (xs, px) => xs.reduce((mejor, v, i) => (Math.abs(v - px) < Math.abs(xs[mejor] - px) ? i : mejor), 0);

// Qué punto se está señalando. Devuelve su índice y lo que hay que poner en el nodo que escucha.
export function useLectura(xs, ancho) {
  const [indice, setIndice] = useState(null);
  const enX = (e) => {
    const caja = e.currentTarget.getBoundingClientRect();
    if (xs.length) setIndice(masCerca(xs, ((e.clientX - caja.left) / caja.width) * ancho));
  };
  const quitar = () => setIndice(null);
  const teclas = (e) => {
    const pasos = { ArrowLeft: -1, ArrowRight: 1, PageUp: -12, PageDown: 12 }[e.key];
    if (pasos && xs.length) setIndice((i) => Math.max(0, Math.min(xs.length - 1, (i ?? xs.length - 1) + pasos)));
    else if (e.key === "Escape") quitar();
    else return;
    e.preventDefault();
  };
  return [indice !== null && indice < xs.length ? indice : null, {
    onPointerMove: enX, onPointerDown: enX, onPointerLeave: quitar, onPointerCancel: quitar, onBlur: quitar, onKeyDown: teclas,
  }];
}

const media = (valores) => valores.reduce((s, v) => s + v, 0) / valores.length;

// Una serie con su nombre y su valor de ahora. `formato` escribe un valor; `max` es el tope de la escala.
// `mini` es la de las listas: sin horas debajo, y fuera del recorrido del tabulador.
export function Grafica({ puntos, desde, hasta, max = 100, formato, etiqueta, mini = false }) {
  const [nodo, { ancho, alto }] = useMedida();
  const largo = hasta - desde > 2 * DIA;
  const [techo, suelo] = mini ? [3, 1] : [22, 20]; // encima, la lectura; debajo, las horas
  const base = alto - suelo;
  const x = (ts) => ((ts - desde) / (hasta - desde)) * ancho;
  const y = (v) => base - (Math.min(v, max) / max) * (base - techo);
  const buenos = useMemo(() => puntos.filter((p) => p.v != null && p.ts >= desde), [puntos, desde]);
  const xs = buenos.map((p) => x(p.ts));
  const [indice, escuchas] = useLectura(xs, ancho);
  // Un hueco largo corta la línea: ahí no se sabe qué pasó.
  const tramos = useMemo(() => {
    const paso = Math.max(900, buenos.length > 1 ? 3 * (buenos[1].ts - buenos[0].ts) : 0);
    const lista = [];
    buenos.forEach((p, i) => {
      if (!i || p.ts - buenos[i - 1].ts > paso) lista.push([]);
      lista.at(-1).push(p);
    });
    return lista;
  }, [buenos]);
  const leido = indice === null ? null : buenos[indice];
  const ultimo = buenos.at(-1);
  const resumen = buenos.length
    ? `${etiqueta}: ${formato(ultimo.v)} ahora; media ${formato(media(buenos.map((p) => p.v)))}, máximo ${formato(Math.max(...buenos.map((p) => p.v)))}.`
    : `${etiqueta}: todavía sin medidas.`;
  const senalado = leido || ultimo;
  return html`<div class=${`grafica ${mini ? "grafica--mini" : ""}`} ref=${nodo} role="img" aria-label=${resumen} tabindex=${mini ? undefined : "0"} ...${escuchas}>
    ${ancho > 0 && html`<svg width=${ancho} height=${alto} aria-hidden="true">
      <path d=${`M0 ${base + 0.5}H${ancho}`} class="grafica__base" />
      ${!mini && html`<path d=${`M0 ${techo + 0.5}H${ancho}`} class="grafica__base" /><text y=${techo - 6} class="grafica__tope">${formato(max)}</text>`}
      ${!mini && marcasDeTiempo(desde, hasta, ancho).filter((m) => x(m.ts) > 14 && x(m.ts) < ancho - 14).map((m) => html`<text key=${m.ts} x=${x(m.ts)} y=${alto - 4} class="grafica__hora">${m.texto}</text>`)}
      ${tramos.map((tramo, i) => {
        const p = tramo.map((q) => [x(q.ts), y(q.v)]);
        const linea = curva(p);
        return linea && html`<g key=${i}><path d=${`${linea}L${p.at(-1)[0].toFixed(1)} ${base}L${p[0][0].toFixed(1)} ${base}Z`} class="grafica__area" /><path d=${linea} class="grafica__linea" /></g>`;
      })}
      ${leido && html`<path d=${`M${x(leido.ts).toFixed(1)} ${mini ? 0 : 16}V${base}`} class="grafica__guia" />`}
      ${senalado && html`<circle cx=${x(senalado.ts)} cy=${y(senalado.v)} r=${mini ? 3 : 4} class="grafica__punto" />`}
    </svg>`}
    ${leido && html`<span class="lectura" style=${{ left: `${Math.max(50, Math.min(x(leido.ts), ancho - 50))}px`, top: mini ? "-26px" : "0px" }}><strong>${formato(leido.v)}</strong> ${cuando(leido.ts, largo)}</span>`}
    ${!buenos.length && !mini && html`<p class="grafica__vacia">Aparecerá en unos minutos.</p>`}
  </div>`;
}

// Un número redondo por encima del más alto, para el tope de la escala.
const redondo = (v) => { const base = 10 ** Math.floor(Math.log10(Math.max(v, 1))); return [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((n) => n * base >= v) * base; };

// Cuántas veces ha pasado algo en cada hora. `horas` son { ts, v, nota }, todas seguidas; `resumen` lo cuenta a quien no la ve.
export function BarrasHoras({ horas, resumen }) {
  const [nodo, { ancho, alto }] = useMedida();
  const [techo, suelo] = [22, 20];
  const [base, paso] = [alto - suelo, ancho / horas.length];
  const hueco = paso > 6 ? 2 : 1;
  const max = redondo(Math.max(10, ...horas.map((h) => h.v)));
  const x = (i) => i * paso + hueco / 2;
  const [indice, escuchas] = useLectura(horas.map((_, i) => x(i) + (paso - hueco) / 2), ancho);
  // Una sola vez entre miles tiene que verse: de dos píxeles no baja.
  const barra = ({ v }, i) => {
    const [largo, w] = [Math.max(2, (v / max) * (base - techo)), paso - hueco];
    const r = Math.min(4, w / 2, largo);
    return `M${x(i).toFixed(1)} ${base}v${(r - largo).toFixed(1)}q0 ${-r} ${r} ${-r}h${(w - 2 * r).toFixed(1)}q${r} 0 ${r} ${r}v${(largo - r).toFixed(1)}z`;
  };
  const [desde, hasta] = [horas[0].ts, horas.at(-1).ts + 3600];
  const enX = (ts) => ((ts - desde) / (hasta - desde)) * ancho;
  const leida = indice === null ? null : horas[indice];
  return html`<div class="grafica" ref=${nodo} role="img" aria-label=${resumen} tabindex="0" ...${escuchas}>
    ${ancho > 0 && html`<svg width=${ancho} height=${alto} aria-hidden="true">
      <path d=${`M0 ${base + 0.5}H${ancho}M0 ${techo + 0.5}H${ancho}`} class="grafica__base" /><text y=${techo - 6} class="grafica__tope">${max.toLocaleString("es-ES")}</text>
      ${marcasDeTiempo(desde, hasta, ancho).filter((m) => enX(m.ts) > 26 && enX(m.ts) < ancho - 26).map((m) => html`<text key=${m.ts} x=${enX(m.ts)} y=${alto - 4} class="grafica__hora">${m.texto}</text>`)}
      ${horas.map((h, i) => h.v > 0 && html`<path key=${h.ts} d=${barra(h, i)} class=${`grafica__barra ${i === indice ? "grafica__barra--leida" : ""}`} />`)}
    </svg>`}
    ${leida && html`<span class="lectura" style=${{ left: `${Math.max(90, Math.min(x(indice), ancho - 90))}px`, top: "0px" }}><strong>${leida.v.toLocaleString("es-ES")}</strong> ${cuando(leida.ts, true)}${leida.nota ? `, ${leida.nota}` : ""}</span>`}
  </div>`;
}

export function Medidor({ valor, tono = "" }) {
  return html`<span class=${`medidor ${tono ? "medidor--" + tono : ""}`} aria-hidden="true"><i style=${{ width: `${Math.max(0, Math.min(100, valor || 0))}%` }}></i></span>`;
}

// Las últimas 24 horas de una comprobación: lo que va bien apenas se levanta; lo que falla, sí.
export function BarrasDia({ barras }) {
  if (!barras) return null;
  const ahora = Date.now();
  const horas = Array.from({ length: 24 }, (_, i) => {
    const b = barras[i];
    const cual = new Date(ahora - (23 - i) * 3600e3).getHours();
    if (!b?.total) return { cual, tipo: "nada", titulo: `${cual} h: sin datos` };
    const pct = (100 * b.ok) / b.total;
    const tipo = pct >= 99.5 ? "bien" : pct >= 90 ? "parte" : "mal";
    return { cual, tipo, titulo: `${cual} h: ${tipo === "bien" ? "bien" : `respondió el ${Math.round(pct)} %`}${b.ms ? `, ${b.ms} ms` : ""}` };
  });
  const malas = horas.filter((h) => h.tipo === "mal" || h.tipo === "parte").map((h) => `${h.cual} h`);
  return html`<span class="barras" role="img" aria-label=${malas.length ? `Con fallos a las ${listaY(malas)} en las últimas 24 horas` : "Sin fallos en las últimas 24 horas"}>
    ${horas.map((h, i) => html`<i key=${i} class=${`barras__${h.tipo}`} title=${h.titulo}></i>`)}
  </span>`;
}
