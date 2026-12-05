// Arranque de la web: sesión, armazón (navegación lateral o pestañas), atajos y diálogos globales.
import { html, render, useEffect, useState } from "./preact.js";
import { Icono, Simbolo } from "./iconos.js";
import {
  api, aplicarTema, avisar, cambiar, cargarClaude, cargarEstado, cargarMetricas, conectar, desconectar, estado, guardarPreferenciaLocal,
  ir, preferenciasLocales, useEstado,
} from "./almacen.js";
import { Confirmacion, Dialogo, Tostadas, useAccion, BotonAccion } from "./componentes/comun.js";
import { VisorRegistros } from "./componentes/acciones.js";
import { DialogoSilenciados } from "./componentes/atencion.js";
import { Paleta, VISTAS } from "./componentes/paleta.js";
import { Inicio } from "./vistas/inicio.js";
import { Apps, PanelApp } from "./vistas/apps.js";
import { Codigo, PanelRepo } from "./vistas/codigo.js";
import { Servicios } from "./vistas/servicios.js";
import { Pendientes } from "./vistas/pendientes.js";
import { Servidor } from "./vistas/servidor.js";
import { Bitacora } from "./vistas/bitacora.js";
import { Claude } from "./vistas/claude.js";
import { DialogoClaude } from "./componentes/claude.js";
import { Entrar } from "./vistas/entrar.js";
import { duracion, hace, porcentaje } from "./formato.js";

const COMPONENTES = { inicio: Inicio, apps: Apps, codigo: Codigo, servicios: Servicios, pendientes: Pendientes, servidor: Servidor, bitacora: Bitacora, claude: Claude };
const MAC = /Mac|iPhone|iPad/.test(navigator.platform);

// Números junto a cada sección de la navegación.
function cuentas(datos, claude) {
  if (!datos) return {};
  const at = datos.atencion;
  const criticos = at.filter((a) => a.nivel === "critico").length;
  const avisos = at.filter((a) => a.nivel === "aviso").length;
  const caidasServicios = datos.comprobaciones.filter((c) => c.incidente).length
    + datos.contenedores.filter((c) => c.proyecto && c.estado !== "running").length
    + datos.unidades.filter((u) => u.activo === "failed").length;
  const repos = datos.repos.filter((r) => r.cambios?.total || r.delante || r.sin_subir).length;
  return {
    inicio: criticos ? { n: criticos, tono: "critico" } : avisos ? { n: avisos, tono: "aviso" } : null,
    apps: datos.apps.some((a) => a.estado === "caido") ? { n: datos.apps.filter((a) => a.estado === "caido").length, tono: "critico" } : null,
    codigo: repos ? { n: repos, tono: "aviso" } : null,
    servicios: caidasServicios ? { n: caidasServicios, tono: "critico" } : null,
    pendientes: datos.pendientes.vencidos ? { n: datos.pendientes.vencidos, tono: "aviso" } : datos.pendientes.abiertos ? { n: datos.pendientes.abiertos } : null,
    claude: claude?.trabajando ? { n: 1 + (claude.en_cola || 0), tono: "info" } : null,
    servidor: at.some((a) => a.categoria === "servidor" && a.nivel !== "info") ? { n: at.filter((a) => a.categoria === "servidor" && a.nivel !== "info").length, tono: "aviso" } : null,
  };
}

function Cuenta({ c }) {
  if (!c) return null;
  return html`<span class=${`cuenta ${c.tono ? "cuenta--" + c.tono : ""}`}>${c.n}</span>`;
}

function enlaceVista(id) {
  return id === "inicio" ? "/" : "/" + id;
}

