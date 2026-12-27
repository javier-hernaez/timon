// Iconos de trazo (24×24), dibujados a mano en el estilo de Lucide, y el símbolo de Timón.
import { html } from "./preact.js";

const TRAZOS = {
  inicio: ["m3 10.5 9-7.5 9 7.5V20a1 1 0 0 1-1 1h-5v-6.5H9V21H4a1 1 0 0 1-1-1z"],
  apps: ["rect:3,3,7.5,7.5,2", "rect:13.5,3,7.5,7.5,2", "rect:3,13.5,7.5,7.5,2", "rect:13.5,13.5,7.5,7.5,2"],
  codigo: ["M6 3v12", "circle:18,6,3", "circle:6,18,3", "M18 9a9 9 0 0 1-9 9"],
  servidor: ["rect:3,3.5,18,7,2", "rect:3,13.5,18,7,2", "M7 7h.01", "M7 17h.01"],
  escudo: ["M12 3 5 5.6v5.6c0 4.5 2.9 8.1 7 9.8 4.1-1.7 7-5.3 7-9.8V5.6z", "m9 12 2.2 2.2 3.9-4.2"],
  pendientes: ["m3 7 2 2 4-4", "m3 17 2 2 4-4", "M13 7h8", "M13 17h8"],
  bitacora: ["M4 4.5A1.5 1.5 0 0 1 5.5 3H19v18H5.5A1.5 1.5 0 0 1 4 19.5z", "M8 3v18", "M12 8h3.5", "M12 12h3.5"],
  claude: ["M12 3.5 13.8 9a1.5 1.5 0 0 0 1 1l5.7 1.9-5.7 1.9a1.5 1.5 0 0 0-1 1L12 20.5l-1.8-5.7a1.5 1.5 0 0 0-1-1L3.5 11.9l5.7-1.9a1.5 1.5 0 0 0 1-1z"],
  ajustes: ["M4 7h9", "M19 7h1", "circle:16,7,2.6", "M4 17h1", "M11 17h9", "circle:8,17,2.6"],
  buscar: ["circle:11,11,7", "m20.5 20.5-4.5-4.5"],
  externo: ["M14 4h6v6", "M11 13 20 4", "M18 14v4.5A1.5 1.5 0 0 1 16.5 20h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"],
  reiniciar: ["M20.5 12a8.5 8.5 0 1 1-2.6-6.1L20.5 8.5", "M20.5 3.5v5h-5"],
  registros: ["m5 17 5-5-5-5", "M12.5 18H19"],
  mas: ["circle:5,12,.9", "circle:12,12,.9", "circle:19,12,.9"],
  cerrar: ["M18 6 6 18", "m6 6 12 12"],
  quitar: ["M6 12h12"],
  check: ["M19.5 6.5 9.5 17 4.5 12"],
  silenciar: ["M8.7 3A6 6 0 0 1 18 8a21.3 21.3 0 0 0 .6 5", "M17 17H3s3-2 3-9a4.67 4.67 0 0 1 .3-1.7", "M10.3 21a1.94 1.94 0 0 0 3.4 0", "m2 2 20 20"],
  salir: ["M9 20H5.5A1.5 1.5 0 0 1 4 18.5v-13A1.5 1.5 0 0 1 5.5 4H9", "m16 16.5 4.5-4.5L16 7.5", "M20 12H9.5"],
  traer: ["M12 4v11", "m7.5 11 4.5 4.5 4.5-4.5", "M5 20h14"],
  arrancar: ["M7 4.5v15l12-7.5z"],
  parar: ["rect:6,6,12,12,1.5"],
  papelera: ["M4 6.5h16", "M18.5 6.5 17.7 19a1.5 1.5 0 0 1-1.5 1.5H7.8A1.5 1.5 0 0 1 6.3 19L5.5 6.5", "M9 6V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V6"],
  copiar: ["rect:8.5,8.5,12,12,2", "M5 15.5h-.5A1.5 1.5 0 0 1 3 14V5a2 2 0 0 1 2-2h9a1.5 1.5 0 0 1 1.5 1.5V5"],
  derecha: ["m9.5 18 6-6-6-6"],
  izquierda: ["m14.5 18-6-6 6-6"],
  añadir: ["M5 12h14", "M12 5v14"],
  calendario: ["rect:3.5,4.5,17,16,2", "M16 2.5v4", "M8 2.5v4", "M3.5 10h17"],
  bandera: ["M5 14.5s1-1 3.8-1 4.7 2 7.6 2 3.6-1 3.6-1v-11s-.8 1-3.6 1-4.7-2-7.6-2-3.8 1-3.8 1z", "M5 21.5v-7"],
  globo: ["circle:12,12,9", "M3 12h18", "M12 3a14 14 0 0 1 3.6 9 14 14 0 0 1-3.6 9 14 14 0 0 1-3.6-9A14 14 0 0 1 12 3z"],
  contenedor: ["M20.5 8a2 2 0 0 0-1-1.7L13 2.6a2 2 0 0 0-2 0L4.5 6.3a2 2 0 0 0-1 1.7v8a2 2 0 0 0 1 1.7L11 21.4a2 2 0 0 0 2 0l6.5-3.7a2 2 0 0 0 1-1.7Z", "m3.8 7 8.2 4.7L20.2 7", "M12 21.5v-9.8"],
  copia: ["rect:2.5,3.5,19,5,1.2", "M4.5 8.5v10a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-10", "M10 12.5h4"],
  actualizar: ["M3.5 12A8.5 8.5 0 0 1 12 3.5a9 9 0 0 1 6.2 2.5l2.3 2.5", "M20.5 3.5v5h-5", "M20.5 12a8.5 8.5 0 0 1-8.5 8.5A9 9 0 0 1 5.8 18l-2.3-2.5", "M8.5 15.5h-5v5"],
  nota: ["M12.5 20H20", "M16.2 4a2.1 2.1 0 0 1 3 3L7.5 18.7l-4 1 1-4Z"],
  reloj: ["circle:12,12,9", "M12 7v5l3.5 2"],
  rayo: ["M13 2.5 4 13.5h7.5L11 21.5l9-11h-7.5z"],
  candado: ["rect:4.5,11,15,9.5,2", "M8 11V7.5a4 4 0 0 1 8 0V11"],
  llave: ["circle:7.5,15.5,4.5", "m10.7 12.3 9.3-9.3", "m16 7 3 3", "m13 10 2 2"],
  ordenar: ["circle:8,6,.9", "circle:16,6,.9", "circle:8,12,.9", "circle:16,12,.9", "circle:8,18,.9", "circle:16,18,.9"],
  detalles: ["rect:3.5,3.5,17,17,2.5", "M8 8.5h8", "M8 12.5h8", "M8 16.5h4"],
  tecla: ["rect:2.5,6,19,12,2", "M6.5 10h.01", "M10 10h.01", "M14 10h.01", "M17.5 10h.01", "M8 14h8"],
};

