// La entrada: con una llave de acceso o, si no hay ninguna puesta, con la contraseña. También crea la primera, desde el propio equipo.
import { html, useState } from "../preact.js";
import { Simbolo } from "../iconos.js";
import { api, cambiar, useEstado } from "../almacen.js";
import { firmar, hayLlaves } from "../llaves.js";
import { AguaEnCalma } from "../componentes/agua.js";
import { BotonAccion } from "../componentes/comun.js";
import { CamposClave, ErrorEntrada } from "../componentes/llaves.js";
import { seguirAbriendo } from "./abrir.js";

function useEntrada(alEntrar) {
  const { ruta } = useEstado();
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const entrar = async (direccion, cuerpo) => {
    setError("");
    setEnviando(true);
    try {
      await api(direccion, { metodo: "POST", cuerpo: await cuerpo() });
      if (ruta.vista === "abrir" && seguirAbriendo()) return true; // se venía a abrir una app
      cambiar({ sesion: await api("/api/sesion") });
      alEntrar();
      return true;
    } catch (fallo) {
      setError(fallo.message);
      setEnviando(false);
      return false;
    }
  };
  return { error, setError, enviando, entrar };
}

function Crear({ error, setError, enviando, entrar }) {
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const enviar = (e) => {
    e.preventDefault();
    if (clave !== repetida) return setError("Las dos contraseñas no son iguales.");
    return entrar("/api/clave", async () => ({ nueva: clave }));
  };
  return html`<form class="formulario" onSubmit=${enviar}>
    <input type="text" name="usuario" autocomplete="username" value="timon" hidden readonly tabindex="-1" />
    <label class="etiquetado"><span>Elige una contraseña</span>
      <input id="clave" class="campo" type="password" name="clave" autocomplete="new-password" autofocus required minlength="16" maxlength="1024"
        value=${clave} onInput=${(e) => setClave(e.target.value)} aria-invalid=${error ? "true" : undefined} aria-describedby="error" />
      <small>16 caracteres o más. Desde aquí se paran y se reinician tus apps: mejor una frase larga.</small></label>
    <label class="etiquetado"><span>Repítela</span><input class="campo" type="password" autocomplete="new-password" required value=${repetida} onInput=${(e) => setRepetida(e.target.value)} /></label>
    <${ErrorEntrada} error=${error} />
    <${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${enviando}>Crear y entrar<//>
  </form>`;
}

function ConClave({ sesion, error, enviando, entrar, otra }) {
  const [clave, setClave] = useState("");
  const [codigo, setCodigo] = useState("");
  const enviar = async (e) => {
    e.preventDefault();
    if (await entrar("/api/entrar", async () => ({ clave, codigo }))) return;
    setClave("");
    document.getElementById("clave")?.focus();
  };
  return html`<form class="formulario" onSubmit=${enviar}>
    <${CamposClave} conCodigo=${sesion.pide_llave} etiqueta=${sesion.clave_de_centinela ? "Contraseña de Centinela" : "Contraseña"} ...${{ clave, setClave, codigo, setCodigo, error }} />
    <${ErrorEntrada} error=${error} />
    <${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${enviando}>Entrar<//>
    ${otra}
  </form>`;
}

export function Entrar({ alEntrar }) {
  const { sesion } = useEstado();
  const entrada = useEntrada(alEntrar);
  const [escribir, setEscribir] = useState(false);
  const cambiarModo = (valor) => () => { entrada.setError(""); setEscribir(valor); };
  const conLlave = sesion.pide_llave && hayLlaves();
  let formulario;
  if (!sesion.tiene_clave) {
    formulario = sesion.local ? html`<${Crear} ...${entrada} />`
      : html`<p>Todavía no hay contraseña. Créala en la terminal del servidor con <code>python3 -m timon clave</code>, o abre esta página desde el propio equipo.</p>`;
  } else if (conLlave && !escribir) {
    formulario = html`<div class="formulario">
      <${ErrorEntrada} error=${entrada.error} />
      <${BotonAccion} icono="llave" clase="boton--principal" autofocus ocupado=${entrada.enviando} onClick=${() => entrada.entrar("/api/llave/entrar", () => firmar("/api/llave"))}>Entrar con la llave de acceso<//>
      <button type="button" class="boton boton--plano" onClick=${cambiarModo(true)}>Usar la contraseña y un código</button></div>`;
  } else {
    formulario = html`<${ConClave} sesion=${sesion} ...${entrada} otra=${conLlave && html`<button type="button" class="boton boton--plano" onClick=${cambiarModo(false)}>Usar la llave de acceso</button>`} />`;
  }
  return html`<div class="entrar">
    <main id="contenido">
      <h1><${Simbolo} />Timón</h1>
      ${sesion.otro_pais && html`<p class="cuidado">Tu sesión ha aparecido en un país desde el que no habías entrado. Si eres tú, entra otra vez.</p>`}
      ${formulario}
    </main>
    <${AguaEnCalma} />
  </div>`;
}