function Riel() {
  const { ruta, datos, conectado, metricas, claude } = useEstado();
  const c = cuentas(datos, claude);
  const m = metricas || {};
  return html`<nav class="riel" aria-label="Secciones">
    <a class="marca" href="/" onClick=${(e) => { e.preventDefault(); ir("/"); }}><${Simbolo} /><span class="marca__nombre">Timón</span></a>
    <button type="button" class="buscador" onClick=${() => cambiar({ paleta: true })}>
      <${Icono} nombre="buscar" /><span>Buscar</span><span class="tecla">${MAC ? "⌘" : "Ctrl"} K</span>
    </button>
    <div class="nav">
      ${VISTAS.map((v) => html`<a key=${v.id} class="nav__enlace" href=${enlaceVista(v.id)} aria-current=${ruta.vista === v.id ? "page" : undefined}
        onClick=${(e) => { e.preventDefault(); ir(enlaceVista(v.id)); }}>
        <${Icono} nombre=${v.icono} /><span class="nav__texto">${v.texto}</span><${Cuenta} c=${c[v.id]} />
      </a>`)}
    </div>
    <div class="riel__pie">
      <div class="mini-servidor" title="CPU, memoria y temperatura ahora">
        <div><b>${porcentaje(m.cpu)}</b>CPU</div>
        <div><b>${porcentaje(m.memoria?.uso)}</b>Memoria</div>
        <div><b>${m.temperatura != null ? Math.round(m.temperatura) + " °C" : "—"}</b>Temp.</div>
      </div>
      <div class="separado">
        <span class=${`directo ${conectado ? "" : "directo--off"}`} title=${conectado ? "Recibiendo cambios al momento" : "Sin conexión en directo; reintentando"}>
          <span class="directo__punto"></span>${conectado ? "En directo" : "Reconectando…"}
        </span>
        <span class="riel__botones">
          <button type="button" class="boton boton--plano boton--pequeno boton--icono" aria-label="Atajos de teclado" title="Atajos de teclado (?)" onClick=${() => cambiar({ ayuda: true })}><${Icono} nombre="ayuda" /></button>
          <button type="button" class="boton boton--plano boton--pequeno boton--icono" aria-label="Ajustes" title="Ajustes" onClick=${() => cambiar({ ajustes: true })}><${Icono} nombre="ajustes" /></button>
        </span>
      </div>
    </div>
  </nav>`;
}

function BarraMovil() {
  return html`<header class="barra-movil">
    <a class="marca" href="/" onClick=${(e) => { e.preventDefault(); ir("/"); }}><${Simbolo} /><span class="marca__nombre">Timón</span></a>
    <div class="riel__botones">
      <button type="button" class="boton boton--plano boton--icono" aria-label="Buscar" onClick=${() => cambiar({ paleta: true })}><${Icono} nombre="buscar" /></button>
      <button type="button" class="boton boton--plano boton--icono" aria-label="Ajustes" onClick=${() => cambiar({ ajustes: true })}><${Icono} nombre="ajustes" /></button>
    </div>
  </header>`;
}

const PESTANAS = ["inicio", "apps", "codigo", "pendientes"];

function Pestanas() {
  const { ruta, datos, claude } = useEstado();
  const c = cuentas(datos, claude);
  const enMas = !PESTANAS.includes(ruta.vista);
  return html`<nav class="pestanas" aria-label="Secciones">
    ${PESTANAS.map((id) => {
      const v = VISTAS.find((x) => x.id === id);
      return html`<a key=${id} class="pestana" href=${enlaceVista(id)} aria-current=${ruta.vista === id ? "page" : undefined}
        onClick=${(e) => { e.preventDefault(); ir(enlaceVista(id)); }}>
        <${Icono} nombre=${v.icono} />${v.texto}<${Cuenta} c=${c[id]} />
      </a>`;
    })}
    <button type="button" class="pestana" aria-current=${enMas ? "page" : undefined} onClick=${() => cambiar({ mas: true })}>
      <${Icono} nombre="menu" />Más<${Cuenta} c=${c.claude || c.servicios || c.servidor} />
    </button>
  </nav>`;
}

