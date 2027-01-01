// Ajustes: lo de este navegador, quién tiene la sesión abierta, la contraseña, los atajos y de dónde salen los datos.
import { html, useEffect, useState } from "../preact.js";
import { api, aplicarTema, avisar, cambiar, comprobarTodo, desconectar, estado, guardarPreferenciaLocal, useEstado } from "../almacen.js";
import { BotonAccion, Cabecera, Opciones, Situacion, Tiempo, useAccion } from "../componentes/comun.js";
import { Llaves } from "../componentes/llaves.js";
import { SECCIONES } from "../componentes/secciones.js";
import { duracion } from "../formato.js";
import { alSitio } from "../rutas.js";

function Navegador() {
  const { preferencias } = useEstado();
  const elegirTema = (tema) => { guardarPreferenciaLocal("tema", tema); aplicarTema(tema); };
  const notificar = async (e) => {
    const activar = e.target.checked;
    if (activar && (!("Notification" in window) || await Notification.requestPermission() !== "granted")) {
      e.target.checked = false;
      return avisar("El navegador no deja avisar. Cámbialo en los permisos de esta página.", { tono: "critico" });
    }
    return guardarPreferenciaLocal("notificaciones", activar);
  };
  return html`<section><h2>En este navegador</h2>
    <div class="ajuste"><p>Tema</p><${Opciones} etiqueta="Tema" valor=${preferencias.tema || "sistema"} alElegir=${elegirTema} opciones=${[["sistema", "El del equipo"], ["dia", "Día"], ["noche", "Noche"]]} /></div>
    <div class="ajuste"><div><p>Las apps se abren</p><p class="nota">Con Timón instalado en el móvil, siempre aquí mismo.</p></div>
      <${Opciones} etiqueta="Dónde se abren las apps" valor=${preferencias.abrir || "nueva"} alElegir=${(v) => guardarPreferenciaLocal("abrir", v)} opciones=${[["nueva", "En otra pestaña"], ["misma", "Aquí mismo"]]} /></div>
    <label class="casilla-texto"><input type="checkbox" checked=${Boolean(preferencias.notificaciones)} onChange=${notificar} />
      <span>Avisarme cuando se caiga algo<small>Con Timón abierto en otra pestaña. El aviso lo pone este navegador: no sale nada de tu servidor.</small></span></label>
  </section>`;
}

const COMO = { llave: ", con una llave de acceso", codigo: ", con un código de recuperación", clave: "" };

