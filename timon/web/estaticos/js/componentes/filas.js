// Contenedores, servicios, comprobaciones y accesos: cada uno en una línea, con lo que se puede hacer con él.
import { html } from "../preact.js";
import { useEstado } from "../almacen.js";
import { Enlace, rutaApp } from "../rutas.js";
import { abrirRegistros, accionContenedor, accionUnidad } from "./acciones.js";
import { BotonMenu, IconoApp, Situacion, copiar } from "./comun.js";
import { BarrasDia, Grafica, Medidor } from "./graficas.js";
import { FIJO, bytes, dentroDe, duracion, hace, plural, porcentaje } from "../formato.js";

const desdeHace = (ts) => duracion(Date.now() / 1000 - ts);

function estadoContenedor(c) {
  if (c.estado === "running") {
    if (c.salud === "unhealthy") return { nivel: "critico", texto: "No pasa su comprobación de salud" };
    if (c.salud === "starting") return { nivel: "aviso", texto: "Arrancando" };
    return { texto: `Lleva ${desdeHace(c.iniciado)} en marcha` };
  }
  if (c.estado === "restarting") return { nivel: "critico", texto: "Se reinicia sin parar" };
  if (c.estado === "paused") return { nivel: "aviso", texto: "En pausa" };
  const texto = `Parado${c.codigo_salida ? ` con código ${c.codigo_salida}` : ""}${c.terminado ? ` ${hace(c.terminado)}` : ""}`;
  return { nivel: c.proyecto && c.politica !== "no" && !c.una_vez ? "critico" : null, texto };
}

// Las que se usan por su identificador no tienen nombre que enseñar.
const nombreImagen = (imagen) => (/^(sha256:)?[0-9a-f]{12,64}$/.test(imagen || "") ? `imagen sin nombre (${imagen.replace("sha256:", "").slice(0, 12)})` : imagen);

// Si Compose lo ha perdido de vista hay que quitarlo antes, o fallará al encontrar el nombre cogido.
const ordenActualizar = (c) => `cd ${c.carpeta} && docker compose pull ${c.servicio} && ${c.perdido ? `docker rm -f ${c.nombre} && ` : ""}docker compose up -d ${c.servicio}`;