function HojaMas() {
  const { mas, datos, claude } = useEstado();
  if (!mas) return null;
  const c = cuentas(datos, claude);
  const cerrar = () => cambiar({ mas: false });
  return html`<${Dialogo} alCerrar=${cerrar} etiqueta="Más secciones">
    <div class="nav">
      ${VISTAS.filter((v) => !PESTANAS.includes(v.id)).map((v) => html`<a key=${v.id} class="nav__enlace" href=${enlaceVista(v.id)}
        onClick=${(e) => { e.preventDefault(); cerrar(); ir(enlaceVista(v.id)); }}>
        <${Icono} nombre=${v.icono} /><span class="nav__texto">${v.texto}</span><${Cuenta} c=${c[v.id]} />
      </a>`)}
      <button type="button" class="nav__enlace" style=${{ border: 0, background: "none", width: "100%" }} onClick=${() => { cerrar(); cambiar({ ajustes: true }); }}>
        <${Icono} nombre="ajustes" /><span class="nav__texto" style=${{ textAlign: "left" }}>Ajustes</span>
      </button>
    </div>
  <//>`;
}

function Ayuda() {
  const { ayuda } = useEstado();
  if (!ayuda) return null;
  const cerrar = () => cambiar({ ayuda: false });
  const filas = [
    [[MAC ? "⌘" : "Ctrl", "K"], "Buscar apps, repos, registros y acciones"],
    [["/"], "Buscar también"],
    [["g", "i"], "Ir a Inicio"], [["g", "a"], "Ir a Apps"], [["g", "c"], "Ir a Código"], [["g", "s"], "Ir a Servicios"],
    [["g", "p"], "Ir a Pendientes"], [["g", "v"], "Ir a Servidor"], [["g", "b"], "Ir a Bitácora"], [["g", "l"], "Ir a Claude"],
    [["n"], "Nuevo pendiente"], [["r"], "Volver a comprobarlo todo"], [["Esc"], "Cerrar paneles y diálogos"],
  ];
  return html`<${Dialogo} alCerrar=${cerrar} etiqueta="Atajos de teclado">
    <h2 class="dialogo__titulo">Atajos de teclado</h2>
    <div class="ayuda-teclas" style=${{ marginTop: "14px" }}>
      ${filas.map(([teclas, texto]) => html`<span>${teclas.map((t) => html`<span class="tecla">${t}</span> `)}</span><span>${texto}</span>`)}
    </div>
    <div class="dialogo__botones"><button type="button" class="boton" onClick=${cerrar}>Cerrar</button></div>
  <//>`;
}

