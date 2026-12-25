// Filas de contenedores, servicios y comprobaciones (se usan en Servicios y en el detalle de cada app).
import { html } from "../preact.js";
import { Icono } from "../iconos.js";
import { abrirRegistros, accionContenedor, accionUnidad } from "./acciones.js";
import { Barras, Chip, Menu, OpcionMenu, Punto, Tiempo, copiar } from "./comun.js";
import { bytes, dentroDe, duracion, fecha, hace, porcentaje } from "../formato.js";
import { estado } from "../almacen.js";

export function estadoContenedor(c) {
  if (c.estado === "running") {
    if (c.salud === "unhealthy") return { punto: "caido", texto: "No pasa la comprobación de salud" };
    if (c.salud === "starting") return { punto: "aviso", texto: "Arrancando" };
    return { punto: "ok", texto: `En marcha desde hace ${duracion(Date.now() / 1000 - c.iniciado)}` };
  }
  if (c.estado === "restarting") return { punto: "caido", texto: "Reiniciándose sin parar" };
  if (c.estado === "paused") return { punto: "aviso", texto: "En pausa" };
  const codigo = c.codigo_salida ? ` con código ${c.codigo_salida}` : "";
  const deberia = c.proyecto && c.politica !== "no";
  return { punto: deberia ? "caido" : "sin_vigilar", texto: `Parado${codigo} ${c.terminado ? hace(c.terminado) : ""}`.trim() };
}

// «120 MB, 0,4 % de CPU». La CPU es de todo el equipo, no de un núcleo.
export function textoConsumo(nombre) {
  const c = estado.metricas?.contenedores?.[nombre];
  if (!c) return "";
  return `${bytes(c.memoria)}${c.cpu != null ? `, ${porcentaje(c.cpu, 1)} de CPU` : ""}`;
}

function ordenActualizar(c) {
  return `cd ${c.carpeta} && docker compose pull ${c.servicio} && docker compose up -d ${c.servicio}`;
}