// En la página de una app basta con lo que gasta ahora. Fuera de ella va `app` (o null si no es de ninguna) y su `serie` de memoria en ese `periodo`.
export function FilaContenedor({ contenedor: c, app, serie, periodo }) {
  const { metricas, datos } = useEstado();
  const { nivel, texto } = estadoContenedor(c);
  const gasto = metricas?.contenedores?.[c.nombre];
  const lleno = gasto?.limite ? (100 * gasto.memoria) / gasto.limite : null;
  const nueva = (datos.imagenes || []).find((i) => i.viejos.includes(c.nombre));
  const desfasado = Object.values(datos.compose || {}).some((p) => p.desfasados.includes(c.nombre));
  const notas = [
    c.reinicios > 0 && plural(c.reinicios, "reinicio"),
    desfasado && "cambios del compose sin aplicar",
    c.perdido && "Compose no lo reconoce",
    nueva && (c.watchtower ? "hay imagen nueva; la pondrá Watchtower" : "hay imagen nueva"),
  ].filter(Boolean);
  const enMarcha = c.estado === "running";
  return html`<li class=${`fila fila--contenedor ${app === undefined ? "" : "fila--con-icono"}`}>
    ${app === null && html`<${IconoApp} tam="s" otro="contenedor" />`}
    ${app && html`<${Enlace} a=${rutaApp(app.id)} class="fila__icono" aria-label=${app.nombre} title=${app.nombre}><${IconoApp} app=${app} tam="s" /><//>`}
    <div class="fila__texto">
      <p class="fila__nombre">${c.nombre}</p>
      <p class="nota nota--una" title=${c.imagen}>${nombreImagen(c.imagen)}</p>
    </div>
    <div class="fila__estado"><${Situacion} nivel=${nivel}>${texto}<//>${notas.length > 0 && html`<p class="nota">${notas.join(", ")}</p>`}</div>
    <div class="fila__gasto">${gasto && enMarcha && html`<div>
      <p><span class="numeros">${bytes(gasto.memoria)}</span>${gasto.cpu != null && html`<span class="nota numeros">${porcentaje(gasto.cpu, 1)} de CPU</span>`}</p>
      ${lleno !== null && html`${!periodo && html`<${Medidor} valor=${lleno} tono=${lleno >= 90 ? "aviso" : ""} />`}<p class="nota">${porcentaje(lleno)} de ${bytes(gasto.limite)}</p>`}</div>`}
      ${serie && enMarcha && html`<${Grafica} mini puntos=${serie} desde=${periodo.desde} hasta=${periodo.hasta} max=${gasto?.limite || 1.6 * Math.max(1, ...serie.map((p) => p.v || 0))} formato=${bytes} etiqueta=${`Memoria de ${c.nombre}`} />`}
    </div>
    <div class="fila__acciones">
      <button type="button" class="boton" onClick=${() => abrirRegistros({ contenedor: c.nombre })}>Registros</button>
      <${BotonMenu} etiqueta=${`Más opciones de ${c.nombre}`} opciones=${() => [
        enMarcha && { texto: "Reiniciar", icono: "reiniciar", hacer: () => accionContenedor(c.nombre, "reiniciar") },
        !enMarcha && { texto: "Arrancar", icono: "arrancar", hacer: () => accionContenedor(c.nombre, "arrancar") },
        nueva && !nueva.imagen.includes("@") && c.proyecto && c.servicio && { texto: "Copiar la orden para actualizarlo", icono: "copiar", hacer: () => copiar(ordenActualizar(c)) },
        null,
        enMarcha && { texto: "Parar", icono: "parar", peligro: true, hacer: () => accionContenedor(c.nombre, "parar") },
        !enMarcha && !c.proyecto && { texto: "Eliminar", icono: "papelera", peligro: true, hacer: () => accionContenedor(c.nombre, "eliminar") },
      ]} />
    </div>
  </li>`;
}

function estadoUnidad(u) {
  if (u.activo === "failed") return { nivel: "critico", texto: "Ha fallado" };
  if (u.nombre.endsWith(".timer")) {
    if (u.activo !== "active") return { nivel: "aviso", texto: "Desactivada" };
    const fallo = u.ultimo_resultado && u.ultimo_resultado !== "success";
    return { nivel: fallo ? "critico" : null, texto: `${dentroDe(u.siguiente).replace(/^d/, "D").replace(/^a/, "A")}; la última, ${u.ultima ? hace(u.ultima) : "todavía ninguna"}${fallo ? ", falló" : ""}` };
  }
  if (u.activo === "active") return { texto: `Lleva ${desdeHace(u.desde || 0)} en marcha` };
  if (u.programada) return { nivel: u.resultado === "success" ? null : "critico", texto: u.fin_ejecucion ? `Se ejecutó ${hace(u.fin_ejecucion)}${u.resultado !== "success" ? " y falló" : ""}` : "Se ejecuta cuando le toca" };
  return { nivel: u.habilitada === "enabled" ? "critico" : null, texto: "Parado" };
}

export function FilaUnidad({ unidad: u }) {
  const { datos } = useEstado();
  const { nivel, texto } = estadoUnidad(u);
  const timer = u.nombre.endsWith(".timer");
  const destino = timer ? u.activa || u.activa_a || u.nombre.replace(".timer", ".service") : u.nombre;
  // De una tarea interesa lo que escribió el servicio que lanza, no el temporizador.
  const deQuien = datos.unidades.some((x) => x.nombre === destino && x.usuario === u.usuario) ? destino : u.nombre;
  return html`<li class="fila fila--unidad">
    <div class="fila__texto"><p class="fila__nombre">${u.nombre}</p><p class="nota nota--una">${u.descripcion}</p></div>
    <div class="fila__estado"><${Situacion} nivel=${nivel}>${texto}<//>
      ${(u.memoria || u.reinicios > 0) && html`<p class="nota">${[u.memoria && bytes(u.memoria), u.reinicios > 0 && plural(u.reinicios, "reinicio")].filter(Boolean).join(", ")}</p>`}</div>
    <div class="fila__acciones">
      <button type="button" class="boton" onClick=${() => abrirRegistros({ unidad: deQuien, usuario: u.usuario })}>Registros</button>
      ${u.usuario ? html`<${BotonMenu} etiqueta=${`Más opciones de ${u.nombre}`} opciones=${() => timer || u.programada
        ? [{ texto: "Ejecutar ahora", icono: "arrancar", hacer: () => accionUnidad(destino, "arrancar") }]
        : u.activo === "active"
          ? [{ texto: "Reiniciar", icono: "reiniciar", hacer: () => accionUnidad(u.nombre, "reiniciar") }, null, { texto: "Parar", icono: "parar", peligro: true, hacer: () => accionUnidad(u.nombre, "parar") }]
          : [{ texto: "Arrancar", icono: "arrancar", hacer: () => accionUnidad(u.nombre, "arrancar") }]} />`
        : html`<span class="hueco-menu"></span>`}
    </div>
  </li>`;
}

export function FilaComprobacion({ comprobacion: c }) {
  const caida = Boolean(c.incidente);
  return html`<li class="fila fila--comprobacion">
    <div class="fila__texto">
      <p class="fila__nombre">${c.nombre[0].toUpperCase() + c.nombre.slice(1)}</p>
      ${caida ? html`<${Situacion} nivel="critico">Falla desde hace ${desdeHace(c.incidente.inicio)}: ${c.incidente.detalle || c.detalle}<//>`
        : html`<p class="nota">${c.detalle}${c.ms != null ? ` en ${c.ms}${FIJO}ms` : ""}</p>`}
    </div>
    <${BarrasDia} barras=${c.barras} />
  </li>`;
}

const TEXTO_SONDEO = { bloqueado: "Bloqueada por el operador", sin_dns: "Sin dirección de este tipo" };

export function textoSondeo(s) {
  if (!s) return { texto: "Sin probar" };
  if (s.estado === "ok") return { texto: `Responde en ${s.ms}${FIJO}ms` };
  return { nivel: s.estado === "bloqueado" ? "aviso" : s.estado === "sin_dns" ? null : "critico", texto: TEXTO_SONDEO[s.estado] || s.detalle };
}