function Ajustes() {
  const { ajustes, preferencias, datos, sesion } = useEstado();
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [ocupado, lanzar] = useAccion();
  if (!ajustes) return null;
  const cerrar = () => cambiar({ ajustes: false });
  const tema = preferencias.tema || "sistema";
  const elegirTema = (valor) => { guardarPreferenciaLocal("tema", valor); aplicarTema(valor); };
  const notificaciones = async (activar) => {
    if (activar && "Notification" in window && Notification.permission !== "granted") {
      const permiso = await Notification.requestPermission();
      if (permiso !== "granted") { avisar("El navegador no ha dado permiso para avisar.", { tono: "critico" }); return; }
    }
    guardarPreferenciaLocal("notificaciones", activar);
  };
  const cambiarClave = (e) => {
    e.preventDefault();
    lanzar("clave", async () => {
      await api("/api/clave", { metodo: "POST", cuerpo: { actual, nueva } });
      setActual(""); setNueva("");
    }, { exito: "Clave cambiada. Las demás sesiones se han cerrado." });
  };
  const salir = async () => {
    await api("/api/salir", { metodo: "POST" });
    desconectar();
    cambiar({ ajustes: false, datos: null, sesion: { ...sesion, autenticado: false } });
  };
  const fuentes = Object.entries(datos?.fuentes || {}).sort(([a], [b]) => a.localeCompare(b));
  return html`<${Dialogo} alCerrar=${cerrar} etiqueta="Ajustes">
    <h2 class="dialogo__titulo">Ajustes</h2>
    <div class="pila" style=${{ gap: "22px", marginTop: "14px" }}>
      <section class="pila">
        <strong>Tema</strong>
        <div class="filtros" role="group" aria-label="Tema">
          ${[["sistema", "Como el sistema"], ["dia", "Día"], ["noche", "Noche"]].map(([v, t]) => html`<button type="button" class="filtro" aria-pressed=${tema === v ? "true" : "false"} onClick=${() => elegirTema(v)}>${t}</button>`)}
        </div>
      </section>
      <section class="pila">
        <label class="separado" style=${{ justifyContent: "flex-start", gap: "10px" }}>
          <input type="checkbox" checked=${Boolean(preferencias.notificaciones)} onChange=${(e) => notificaciones(e.target.checked)} />
          <span><strong>Avisos del navegador</strong><br /><span class="texto-2">Cuando algo se cae y tienes Timón abierto en otra pestaña. No sale nada de tu servidor.</span></span>
        </label>
      </section>
      <section class="pila">
        <strong>Cambiar la clave</strong>
        <form class="pila" onSubmit=${cambiarClave}>
          <input class="entrada" type="password" autocomplete="current-password" placeholder="Clave actual" value=${actual} onInput=${(e) => setActual(e.target.value)} required aria-label="Clave actual" />
          <input class="entrada" type="password" autocomplete="new-password" placeholder="Clave nueva (10 caracteres o más)" minlength="10" value=${nueva} onInput=${(e) => setNueva(e.target.value)} required aria-label="Clave nueva" />
          <div><${BotonAccion} tipo="submit" ocupado=${ocupado === "clave"}>Cambiar clave<//></div>
        </form>
      </section>
      <section class="pila">
        <strong>De dónde salen los datos</strong>
        <dl class="datos">
          ${fuentes.map(([nombre, f]) => html`<dt key=${nombre}>${nombre}</dt><dd key=${nombre + "v"} class=${f.error ? "texto-critico" : ""}>${f.error || `${hace(f.ts)}, ${f.duracion < 1 ? Math.round(f.duracion * 1000) + " ms" : duracion(f.duracion)}`}</dd>`)}
        </dl>
        <p class="seccion__nota">Timón ${sesion?.version}${datos?.equipo ? ` en ${datos.equipo}` : ""}. La configuración está en ~/.config/timon/timon.toml.</p>
      </section>
    </div>
    <div class="dialogo__botones">
      <button type="button" class="boton boton--plano" onClick=${salir}><${Icono} nombre="salir" />Salir</button>
      <button type="button" class="boton boton--primario" onClick=${cerrar}>Hecho</button>
    </div>
  <//>`;
}

