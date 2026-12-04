// Formato de números, tamaños y fechas en castellano.

const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];

export function plural(n, singular, plural = singular + "s") {
  return `${n} ${n === 1 ? singular : plural}`;
}

export function duracion(segundos) {
  const s = Math.max(0, Math.round(segundos));
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) {
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return m ? `${h} h ${m} min` : `${h} h`;
  }
  const d = Math.floor(s / 86400);
  return d === 1 ? "1 día" : `${d} días`;
}

export function hace(ts, ahora = Date.now() / 1000) {
  if (!ts) return "";
  const s = ahora - ts;
  if (s < 0) return `dentro de ${duracion(-s)}`;
  if (s < 45) return "ahora mismo";
  return `hace ${duracion(s)}`;
}

export function dentroDe(ts, ahora = Date.now() / 1000) {
  if (!ts) return "";
  const s = ts - ahora;
  if (s <= 0) return "ahora";
  return `dentro de ${duracion(s)}`;
}

export function hora(ts) {
  return new Date(ts * 1000).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
}

export function fecha(ts, ahora = new Date()) {
  const d = new Date(ts * 1000);
  const hoy = new Date(ahora);
  const ayer = new Date(ahora);
  ayer.setDate(ayer.getDate() - 1);
  if (d.toDateString() === hoy.toDateString()) return `hoy a las ${hora(ts)}`;
  if (d.toDateString() === ayer.toDateString()) return `ayer a las ${hora(ts)}`;
  const anio = d.getFullYear() !== hoy.getFullYear() ? ` de ${d.getFullYear()}` : "";
  return `el ${d.getDate()} de ${MESES[d.getMonth()]}${anio} a las ${hora(ts)}`;
}

export function dia(ts, ahora = new Date()) {
  const d = new Date(ts * 1000);
  const hoy = new Date(ahora);
  const ayer = new Date(ahora);
  ayer.setDate(ayer.getDate() - 1);
  if (d.toDateString() === hoy.toDateString()) return "Hoy";
  if (d.toDateString() === ayer.toDateString()) return "Ayer";
  const texto = `${DIAS[d.getDay()]} ${d.getDate()} de ${MESES[d.getMonth()]}`;
  return texto[0].toUpperCase() + texto.slice(1);
}

export function fechaLarga(ahora = new Date()) {
  const texto = `${DIAS[ahora.getDay()]} ${ahora.getDate()} de ${MESES[ahora.getMonth()]}`;
  return texto[0].toUpperCase() + texto.slice(1);
}

// Fecha de vencimiento (AAAA-MM-DD) relativa a hoy.
export function vence(iso) {
  if (!iso) return "";
  const [a, m, d] = iso.split("-").map(Number);
  const objetivo = new Date(a, m - 1, d);
  const hoy = new Date();
  hoy.setHours(0, 0, 0, 0);
  const dias = Math.round((objetivo - hoy) / 86400000);
  if (dias === 0) return "hoy";
  if (dias === 1) return "mañana";
  if (dias === -1) return "ayer";
  if (dias > 1 && dias < 7) return `el ${DIAS[objetivo.getDay()]}`;
  if (dias < 0) return `hace ${plural(-dias, "día")}`;
  return `el ${d} de ${MESES[m - 1]}${a !== hoy.getFullYear() ? ` de ${a}` : ""}`;
}

export function hoyIso(desplazamiento = 0) {
  const d = new Date();
  d.setDate(d.getDate() + desplazamiento);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function bytes(valor) {
  if (valor == null) return "—";
  const unidades = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = valor;
  while (v >= 1024 && i < unidades.length - 1) {
    v /= 1024;
    i++;
  }
  const decimales = v < 10 && i >= 2 ? 1 : 0;
  return `${v.toLocaleString("es-ES", { maximumFractionDigits: decimales, minimumFractionDigits: decimales })} ${unidades[i]}`;
}

export function velocidad(bps) {
  if (bps == null) return "—";
  return `${bytes(bps)}/s`;
}

export function porcentaje(valor, decimales = 0) {
  if (valor == null) return "—";
  return `${Number(valor).toLocaleString("es-ES", { maximumFractionDigits: decimales, minimumFractionDigits: decimales })} %`;
}

export function host(url) {
  if (!url) return "";
  try {
    const u = new URL(url);
    if (["127.0.0.1", "localhost"].includes(u.hostname)) return `local :${u.port}`;
    return u.host;
  } catch {
    return url;
  }
}

export function sinTildes(texto) {
  return (texto || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

export function fechaIso(texto) {
  return texto ? new Date(texto).getTime() / 1000 : null;
}