export function FilaContenedor({ contenedor: c, conApp = false }) {
  const e = estadoContenedor(c);
  const desfasado = Object.values(estado.datos?.compose || {}).some((p) => p.desfasados.includes(c.nombre));
  const nueva = (estado.datos?.imagenes || []).find((i) => i.viejos.includes(c.nombre));
  const consumo = c.estado === "running" ? textoConsumo(c.nombre) : "";
  const app = conApp ? estado.datos?.apps?.find((a) => a.contenedores.includes(c.nombre)) : null;
  return html`<div class="fila fila-contenedor">
    <div class="fila__principal">
      <${Punto} estado=${e.punto} etiqueta=${e.texto} />
      <div style=${{ minWidth: 0 }}>
        <div class="fila__nombre">${c.nombre}</div>
        <div class="fila__sub">${app ? app.nombre + ", " : ""}${c.imagen}</div>
      </div>
    </div>
    <div class="fila__sub apilable">${e.texto}${c.reinicios ? `, ${c.reinicios} reinicios` : ""}
      ${consumo && html`<div class="numeros">${consumo}</div>`}</div>
    <div class="chips ocultable">
      ${c.salud === "healthy" && html`<${Chip} tono="ok">sano<//>`}
      ${c.revision && html`<${Chip} titulo=${`Imagen construida desde ${c.revision}`}>${c.revision.slice(0, 7)}<//>`}
      ${desfasado && html`<${Chip} tono="aviso" titulo="El docker-compose.yml ha cambiado y este contenedor no">compose sin aplicar<//>`}
      ${nueva && html`<${Chip} tono=${c.watchtower ? "" : "info"} titulo=${`Hay una versión más nueva de ${nueva.imagen.split("@")[0]}. ${c.watchtower ? "La aplicará Watchtower." : "Se vio " + hace(nueva.desde) + "."}`}>imagen nueva<//>`}
      ${c.puertos.filter((p) => p.ip !== "::").slice(0, 2).map((p) => html`<${Chip} key=${p.publico} titulo=${`${p.ip}:${p.publico} → ${p.privado}`}>:${p.publico}<//>`)}
      ${c.watchtower && html`<${Chip} titulo="Watchtower lo actualiza solo">auto<//>`}
    </div>
    <div class="fila__fin">
      <button type="button" class="boton boton--pequeno" onClick=${() => abrirRegistros({ contenedor: c.nombre })}><${Icono} nombre="registros" /><span class="ocultable">Registros</span></button>
      <${Menu} etiqueta=${`Acciones de ${c.nombre}`}>
        ${c.estado === "running"
          ? html`<${OpcionMenu} icono="reiniciar" onClick=${() => accionContenedor(c.nombre, "reiniciar")}>Reiniciar<//>
                 <${OpcionMenu} icono="parar" peligro onClick=${() => accionContenedor(c.nombre, "parar")}>Parar<//>`
          : html`<${OpcionMenu} icono="arrancar" onClick=${() => accionContenedor(c.nombre, "arrancar")}>Arrancar<//>`}
        ${nueva && !nueva.imagen.includes("@") && c.proyecto && c.servicio && html`<${OpcionMenu} icono="copiar" onClick=${() => copiar(ordenActualizar(c))}>Copiar orden para actualizar<//>`}
        ${c.estado !== "running" && !c.proyecto && html`<${OpcionMenu} icono="papelera" peligro onClick=${() => accionContenedor(c.nombre, "eliminar")}>Eliminar<//>`}
      <//>
    </div>
  </div>`;
}

export function estadoUnidad(u) {
  const timer = u.nombre.endsWith(".timer");
  if (u.activo === "failed") return { punto: "caido", texto: "Ha fallado" };
  if (timer) {
    if (u.activo !== "active") return { punto: "aviso", texto: "Desactivada" };
    const ultima = u.ultima ? `última ${hace(u.ultima)}${u.ultimo_resultado && u.ultimo_resultado !== "success" ? " (falló)" : ""}` : "aún no se ha ejecutado";
    return { punto: u.ultimo_resultado && u.ultimo_resultado !== "success" ? "caido" : "ok", texto: `Próxima ${dentroDe(u.siguiente)}, ${ultima}` };
  }
  if (u.activo === "active") return { punto: "ok", texto: `En marcha desde hace ${duracion(Date.now() / 1000 - (u.desde || 0))}` };
  if (u.programada) return { punto: "sin_vigilar", texto: u.fin_ejecucion ? `Se ejecutó ${hace(u.fin_ejecucion)}${u.resultado !== "success" ? " y falló" : ""}` : "Se ejecuta con su programación" };
  return { punto: u.habilitada === "enabled" ? "caido" : "sin_vigilar", texto: "Parado" };
}

export function FilaUnidad({ unidad: u }) {
  const e = estadoUnidad(u);
  return html`<div class="fila fila-unidad">
    <div class="fila__principal">
      <${Punto} estado=${e.punto} etiqueta=${e.texto} />
      <div style=${{ minWidth: 0 }}>
        <div class="fila__nombre">${u.nombre}</div>
        <div class="fila__sub">${u.descripcion}</div>
      </div>
    </div>
    <div class="fila__sub apilable">${e.texto}</div>
    <div class="chips ocultable">
      <${Chip}>${u.usuario ? "usuario" : "sistema"}<//>
      ${u.memoria ? html`<${Chip} titulo="Memoria en uso">${bytes(u.memoria)}<//>` : null}
      ${u.reinicios ? html`<${Chip} tono="aviso">${u.reinicios} reinicios<//>` : null}
    </div>
    <div class="fila__fin">
      <button type="button" class="boton boton--pequeno" onClick=${() => abrirRegistros({ unidad: u.programada ? u.nombre : u.nombre, usuario: u.usuario })}><${Icono} nombre="registros" /><span class="ocultable">Registros</span></button>
      ${u.usuario && html`<${Menu} etiqueta=${`Acciones de ${u.nombre}`}>
        ${u.nombre.endsWith(".timer")
          ? html`<${OpcionMenu} icono="arrancar" onClick=${() => accionUnidad(u.activa_a || u.nombre.replace(".timer", ".service"), "arrancar")}>Ejecutar ahora<//>`
          : u.activo === "active"
            ? html`<${OpcionMenu} icono="reiniciar" onClick=${() => accionUnidad(u.nombre, "reiniciar")}>Reiniciar<//>
                   <${OpcionMenu} icono="parar" peligro onClick=${() => accionUnidad(u.nombre, "parar")}>Parar<//>`
            : html`<${OpcionMenu} icono="arrancar" onClick=${() => accionUnidad(u.nombre, "arrancar")}>${u.programada ? "Ejecutar ahora" : "Arrancar"}<//>`}
      <//>`}
    </div>
  </div>`;
}

export function FilaComprobacion({ comprobacion: c }) {
  const caida = Boolean(c.incidente);
  const punto = caida ? "caido" : c.ok ? "ok" : "aviso";
  return html`<div class="fila fila-comprobacion">
    <div class="fila__principal">
      <${Punto} estado=${punto} />
      <div style=${{ minWidth: 0 }}>
        <div class="fila__nombre">${c.nombre}</div>
        <div class=${`fila__sub ${caida ? "texto-critico" : ""}`}>
          ${caida ? `Caída desde hace ${duracion(Date.now() / 1000 - c.incidente.inicio)}: ${c.incidente.detalle || c.detalle}` : `${c.detalle}${c.ms != null ? ` en ${c.ms} ms` : ""}`}
        </div>
      </div>
    </div>
    <${Barras} barras=${c.barras} fina />
  </div>`;
}

export function Publico({ sondeo }) {
  if (!sondeo) return null;
  const texto = (s) => s.estado === "ok" ? `${s.detalle}, ${s.ms} ms` : s.estado === "bloqueado" ? "Bloqueado por el operador" : s.detalle;
  const tono = (s) => s.estado === "ok" ? "ok" : s.estado === "bloqueado" ? "aviso" : s.estado === "sin_dns" ? "" : "caido";
  return html`<div class="lista">
    ${["ipv4", "ipv6"].map((familia) => html`<div class="fila" key=${familia} style=${{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
      <div class="fila__principal">
        <${Punto} estado=${tono(sondeo[familia]) || "sin_vigilar"} />
        <div style=${{ minWidth: 0 }}>
          <div class="fila__nombre">Por ${familia === "ipv4" ? "IPv4" : "IPv6"}</div>
          <div class="fila__sub">${texto(sondeo[familia])}${sondeo[familia].ip ? ` (${sondeo[familia].ip})` : ""}</div>
        </div>
      </div>
      <span class="seccion__nota"><${Tiempo} ts=${sondeo.ts} /></span>
    </div>`)}
  </div>`;
}

export function textoFecha(ts) {
  return ts ? fecha(ts) : "nunca";
}