// Título de la pestaña y favicon con el estado general.
function useTituloYFavicon(datos) {
  useEffect(() => {
    if (!datos) return;
    const criticos = datos.atencion.filter((a) => a.nivel === "critico").length;
    document.title = criticos ? `(${criticos}) Timón` : "Timón";
    const color = criticos ? "#c62828" : datos.portada.tono === "aviso" ? "#d98a00" : "#0f7b4e";
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><g stroke="#e8590c" stroke-width="2.6" stroke-linecap="round">${
      Array.from({ length: 8 }, (_, i) => { const a = (i * Math.PI) / 4; return `<line x1="${16 + Math.cos(a) * 3.4}" y1="${16 + Math.sin(a) * 3.4}" x2="${16 + Math.cos(a) * 14.2}" y2="${16 + Math.sin(a) * 14.2}"/>`; }).join("")
    }</g><circle cx="16" cy="16" r="9.4" fill="none" stroke="#0e2a3b" stroke-width="2.6"/><circle cx="16" cy="16" r="5" fill="${color}"/></svg>`;
    let enlace = document.querySelector("link[rel=icon]");
    if (!enlace) { enlace = document.createElement("link"); enlace.rel = "icon"; document.head.append(enlace); }
    enlace.href = "data:image/svg+xml," + encodeURIComponent(svg);
  }, [datos?.version, datos?.portada?.tono]);
}

// Atajos de teclado globales.
function useAtajos() {
  useEffect(() => {
    let prefijo = false;
    let temporizador = null;
    const escribiendo = (e) => e.target.closest?.("input, textarea, select, [contenteditable]");
    const tecla = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        cambiar({ paleta: !estado.paleta });
        return;
      }
      if (escribiendo(e) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (document.querySelector("[aria-modal='true']")) return;
      if (prefijo) {
        prefijo = false;
        const vista = VISTAS.find((v) => v.tecla === e.key);
        if (vista) { e.preventDefault(); ir(enlaceVista(vista.id)); }
        return;
      }
      if (e.key === "g") { prefijo = true; clearTimeout(temporizador); temporizador = setTimeout(() => { prefijo = false; }, 1200); }
      else if (e.key === "/") { e.preventDefault(); cambiar({ paleta: true }); }
      else if (e.key === "?") { cambiar({ ayuda: true }); }
      else if (e.key === "n") {
        e.preventDefault();
        ir("/pendientes");
        setTimeout(() => window.dispatchEvent(new Event("timon:nuevo-pendiente")), 50);
      } else if (e.key === "r") {
        api("/api/actualizar", { metodo: "POST", cuerpo: {} }).then(() => avisar("Comprobando todo de nuevo…")).catch(() => {});
      }
    };
    document.addEventListener("keydown", tecla);
    return () => document.removeEventListener("keydown", tecla);
  }, []);
}

function Marco() {
  const { ruta, datos } = useEstado();
  useTituloYFavicon(datos);
  useAtajos();
  const Vista = COMPONENTES[ruta.vista] || Inicio;
  return html`<div class="marco">
    <${Riel} />
    <div>
      <${BarraMovil} />
      <main class="contenido" id="contenido">
        ${datos ? html`<${Vista} />` : html`<div class="cargando">Leyendo el estado de todo…</div>`}
      </main>
    </div>
    <${Pestanas} />
    ${datos && ruta.app && html`<${PanelApp} id=${ruta.app} />`}
    ${datos && ruta.repo && html`<${PanelRepo} nombre=${ruta.repo} />`}
    <${VisorRegistros} />
    <${DialogoClaude} />
    <${Paleta} />
    <${Ajustes} />
    <${Ayuda} />
    <${HojaMas} />
    <${DialogoSilenciados} />
    <${Confirmacion} />
    <${Tostadas} />
  </div>`;
}

async function alEntrar() {
  try {
    const preferencias = await api("/api/preferencias");
    cambiar({ preferencias: { ...estado.preferencias, ...preferencias } });
  } catch {
    /* sin preferencias guardadas */
  }
  await cargarEstado();
  cargarMetricas().catch(() => {});
  cargarClaude().catch(() => {});
  conectar();
}

function Raiz() {
  const { sesion } = useEstado();
  if (!sesion) return html`<div class="cargando">Timón</div>`;
  if (!sesion.autenticado) return html`<${Entrar} alEntrar=${alEntrar} />`;
  return html`<${Marco} />`;
}

async function arrancar() {
  const locales = preferenciasLocales();
  cambiar({ preferencias: { ...locales } });
  aplicarTema(locales.tema);
  render(html`<${Raiz} />`, document.getElementById("timon"));
  try {
    const sesion = await api("/api/sesion");
    cambiar({ sesion });
    if (sesion.autenticado) await alEntrar();
  } catch (error) {
    cambiar({ sesion: { autenticado: false, tiene_clave: true } });
    avisar(error.message, { tono: "critico" });
  }
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
}

arrancar();
