// Iconos de trazo (24×24). Dibujados a mano en el estilo de Lucide.
import { html } from "./preact.js";

const TRAZOS = {
  inicio: ["circle:12,12,10", "M16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88z"],
  apps: ["rect:3,3,7,7,1.5", "rect:14,3,7,7,1.5", "rect:3,14,7,7,1.5", "rect:14,14,7,7,1.5"],
  codigo: ["M6 3v12", "circle:18,6,3", "circle:6,18,3", "M18 9a9 9 0 0 1-9 9"],
  servicios: ["rect:2,3,20,7,2", "rect:2,14,20,7,2", "M6 6.5h.01", "M6 17.5h.01", "M10 6.5h4", "M10 17.5h4"],
  pendientes: ["m3 7 2 2 4-4", "m3 17 2 2 4-4", "M13 6h8", "M13 12h8", "M13 18h8"],
  servidor: ["rect:4,4,16,16,2", "rect:9,9,6,6,1", "M9 1v3", "M15 1v3", "M9 20v3", "M15 20v3", "M20 9h3", "M20 14h3", "M1 9h3", "M1 14h3"],
  bitacora: ["M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8", "M3 3v5h5", "M12 7v5l4 2"],
  buscar: ["circle:11,11,7.5", "m21 21-4.35-4.35"],
  externo: ["M15 3h6v6", "M10 14 21 3", "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"],
  reiniciar: ["M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8", "M21 3v5h-5"],
  registros: ["m4 17 6-6-6-6", "M12 19h8"],
  mas: ["circle:5,12,1", "circle:12,12,1", "circle:19,12,1"],
  cerrar: ["M18 6 6 18", "m6 6 12 12"],
  check: ["M20 6 9 17l-5-5"],
  silenciar: ["M8.7 3A6 6 0 0 1 18 8a21.3 21.3 0 0 0 .6 5", "M17 17H3s3-2 3-9a4.67 4.67 0 0 1 .3-1.7", "M10.3 21a1.94 1.94 0 0 0 3.4 0", "m2 2 20 20"],
  estrella: ["M12 2.5l2.94 5.96 6.56.95-4.75 4.63 1.12 6.53L12 17.5l-5.87 3.07 1.12-6.53L2.5 9.41l6.56-.95z"],
  sol: ["circle:12,12,4", "M12 2v2", "M12 20v2", "m4.93 4.93 1.41 1.41", "m17.66 17.66 1.41 1.41", "M2 12h2", "M20 12h2", "m6.34 17.66-1.41 1.41", "m19.07 4.93-1.41 1.41"],
  luna: ["M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"],
  salir: ["M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4", "m16 17 5-5-5-5", "M21 12H9"],
  traer: ["M12 3v12", "m7 10 5 5 5-5", "M5 21h14"],
  pr: ["circle:18,18,3", "circle:6,6,3", "M13 6h3a2 2 0 0 1 2 2v7", "M6 9v12"],
  arrancar: ["M6 3.5v17l14-8.5z"],
  parar: ["rect:6,6,12,12,1.5"],
  papelera: ["M3 6h18", "M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6", "M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"],
  copiar: ["rect:8,8,14,14,2", "M4 16a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2"],
  derecha: ["m9 18 6-6-6-6"],
  ajustes: ["M4 21v-7", "M4 10V3", "M12 21v-9", "M12 8V3", "M20 21v-5", "M20 12V3", "M1 14h6", "M9 8h6", "M17 16h6"],
  añadir: ["M5 12h14", "M12 5v14"],
  calendario: ["rect:3,4,18,18,2", "M16 2v4", "M8 2v4", "M3 10h18"],
  bandera: ["M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z", "M4 22v-7"],
  globo: ["circle:12,12,10", "M2 12h20", "M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"],
  contenedor: ["M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z", "m3.3 7 8.7 5 8.7-5", "M12 22V12"],
  disco: ["M22 12H2", "M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z", "M6 16h.01", "M10 16h.01"],
  copia: ["rect:2,3,20,5,1", "M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8", "M10 12h4"],
  ayuda: ["circle:12,12,10", "M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3", "M12 17h.01"],
  actualizar: ["M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8", "M21 3v5h-5", "M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16", "M8 16H3v5"],
  actividad: ["M22 12h-4l-3 9L9 3l-3 9H2"],
  nota: ["M12 20h9", "M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"],
  puerto: ["M12 22v-5", "M9 8V2", "M15 8V2", "M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"],
  reloj: ["circle:12,12,10", "M12 6v6l4 2"],
  rayo: ["M13 2 3 14h9l-1 8 10-12h-9l1-8z"],
  menu: ["M4 6h16", "M4 12h16", "M4 18h16"],
  aviso: ["m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z", "M12 9v4", "M12 17h.01"],
  rama: ["M6 3v12", "circle:18,6,3", "circle:6,18,3", "M18 9a9 9 0 0 1-9 9"],
  claude: ["M12 3.5 13.8 9a1.5 1.5 0 0 0 1 1l5.7 1.9-5.7 1.9a1.5 1.5 0 0 0-1 1L12 20.5l-1.8-5.7a1.5 1.5 0 0 0-1-1L3.5 11.9l5.7-1.9a1.5 1.5 0 0 0 1-1z", "M19 3v3", "M20.5 4.5h-3"],
  subir: ["M12 21V9", "m7 14 5-5 5 5", "M5 3h14"],
  candado: ["rect:4,11,16,10,2", "M8 11V7a4 4 0 0 1 8 0v4"],
};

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

export function Icono({ nombre, clase = "", titulo }) {
  const trazos = TRAZOS[nombre] || TRAZOS.ayuda;
  const relleno = nombre === "arrancar" || nombre === "estrella-llena";
  return html`<svg class=${`icono ${clase}`} viewBox="0 0 24 24" fill=${relleno ? "currentColor" : "none"}
    stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
    aria-hidden=${titulo ? undefined : "true"} role=${titulo ? "img" : undefined}>
    ${titulo && html`<title>${titulo}</title>`}
    ${trazos.map(forma)}
  </svg>`;
}

// El timón: aro, cabillas y cubo. Es la marca de la app.
export function Simbolo({ clase = "marca__simbolo" }) {
  const cabillas = Array.from({ length: 8 }, (_, i) => {
    const a = (i * Math.PI) / 4;
    const x1 = 16 + Math.cos(a) * 3.4, y1 = 16 + Math.sin(a) * 3.4;
    const x2 = 16 + Math.cos(a) * 14.2, y2 = 16 + Math.sin(a) * 14.2;
    return html`<line key=${i} x1=${x1.toFixed(2)} y1=${y1.toFixed(2)} x2=${x2.toFixed(2)} y2=${y2.toFixed(2)} />`;
  });
  return html`<svg class=${clase} viewBox="0 0 32 32" aria-hidden="true">
    <g stroke="var(--senal)" stroke-width="2.6" stroke-linecap="round" fill="none">${cabillas}</g>
    <circle cx="16" cy="16" r="9.4" fill="none" stroke="var(--tinta)" stroke-width="2.6" />
    <circle cx="16" cy="16" r="3.4" fill="var(--tinta)" />
  </svg>`;
}