const RELLENOS = new Set(["mas", "ordenar", "arrancar", "parar"]);

function forma(definicion, i) {
  if (definicion.startsWith("circle:")) {
    const [cx, cy, r] = definicion.slice(7).split(",");
    return html`<circle key=${i} cx=${cx} cy=${cy} r=${r} />`;
  }
  if (definicion.startsWith("rect:")) {
    const [x, y, w, h, r] = definicion.slice(5).split(",");
    return html`<rect key=${i} x=${x} y=${y} width=${w} height=${h} rx=${r || 0} />`;
  }
  return html`<path key=${i} d=${definicion} />`;
}

export function Icono({ nombre, clase = "" }) {
  return html`<svg class=${`icono ${clase}`} viewBox="0 0 24 24" fill=${RELLENOS.has(nombre) ? "currentColor" : "none"}
    stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    ${(TRAZOS[nombre] || TRAZOS.detalles).map(forma)}
  </svg>`;
}

// La marca: un timón a medio sumergir. Sobre el agua, lo que se usa; debajo, la máquina.
const radios = (desde, hasta) => Array.from({ length: 8 }, (_, i) => {
  const a = (i * Math.PI) / 4;
  const punto = (r) => [32 + Math.cos(a) * r, 29.5 + Math.sin(a) * r].map((n) => n.toFixed(1)).join(" ");
  return `M${punto(desde)}L${punto(hasta)}`;
}).join("");

export const DIBUJO_SIMBOLO = `<rect width="64" height="64" fill="#0c2742"/><g fill="none" stroke="#fff" stroke-linecap="round">`
  + `<path d="${radios(0, 14)}" stroke-width="2.4"/><path d="${radios(15, 22.5)}" stroke-width="4.4"/>`
  + `<circle cx="32" cy="29.5" r="14.4" stroke-width="4.2"/></g><circle cx="32" cy="29.5" r="4.6" fill="#fff"/>`
  + `<path d="M0 42c8-4.5 13-4.5 21.3 0s13.3 4.5 21.4 0S56 37.5 64 42v22H0z" fill="#2c84b4" fill-opacity=".84"/>`;

export function Simbolo({ clase = "simbolo" }) {
  return html`<svg class=${clase} viewBox="0 0 64 64" aria-hidden="true" dangerouslySetInnerHTML=${{ __html: DIBUJO_SIMBOLO }}></svg>`;
}