function Sesiones({ sesiones, recargar }) {
  const [ocupado, lanzar] = useAccion();
  return html`<section id="sesiones"><h2>Sesiones abiertas</h2>
    <ul class="lista">${sesiones.map((s) => html`<li key=${s.creada + s.agente + s.ip} class="fila"><div class="fila__texto">
      <p>${s.navegador}${s.actual ? html` <span class="nota">(esta)</span>` : ""}</p>
      <p class="nota">Desde ${s.ip}${COMO[s.metodo]}, usada <${Tiempo} ts=${s.usada} /></p></div></li>`)}</ul>
    ${sesiones.length > 1 && html`<p><${BotonAccion} ocupado=${ocupado} onClick=${() => lanzar("cerrar", async () => { await api("/api/sesiones/cerrar-otras", { metodo: "POST" }); await recargar(); }, { exito: "Solo queda abierta esta sesión." })}>Cerrar las demás<//></p>`}
  </section>`;
}

function Contrasena() {
  const { sesion } = useEstado();
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [ocupado, lanzar] = useAccion();
  if (sesion.clave_de_centinela) {
    return html`<section><h2>Contraseña</h2><p>Se entra con la de Centinela. Para cambiarla, en la terminal del servidor y desde la carpeta de Centinela: <code>python3 -m centinela clave</code></p>
      <p class="nota">Al cambiarla se cierran todas las sesiones de Timón.</p></section>`;
  }
  const guardar = (e) => {
    e.preventDefault();
    lanzar("clave", async () => {
      await api("/api/clave", { metodo: "POST", cuerpo: { actual, nueva } });
      setActual("");
      setNueva("");
    }, { exito: "Contraseña cambiada. Las demás sesiones se han cerrado." });
  };
  return html`<section><h2>Contraseña</h2>
    ${sesion.valen_dos_claves && html`<p>Valen dos: la de Timón y la de Centinela. Aquí se cambia la de Timón; la de Centinela sigue igual.</p>`}
    <form class="formulario" onSubmit=${guardar}>
    <input type="text" name="usuario" autocomplete="username" value="timon" hidden readonly tabindex="-1" />
    <div class="formulario__par">
      <label class="etiquetado"><span>La de ahora</span><input class="campo" type="password" autocomplete="current-password" required value=${actual} onInput=${(e) => setActual(e.target.value)} /></label>
      <label class="etiquetado"><span>La nueva</span><input class="campo" type="password" autocomplete="new-password" required minlength="16" value=${nueva} onInput=${(e) => setNueva(e.target.value)} /><small>16 caracteres o más.</small></label>
    </div>
    <div><${BotonAccion} tipo="submit" ocupado=${ocupado}>Cambiar contraseña<//></div>
  </form></section>`;
}

function Teclado() {
  const mando = /Mac|iPhone|iPad/.test(navigator.platform) ? "Cmd" : "Ctrl";
  const atajos = [[[mando, "K"], "Abrir una app o buscar"], [["/"], "Lo mismo, con una sola tecla"], ...SECCIONES.map((s) => [["g", s.tecla], `Ir a ${s.texto}`]),
    [["n"], "Apuntar algo que hacer"], [["r"], "Comprobarlo todo otra vez"], [["?"], "Ver esta lista"]];
  return html`<section id="teclado"><h2>Atajos de teclado</h2>
    <dl class="atajos">${atajos.map(([teclas, texto]) => html`<div key=${texto}><dt>${teclas.map((t, i) => html`${i ? " " : ""}<kbd>${t}</kbd>`)}</dt><dd>${texto}</dd></div>`)}</dl></section>`;
}

const FUENTES = {
  centinela: "Comprobaciones de Centinela", docker: "Contenedores", consumo: "Lo que gasta cada contenedor", imagenes: "Imágenes nuevas", compose: "Ficheros compose", docker_disco: "Espacio de Docker",
  systemd: "Servicios y tareas", git: "Repos de este equipo", github: "GitHub", sistema: "Medidas del servidor", copias: "Copias de seguridad", publicos: "Acceso desde internet", puertos: "Puertos",
  puerta: "La puerta de las webs",
};

function Datos() {
  const { datos, sesion } = useEstado();
  const [ocupado, lanzar] = useAccion();
  const fuentes = Object.entries(datos.fuentes || {});
  const malas = fuentes.filter(([, f]) => f.error);
  return html`<section id="datos"><h2>De dónde salen los datos</h2>
    <p>${malas.length ? `${malas.length} de ${fuentes.length} fuentes no responden.` : `Las ${fuentes.length} fuentes responden.`}</p>
    ${malas.length > 0 && html`<dl class="datos">${malas.map(([id, f]) => html`<dt key=${id}>${FUENTES[id] || id}</dt><dd><${Situacion} nivel="aviso">${f.error}<//></dd>`)}</dl>`}
    <details class="plegable"><summary>Ver cuándo se leyó cada una</summary>
      <dl class="datos">${fuentes.map(([id, f]) => html`<dt key=${id}>${FUENTES[id] || id}</dt><dd><${Tiempo} ts=${f.ts} />${f.duracion >= 1 ? html`<span class="nota">, tardó ${duracion(f.duracion)}</span>` : null}</dd>`)}</dl></details>
    <p><${BotonAccion} icono="actualizar" ocupado=${ocupado} onClick=${() => lanzar("todo", comprobarTodo)}>Comprobar todo ahora<//></p>
    <p class="nota">Timón ${sesion.version}${datos.equipo ? ` en ${datos.equipo}` : ""}. Se configura en <code>~/.config/timon/timon.toml</code>.</p>
  </section>`;
}

async function salir() {
  await api("/api/salir", { metodo: "POST" }).catch(() => {}); // si ya estaba cerrada, se sale igual
  desconectar();
  cambiar({ datos: null, metricas: null, historial: null, encargos: null, claude: null, sesion: { ...estado.sesion, autenticado: false } });
}

async function leerAcceso() {
  const [{ llaves, codigos }, { sesiones }] = await Promise.all([api("/api/llaves"), api("/api/sesiones")]);
  cambiar({ sesion: { ...estado.sesion, pide_llave: !estado.sesion.local && llaves.some((l) => l.aqui) } });
  return { llaves, codigos, sesiones };
}

export function Ajustes() {
  // Lo que va debajo de las llaves y las sesiones espera a que lleguen: así nada cambia de sitio mientras se lee.
  const [acceso, setAcceso] = useState(null);
  const recargar = async () => setAcceso(await leerAcceso());
  useEffect(() => {
    recargar().catch(() => setAcceso({ llaves: [], codigos: 0, sesiones: [] })).then(() => location.hash && alSitio(location.hash));
  }, []);
  return html`<div class="pagina pagina--estrecha">
    <${Cabecera} titulo="Ajustes" acciones=${html`<${BotonAccion} icono="salir" onClick=${salir}>Salir<//>`} />
    <${Navegador} />
    ${acceso && html`<${Llaves} ...${{ ...acceso, recargar }} /><${Sesiones} ...${{ ...acceso, recargar }} /><${Contrasena} /><${Teclado} /><${Datos} />`}
  </div>`;
}
